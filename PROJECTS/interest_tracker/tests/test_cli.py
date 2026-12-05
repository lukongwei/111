from __future__ import annotations

from contextlib import redirect_stdout
import io
from pathlib import Path
import json
import tempfile
import unittest

from interest_tracker.main import main


class CliTests(unittest.TestCase):
    def run_cli(self, path: Path, *args: str) -> dict[str, object] | list[object]:
        output = io.StringIO()
        with redirect_stdout(output):
            code = main(["--data-file", str(path), *args])
        self.assertEqual(code, 0)
        return json.loads(output.getvalue())

    def test_sample_and_recommend_commands(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "items.jsonl"
            self.assertEqual(self.run_cli(path, "sample"), {"imported": 4})
            recommendations = self.run_cli(path, "recommend", "--limit", "2")
            self.assertLessEqual(len(recommendations), 2)

    def test_add_and_report_commands(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "items.jsonl"
            added = self.run_cli(path, "add", "--title", "AST", "--text", "learn Python", "--tags", "python")
            self.assertEqual(added["title"], "AST")
            report = self.run_cli(path, "report")
            self.assertEqual(report["total_items"], 1)

    def test_validate_profile_and_metrics_commands(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "items.jsonl"
            self.run_cli(path, "sample")
            self.assertTrue(self.run_cli(path, "validate")["ok"])
            self.assertIn("preferred_tags", self.run_cli(path, "profile"))
            self.assertEqual(self.run_cli(path, "metrics")["total"], 4)

    def test_context_and_query_commands_are_json_serializable(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "items.jsonl"
            self.run_cli(path, "sample")
            context = self.run_cli(path, "context", "Python indexing", "--max-characters", "50")
            self.assertIn("snippets", context)
            self.assertIn("truncated", context)
            query = self.run_cli(path, "query", "--text", "Python")
            self.assertTrue(query)

    def test_benchmark_command_returns_reviewable_report(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "items.jsonl"
            output = Path(directory) / "benchmark.json"
            self.run_cli(path, "sample")
            result = self.run_cli(path, "benchmark", "--output", str(output))
            self.assertIn("summary", result)
            self.assertEqual(result["report"]["case_count"], 4)
            self.assertTrue(output.exists())


if __name__ == "__main__":
    unittest.main()
