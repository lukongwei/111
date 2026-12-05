from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest

from interest_tracker.models import InterestItem
from interest_tracker.storage import JsonlStore


class StorageTests(unittest.TestCase):
    def item(self, item_id: str = "i-1") -> InterestItem:
        return InterestItem(item_id, "Python", "learn Python", ("python",), datetime.now(timezone.utc))

    def test_missing_file_reads_as_empty(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(JsonlStore(Path(directory) / "missing.jsonl").list_items(), [])

    def test_save_creates_parent_and_round_trips(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "nested" / "items.jsonl"
            store = JsonlStore(path)
            store.save(self.item())
            self.assertEqual(store.list_items()[0].item_id, "i-1")
            self.assertTrue(path.exists())

    def test_replace_rewrites_all_items(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = JsonlStore(Path(directory) / "items.jsonl")
            store.save(self.item())
            store.replace([self.item("i-2")])
            self.assertEqual([item.item_id for item in store.list_items()], ["i-2"])

    def test_count_matches_records(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = JsonlStore(Path(directory) / "items.jsonl")
            store.replace([self.item("1"), self.item("2")])
            self.assertEqual(store.count(), 2)

    def test_blank_lines_are_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "items.jsonl"
            path.write_text("\n" + __import__("json").dumps(self.item().to_record()) + "\n", encoding="utf-8")
            self.assertEqual(len(JsonlStore(path).list_items()), 1)


if __name__ == "__main__":
    unittest.main()
