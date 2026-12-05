from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from interest_tracker.benchmarks import (
    BenchmarkCase, case_from_dict, compare_reports, default_cases, format_report,
    load_cases, load_report, run_case, run_suite, save_report, summarize_results,
)
from interest_tracker.config import AppConfig
from interest_tracker.importers import sample_items
from interest_tracker.service import InterestService


class BenchmarkTests(unittest.TestCase):
    def service(self) -> InterestService:
        self.temp = tempfile.TemporaryDirectory()
        service = InterestService(AppConfig(Path(self.temp.name) / "items.jsonl"))
        service.import_items(sample_items())
        return service

    def tearDown(self) -> None:
        if hasattr(self, "temp"):
            self.temp.cleanup()

    def test_case_validation_requires_expected_terms(self) -> None:
        with self.assertRaises(ValueError):
            case_from_dict({"case_id": "bad", "task": "missing terms"})

    def test_default_cases_are_domain_specific(self) -> None:
        cases = default_cases()
        self.assertEqual(len(cases), 4)
        self.assertEqual(cases[0].case_id, "parser")

    def test_run_case_produces_context_and_recommendation_evidence(self) -> None:
        service = self.service()
        result = run_case(service, BenchmarkCase("one", "Python AST", ("python", "ast")))
        self.assertTrue(result.context["snippet_count"] > 0)
        self.assertIn("count", result.recommendation)

    def test_run_suite_aggregates_pass_rate(self) -> None:
        report = run_suite(self.service(), default_cases())
        self.assertEqual(len(report.results), 4)
        self.assertGreaterEqual(report.pass_rate, 0.0)
        self.assertIn("Pass rate", format_report(report))

    def test_report_round_trip(self) -> None:
        service = self.service()
        report = run_suite(service, [BenchmarkCase("one", "Python", ("python",))])
        path = save_report(report, Path(self.temp.name) / "benchmark.json")
        restored = load_report(path)
        self.assertEqual(restored.to_dict(), report.to_dict())

    def test_case_file_round_trip(self) -> None:
        service = self.service()
        path = Path(self.temp.name) / "cases.json"
        path.write_text("[{\"case_id\": \"one\", \"task\": \"Python\", \"expected_terms\": [\"python\"]}]", encoding="utf-8")
        cases = load_cases(path)
        self.assertEqual(run_suite(service, cases).results[0].case.case_id, "one")

    def test_compare_reports_uses_case_ids(self) -> None:
        service = self.service()
        first = run_suite(service, [BenchmarkCase("one", "Python", ("python",))])
        second = run_suite(service, [BenchmarkCase("one", "Gardening", ("gardening",))])
        comparison = compare_reports(first, second)
        self.assertIn("average_coverage_delta", comparison)
        self.assertEqual(comparison["changes"][0]["case_id"], "one")

    def test_empty_summary_is_defined(self) -> None:
        report = summarize_results([])
        self.assertEqual(report.pass_rate, 0.0)
        self.assertEqual(report.total_characters, 0)

