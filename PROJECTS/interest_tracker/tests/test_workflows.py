from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from interest_tracker.config import AppConfig
from interest_tracker.importers import sample_items
from interest_tracker.service import InterestService
from interest_tracker.workflows import (
    batch_complete, batch_view, context_digest, context_text, import_json, import_rows,
    load_snapshot, recommendation_digest, recommendation_context, run_demo_session,
    save_snapshot, workflow_snapshot,
)


class WorkflowTests(unittest.TestCase):
    def service(self) -> InterestService:
        self.temp = tempfile.TemporaryDirectory()
        return InterestService(AppConfig(Path(self.temp.name) / "items.jsonl"))

    def tearDown(self) -> None:
        if hasattr(self, "temp"):
            self.temp.cleanup()

    def test_import_rows_uses_service_pipeline(self) -> None:
        service = self.service()
        imported = import_rows(service, [{"title": "AST", "text": "learn parser", "tags": "python"}])
        self.assertEqual(len(imported), 1)
        self.assertEqual(service.events_for()[0].kind.value, "created")

    def test_import_json_accepts_array(self) -> None:
        service = self.service()
        path = Path(self.temp.name) / "input.json"
        path.write_text("[{\"title\": \"AST\", \"text\": \"learn parser\"}]", encoding="utf-8")
        self.assertEqual(len(import_json(service, path)), 1)

    def test_batch_view_and_complete_update_items(self) -> None:
        service = self.service()
        items = sample_items()
        service.import_items(items)
        batch_view(service, [item.item_id for item in items], amount=2)
        batch_complete(service, [items[0].item_id])
        self.assertEqual(service.metrics().completed, 1)
        self.assertEqual(service.list_items()[1].views, 2)

    def test_recommendation_context_is_bounded(self) -> None:
        service = self.service()
        service.import_items(sample_items())
        package = recommendation_context(service, "Python context", max_characters=40)
        self.assertLessEqual(package.total_characters, 40)
        self.assertIn("Task:", context_text(package))
        self.assertEqual(context_digest(package)["snippet_count"], len(package.snippets))

    def test_snapshot_can_be_saved_and_loaded(self) -> None:
        service = self.service()
        service.import_items(sample_items())
        path = save_snapshot(service, Path(self.temp.name) / "snapshot.json", "Python")
        loaded = load_snapshot(path)
        self.assertEqual(loaded["items"], 4)
        self.assertIn("context", loaded)

    def test_workflow_snapshot_without_task_is_compact(self) -> None:
        service = self.service()
        service.import_items(sample_items())
        snapshot = workflow_snapshot(service)
        self.assertNotIn("context", snapshot)
        self.assertEqual(snapshot["items"], 4)

    def test_demo_session_contains_recommendations_and_context(self) -> None:
        service = self.service()
        service.import_items(sample_items())
        result = run_demo_session(service, "Python context")
        self.assertIn("recommendations", result)
        self.assertTrue(result["context"]["has_content"])

    def test_digests_handle_empty_recommendations(self) -> None:
        service = self.service()
        self.assertEqual(recommendation_digest(service.recommend())["count"], 0)
