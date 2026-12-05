from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest

from interest_tracker.config import AppConfig
from interest_tracker.importers import sample_items
from interest_tracker.service import InterestService


class ServiceTests(unittest.TestCase):
    def service(self) -> InterestService:
        self.temp = tempfile.TemporaryDirectory()
        config = AppConfig(Path(self.temp.name) / "data" / "items.jsonl", decay_days=30)
        return InterestService(config)

    def tearDown(self) -> None:
        if hasattr(self, "temp"):
            self.temp.cleanup()

    def test_add_item_parses_tags_and_persists(self) -> None:
        service = self.service()
        item = service.add_item("Python AST", "Learn parsing", "#python, ai")
        self.assertEqual(item.tags, ("ai", "python"))
        self.assertEqual(len(service.list_items()), 1)

    def test_add_rejects_blank_title(self) -> None:
        service = self.service()
        with self.assertRaises(ValueError):
            service.add_item("", "text")

    def test_import_and_filter_pipeline(self) -> None:
        service = self.service()
        service.import_items(sample_items())
        self.assertGreaterEqual(len(service.list_items(tag="python")), 2)
        self.assertEqual(len(service.list_items(source="sample")), 4)

    def test_recommendation_pipeline_returns_explanations(self) -> None:
        service = self.service()
        service.import_items(sample_items())
        result = service.recommend(limit=2, preferred_tags={"python"})
        self.assertLessEqual(len(result), 2)
        self.assertTrue(all(item.reasons for item in result))

    def test_view_and_complete_update_persisted_state(self) -> None:
        service = self.service()
        item = service.add_item("Topic", "read about topic")
        service.mark_viewed(item.item_id)
        service.complete(item.item_id)
        updated = service.list_items()[0]
        self.assertEqual(updated.views, 1)
        self.assertTrue(updated.completed)

    def test_adjust_views_rejects_negative_amount(self) -> None:
        service = self.service()
        item = service.add_item("Topic", "read about topic")
        with self.assertRaises(ValueError):
            service.adjust_views(item.item_id, -1)

    def test_unknown_item_is_rejected(self) -> None:
        service = self.service()
        with self.assertRaises(KeyError):
            service.mark_viewed("missing")

    def test_report_contains_metrics_and_profile(self) -> None:
        service = self.service()
        service.import_items(sample_items())
        report = service.report()
        self.assertEqual(report["total_items"], 4)
        self.assertIn("metrics", report)
        self.assertIn("profile", report)

    def test_validate_storage_reports_ok(self) -> None:
        service = self.service()
        service.import_items(sample_items())
        result = service.validate_storage()
        self.assertTrue(result["ok"])
        self.assertEqual(result["invalid"], [])

    def test_profile_and_metrics_are_available_as_services(self) -> None:
        service = self.service()
        service.import_items(sample_items())
        self.assertIn("python", service.profile().preferred_tags)
        self.assertEqual(service.metrics().total, 4)

    def test_events_are_written_for_create_view_and_complete(self) -> None:
        service = self.service()
        item = service.add_item("Topic", "learn topic")
        service.mark_viewed(item.item_id)
        service.complete(item.item_id)
        self.assertEqual([event.kind.value for event in service.events_for(item.item_id)], ["created", "viewed", "completed"])

    def test_similar_activity_and_context_are_connected(self) -> None:
        service = self.service()
        first = service.add_item("Python AST", "learn parser indexing", "python,ai")
        service.add_item("Python context", "learn context indexing", "python,ai")
        self.assertTrue(service.similar(first.item_id))
        self.assertEqual(service.activity(first.item_id).event_count, 1)
        package = service.context("Python AST", max_characters=20)
        self.assertTrue(package.snippets)
        self.assertLessEqual(package.total_characters, 20)

    def test_context_falls_back_to_items_for_unknown_task(self) -> None:
        service = self.service()
        service.import_items(sample_items())
        package = service.context("unknown phrase", limit=2)
        self.assertEqual(len(package.snippets), 2)

    def test_activity_report_contains_event_counts(self) -> None:
        service = self.service()
        service.import_items(sample_items())
        report = service.activity_report()
        self.assertEqual(report["event_counts"]["created"], 4)

    def test_remove_and_duplicate_are_explicit_operations(self) -> None:
        service = self.service()
        item = service.add_item("Topic", "text")
        duplicate = service.duplicate(item.item_id)
        removed = service.remove_item(item.item_id)
        self.assertEqual(removed.item_id, item.item_id)
        self.assertEqual(len(service.list_items()), 1)
        self.assertNotEqual(duplicate.item_id, item.item_id)

    def test_reparse_returns_parser_signals(self) -> None:
        service = self.service()
        item = service.add_item("Python", "learn AST")
        self.assertIn("python", service.reparse(item.item_id))

    def test_report_contains_retrieval_quality_breakdown(self) -> None:
        service = self.service()
        service.import_items(sample_items())
        report = service.report()
        for key in ("title_lengths", "text_lengths", "source_balance", "completion_by_tag",
                    "view_histogram", "retrieval_readiness", "ranked_titles", "recommendation_reasons"):
            self.assertIn(key, report)


if __name__ == "__main__":
    unittest.main()
