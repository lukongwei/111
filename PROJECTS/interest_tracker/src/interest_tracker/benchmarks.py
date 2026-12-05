"""Repeatable retrieval benchmark helpers for AI Workspace acceptance.

The benchmark layer sits above :mod:`service` and deliberately knows nothing
about a specific LLM provider. It measures what the local project can expose
to a downstream Context Engine: matched terms, bounded character counts,
snippet counts and stable recommendation order. This makes it useful for
comparing Workspace indexing runs without pretending that lexical coverage is
the same thing as semantic correctness.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
from statistics import mean
from typing import Iterable

from .models import ContextPackage
from .service import InterestService
from .workflows import context_coverage, context_digest, recommendation_digest


@dataclass(frozen=True)
class BenchmarkCase:
    """One retrieval question and the terms a reviewer expects to see."""

    case_id: str
    task: str
    expected_terms: tuple[str, ...]
    limit: int = 5
    max_characters: int = 4000
    notes: str = ""

    def to_dict(self) -> dict[str, object]:
        return {
            "case_id": self.case_id,
            "task": self.task,
            "expected_terms": list(self.expected_terms),
            "limit": self.limit,
            "max_characters": self.max_characters,
            "notes": self.notes,
        }


@dataclass(frozen=True)
class BenchmarkResult:
    """Observed evidence for one benchmark case."""

    case: BenchmarkCase
    coverage: float
    context: dict[str, object]
    recommendation: dict[str, object]
    passed: bool
    warnings: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, object]:
        return {
            "case": self.case.to_dict(),
            "coverage": round(self.coverage, 4),
            "context": self.context,
            "recommendation": self.recommendation,
            "passed": self.passed,
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class BenchmarkReport:
    """Aggregate result suitable for a GPT review attachment."""

    results: tuple[BenchmarkResult, ...]
    average_coverage: float
    pass_rate: float
    total_snippets: int
    total_characters: int

    def to_dict(self) -> dict[str, object]:
        return {
            "case_count": len(self.results),
            "average_coverage": round(self.average_coverage, 4),
            "pass_rate": round(self.pass_rate, 4),
            "total_snippets": self.total_snippets,
            "total_characters": self.total_characters,
            "results": [result.to_dict() for result in self.results],
        }


def case_from_dict(payload: dict[str, object]) -> BenchmarkCase:
    """Validate and normalize a case loaded from JSON."""

    case_id = str(payload.get("case_id", "")).strip()
    task = str(payload.get("task", "")).strip()
    terms = tuple(str(term).casefold().strip() for term in payload.get("expected_terms", []))
    if not case_id or not task or not terms:
        raise ValueError("benchmark case requires case_id, task and expected_terms")
    return BenchmarkCase(
        case_id=case_id,
        task=task,
        expected_terms=tuple(term for term in terms if term),
        limit=max(1, int(payload.get("limit", 5))),
        max_characters=max(1, int(payload.get("max_characters", 4000))),
        notes=str(payload.get("notes", "")),
    )


def load_cases(path: Path | str) -> list[BenchmarkCase]:
    """Load a JSON array of cases."""

    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        raise ValueError("benchmark cases must be a JSON array")
    return [case_from_dict(item) for item in payload]


def default_cases() -> list[BenchmarkCase]:
    """Return a small domain-specific suite for the sample project."""

    return [
        BenchmarkCase("parser", "Explain Python AST parsing", ("python", "ast", "parsing")),
        BenchmarkCase("context", "How does context selection work", ("context", "selection")),
        BenchmarkCase("recommend", "Explain recommendation scoring", ("recommendation", "scoring")),
        BenchmarkCase("testing", "Where are relation tests defined", ("testing", "relation")),
    ]


def run_case(service: InterestService, case: BenchmarkCase) -> BenchmarkResult:
    """Run one case through the same bounded Context path a reviewer inspects."""

    package = service.context(case.task, case.limit, case.max_characters)
    coverage = context_coverage(package, case.expected_terms)
    warnings: list[str] = []
    if not package.snippets:
        warnings.append("no context snippets")
    if package.truncated:
        warnings.append("context truncated")
    if coverage < 0.5:
        warnings.append("lexical coverage below 0.5")
    recommendations = service.recommend(case.limit)
    passed = bool(package.snippets) and coverage >= 0.5
    return BenchmarkResult(
        case=case,
        coverage=coverage,
        context=context_digest(package),
        recommendation=recommendation_digest(recommendations),
        passed=passed,
        warnings=tuple(warnings),
    )


def run_cases(service: InterestService, cases: Iterable[BenchmarkCase]) -> list[BenchmarkResult]:
    """Run cases in input order so output is easy to diff between Index runs."""

    return [run_case(service, case) for case in cases]


def summarize_results(results: Iterable[BenchmarkResult]) -> BenchmarkReport:
    """Aggregate coverage and context size while retaining every case result."""

    values = tuple(results)
    coverages = [result.coverage for result in values]
    snippets = sum(int(result.context.get("snippet_count", 0)) for result in values)
    characters = sum(int(result.context.get("characters", 0)) for result in values)
    return BenchmarkReport(
        results=values,
        average_coverage=mean(coverages) if coverages else 0.0,
        pass_rate=sum(result.passed for result in values) / len(values) if values else 0.0,
        total_snippets=snippets,
        total_characters=characters,
    )


def run_suite(service: InterestService, cases: Iterable[BenchmarkCase] | None = None) -> BenchmarkReport:
    """Run the default or supplied suite and return an immutable report."""

    selected = list(cases) if cases is not None else default_cases()
    return summarize_results(run_cases(service, selected))


def save_report(report: BenchmarkReport, path: Path | str) -> Path:
    """Persist a benchmark report as reviewable JSON."""

    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    return destination


def load_report(path: Path | str) -> BenchmarkReport:
    """Restore a report for comparison without rerunning the project."""

    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    results = []
    for raw in payload.get("results", []):
        case = case_from_dict(raw["case"])
        results.append(BenchmarkResult(case, float(raw["coverage"]), dict(raw["context"]),
                                       dict(raw["recommendation"]), bool(raw["passed"]),
                                       tuple(raw.get("warnings", []))))
    return summarize_results(results)


def compare_reports(first: BenchmarkReport, second: BenchmarkReport) -> dict[str, object]:
    """Compare two runs by case ID and report measurable changes."""

    old = {result.case.case_id: result for result in first.results}
    new = {result.case.case_id: result for result in second.results}
    changes: list[dict[str, object]] = []
    for case_id in sorted(old.keys() | new.keys()):
        before = old.get(case_id)
        after = new.get(case_id)
        changes.append({
            "case_id": case_id,
            "coverage_delta": round((after.coverage if after else 0) - (before.coverage if before else 0), 4),
            "before_passed": before.passed if before else False,
            "after_passed": after.passed if after else False,
        })
    return {
        "average_coverage_delta": round(second.average_coverage - first.average_coverage, 4),
        "pass_rate_delta": round(second.pass_rate - first.pass_rate, 4),
        "changes": changes,
    }


def format_report(report: BenchmarkReport) -> str:
    """Create a compact console summary for a manual acceptance run."""

    lines = [
        f"Cases: {len(report.results)}",
        f"Average coverage: {report.average_coverage:.2f}",
        f"Pass rate: {report.pass_rate:.2f}",
        f"Context snippets: {report.total_snippets}",
        f"Context characters: {report.total_characters}",
    ]
    passed = sum(result.passed for result in report.results)
    failed = len(report.results) - passed
    lines.extend([f"Passed cases: {passed}", f"Failed cases: {failed}"])
    lines.extend(f"- {result.case.case_id}: {'PASS' if result.passed else 'FAIL'} ({result.coverage:.2f})"
                 for result in report.results)
    return "\n".join(lines)
