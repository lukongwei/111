from __future__ import annotations

from datetime import datetime, timezone
import unittest

from interest_tracker.models import InterestItem, Recommendation


class ModelTests(unittest.TestCase):
    def make_item(self) -> InterestItem:
        return InterestItem(
            "interest-1", "Python AST", "learn parsing", ("python", "ai"),
            datetime(2026, 1, 2, tzinfo=timezone.utc), views=2, source="test",
        )

    def test_item_round_trip_keeps_domain_values(self) -> None:
        item = self.make_item()
        restored = InterestItem.from_record(item.to_record())
        self.assertEqual(restored, item)

    def test_item_record_uses_json_friendly_values(self) -> None:
        record = self.make_item().to_record()
        self.assertIsInstance(record["created_at"], str)
        self.assertIsInstance(record["tags"], list)

    def test_completed_flag_round_trips(self) -> None:
        item = self.make_item()
        record = item.to_record()
        record["completed"] = True
        self.assertTrue(InterestItem.from_record(record).completed)

    def test_missing_optional_fields_use_defaults(self) -> None:
        record = self.make_item().to_record()
        record.pop("views")
        record.pop("completed")
        record.pop("source")
        restored = InterestItem.from_record(record)
        self.assertEqual(restored.views, 0)
        self.assertFalse(restored.completed)
        self.assertEqual(restored.source, "manual")

    def test_recommendation_serializes_reason_and_tags(self) -> None:
        recommendation = Recommendation("i-1", "Python", 0.8, ("signals=0.25",), ("python",))
        payload = recommendation.to_dict()
        self.assertEqual(payload["item_id"], "i-1")
        self.assertEqual(payload["reasons"], ["signals=0.25"])
        self.assertEqual(payload["score"], 0.8)


if __name__ == "__main__":
    unittest.main()
