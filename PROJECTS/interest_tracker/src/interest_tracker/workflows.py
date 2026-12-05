"""Small end-to-end workflows used for AI Workspace retrieval experiments.

The functions in this module deliberately remain synchronous and local. They
are useful because a Workspace evaluator can inspect one call and see the
whole path from input rows, through the application service, to events,
recommendations and a bounded context package.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime
import json
from pathlib import Path
from typing import Any

from .models import ContextPackage, InterestItem, Recommendation
from .service import InterestService
from .utils import utc_now
from .validators import require_limit, require_text


def row_to_arguments(row: Mapping[str, Any]) -> tuple[str, str, str, str]:
    """Validate one external row before handing it to the application service."""

    title = require_text(str(row.get("title", "")), "title")
    text = require_text(str(row.get("text", "")), "text")
    tags = str(row.get("tags", ""))
    source = str(row.get("source", "import")) or "import"
    return title, text, tags, source


def import_rows(service: InterestService, rows: Iterable[Mapping[str, Any]]) -> list[InterestItem]:
    """Create items from dictionaries and preserve service-level event writes."""

    imported: list[InterestItem] = []
    for row in rows:
        title, text, tags, source = row_to_arguments(row)
        imported.append(service.add_item(title, text, tags, source))
    return imported


def import_json(service: InterestService, path: Path | str) -> list[InterestItem]:
    """Import a JSON array or JSON-lines file for repeatable fixture setup."""

    source = Path(path)
    raw = source.read_text(encoding="utf-8")
    if source.suffix.casefold() == ".jsonl":
        rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
    else:
        payload = json.loads(raw)
        rows = payload if isinstance(payload, list) else payload.get("items", [])
    return import_rows(service, rows)


def batch_complete(service: InterestService, item_ids: Iterable[str]) -> list[InterestItem]:
    """Complete known items in input order; fail on the first unknown ID."""

    return [service.complete(item_id) for item_id in item_ids]


def batch_view(service: InterestService, item_ids: Iterable[str], amount: int = 1) -> list[InterestItem]:
    """Record a repeatable viewing session for several items."""

    return [service.adjust_views(item_id, amount) for item_id in item_ids]


def recommendation_context(
    service: InterestService,
    task: str,
    limit: int = 5,
    max_characters: int = 4000,
) -> ContextPackage:
    """Build the context package that an external LLM callback would receive."""

    return service.context(require_text(task, "task"), require_limit(limit), max_characters)


def recommendation_titles(service: InterestService, limit: int = 5) -> tuple[str, ...]:
    """Return only titles for compact dashboards and deterministic assertions."""

    return tuple(item.title for item in service.recommend(require_limit(limit)))


def workflow_snapshot(service: InterestService, task: str = "") -> dict[str, object]:
    """Collect the observable state of one local experiment without hidden IO."""

    items = service.list_items()
    snapshot: dict[str, object] = {
        "items": len(items),
        "item_ids": [item.item_id for item in items],
        "recommendations": [item.to_dict() for item in service.recommend()],
        "metrics": service.metrics().as_dict(),
        "profile": service.profile().as_dict(),
        "activity": service.activity_report(),
    }
    if task.strip():
        snapshot["context"] = service.context(task).to_dict()
    return snapshot


def save_snapshot(service: InterestService, path: Path | str, task: str = "") -> Path:
    """Write a JSON snapshot for later retrieval experiments."""

    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(workflow_snapshot(service, task), ensure_ascii=False, indent=2), encoding="utf-8")
    return destination


def load_snapshot(path: Path | str) -> dict[str, object]:
    """Load a previously saved observation without reconstructing mutable state."""

    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("workflow snapshot must be an object")
    return payload


def context_text(package: ContextPackage) -> str:
    """Flatten bounded snippets into a human-readable model input."""

    sections = [f"Task: {package.task}"]
    for snippet in package.snippets:
        sections.append(f"[{snippet.title}] ({snippet.reason})\n{snippet.text}")
    return "\n\n".join(sections)


def context_digest(package: ContextPackage) -> dict[str, object]:
    """Expose context quality signals without calling a model."""

    return {
        "task": package.task,
        "snippet_count": len(package.snippets),
        "titles": list(package.titles()),
        "characters": package.total_characters,
        "truncated": package.truncated,
        "has_content": any(snippet.text.strip() for snippet in package.snippets),
    }


def recommendation_digest(recommendations: Iterable[Recommendation]) -> dict[str, object]:
    """Summarize ranking spread for a retrieval quality report."""

    values = list(recommendations)
    scores = [item.score for item in values]
    return {
        "count": len(values),
        "titles": [item.title for item in values],
        "max_score": max(scores, default=0.0),
        "min_score": min(scores, default=0.0),
        "high_confidence": sum(item.is_high_confidence() for item in values),
    }


def run_demo_session(service: InterestService, task: str) -> dict[str, object]:
    """Run the smallest complete local demonstration for README and tests."""

    package = recommendation_context(service, task, limit=5, max_characters=2000)
    recommendations = service.recommend(5)
    return {
        "created_at": utc_now().isoformat(),
        "recommendations": recommendation_digest(recommendations),
        "context": context_digest(package),
        "context_text": context_text(package),
    }


def context_items(package: ContextPackage) -> list[dict[str, object]]:
    """Return snippets as ordinary mappings for adapters that do not import models."""

    return [snippet.to_dict() for snippet in package.snippets]


def context_has_terms(package: ContextPackage, terms: Iterable[str]) -> dict[str, bool]:
    """Check which task terms are represented in the bounded context."""

    text = context_text(package).casefold()
    return {term: term.casefold() in text for term in terms}


def context_coverage(package: ContextPackage, expected_terms: Iterable[str]) -> float:
    """Calculate a simple lexical coverage score for fixture evaluation."""

    terms = tuple(dict.fromkeys(term.casefold() for term in expected_terms if term.strip()))
    if not terms:
        return 1.0
    matches = context_has_terms(package, terms)
    return sum(matches.values()) / len(terms)


def context_quality(package: ContextPackage, expected_terms: Iterable[str]) -> dict[str, object]:
    """Combine coverage and size signals without claiming semantic correctness."""

    coverage = context_coverage(package, expected_terms)
    return {
        "coverage": round(coverage, 4),
        "snippet_count": len(package.snippets),
        "characters": package.total_characters,
        "truncated": package.truncated,
        "usable": bool(package.snippets) and coverage > 0,
    }


def trim_context(package: ContextPackage, max_characters: int) -> ContextPackage:
    """Trim an already-built package while preserving snippet order and provenance."""

    if max_characters < 0:
        raise ValueError("max_characters must be non-negative")
    remaining = max_characters
    snippets = []
    truncated = package.truncated
    for snippet in package.snippets:
        if remaining <= 0:
            truncated = True
            break
        text = snippet.text[:remaining]
        if len(text) < len(snippet.text):
            truncated = True
        snippets.append(type(snippet)(snippet.item_id, snippet.title, text, snippet.relevance, snippet.reason, snippet.source))
        remaining -= len(text)
    return ContextPackage(package.task, tuple(snippets), max_characters - remaining, truncated)


def deduplicate_context(package: ContextPackage) -> ContextPackage:
    """Remove repeated item IDs without changing first-match order."""

    seen: set[str] = set()
    snippets = []
    for snippet in package.snippets:
        if snippet.item_id in seen:
            continue
        seen.add(snippet.item_id)
        snippets.append(snippet)
    total = sum(len(snippet.text) for snippet in snippets)
    return ContextPackage(package.task, tuple(snippets), total, package.truncated)


def merge_contexts(first: ContextPackage, second: ContextPackage) -> ContextPackage:
    """Merge two retrieval passes for the same task and preserve bounded facts."""

    if first.task != second.task:
        raise ValueError("cannot merge context packages for different tasks")
    merged = ContextPackage(first.task, first.snippets + second.snippets,
                            first.total_characters + second.total_characters,
                            first.truncated or second.truncated)
    return deduplicate_context(merged)


def context_to_messages(package: ContextPackage) -> list[dict[str, str]]:
    """Create a provider-neutral chat message list for manual adapter experiments."""

    messages = [{"role": "user", "content": package.task}]
    for snippet in package.snippets:
        messages.append({"role": "context", "content": f"{snippet.title}\n{snippet.text}"})
    return messages


def evaluate_retrieval(service: InterestService, task: str, expected_terms: Iterable[str], limit: int = 5) -> dict[str, object]:
    """Run retrieval once and return deterministic quality evidence for a benchmark."""

    package = recommendation_context(service, task, limit)
    package = deduplicate_context(package)
    return {"task": task, "expected_terms": list(expected_terms),
            "context": context_digest(package), "quality": context_quality(package, expected_terms)}


def compare_retrieval_runs(first: dict[str, object], second: dict[str, object]) -> dict[str, object]:
    """Compare two saved retrieval observations without interpreting model output."""

    first_quality = first.get("quality", {})
    second_quality = second.get("quality", {})
    first_coverage = float(first_quality.get("coverage", 0))
    second_coverage = float(second_quality.get("coverage", 0))
    return {"coverage_delta": round(second_coverage - first_coverage, 4),
            "first_task": first.get("task"), "second_task": second.get("task"),
            "improved": second_coverage > first_coverage}


def export_retrieval_json(service: InterestService, path: Path | str, task: str, expected_terms: Iterable[str]) -> Path:
    """Persist a retrieval benchmark result for a later GPT review."""

    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    result = evaluate_retrieval(service, task, expected_terms)
    destination.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return destination
