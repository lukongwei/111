from __future__ import annotations

from datetime import datetime, timedelta, timezone
import unittest

from interest_tracker.models import InterestItem
from interest_tracker.parser import parse_text
from interest_tracker.scoring import (
    engagement_factor, recency_factor, score_item, score_many, signal_factor, tag_factor,
)


NOW = datetime(2026, 10, 3, tzinfo=timezone.utc)


class ScoringTests(unittest.TestCase):
    def item(self, **changes: object) -> InterestItem:
        values = {
            "item_id": "i-1", "title": "Python context", "text": "learn Python context",
            "tags": ("python", "context"), "created_at": NOW, "views": 0,
            "completed": False, "source": "test",
        }
        values.update(changes)
        return InterestItem(**values)

    def test_new_item_has_full_recency(self) -> None:
        self.assertEqual(recency_factor(self.item(), 30, NOW), 1.0)

    def test_old_item_has_no_recency(self) -> None:
        old = self.item(created_at=NOW - timedelta(days=60))
        self.assertEqual(recency_factor(old, 30, NOW), 0.0)

    def test_engagement_combines_views_and_completion(self) -> None:
        self.assertEqual(engagement_factor(self.item(views=10, completed=True)), 1.0)
        self.assertGreater(engagement_factor(self.item(views=2)), 0.0)

    def test_signal_factor_counts_known_terms(self) -> None:
        self.assertEqual(signal_factor(parse_text("learn Python context")), 0.75)

    def test_tag_factor_only_counts_preferred_overlap(self) -> None:
        self.assertEqual(tag_factor(self.item(), {"python", "other"}), 0.5)
        self.assertEqual(tag_factor(self.item(), set()), 0.0)

    def test_score_contains_explanations(self) -> None:
        scored = score_item(self.item(views=4), parse_text("learn Python context"), {"python"}, now=NOW)
        self.assertGreater(scored.score, 0.5)
        self.assertTrue(any(reason.startswith("engagement=") for reason in scored.reasons))

    def test_scores_are_clamped(self) -> None:
        item = self.item(views=100, completed=True)
        scored = score_item(item, parse_text(item.text), {"python", "context"}, now=NOW)
        self.assertLessEqual(scored.score, 1.0)

    def test_score_many_uses_each_item_parser_result(self) -> None:
        second = self.item(item_id="i-2", text="calendar planning", tags=("planning",))
        parsed = {"i-1": parse_text(self.item().text), "i-2": parse_text(second.text)}
        results = score_many([self.item(), second], parsed, now=NOW)
        self.assertEqual([result.item.item_id for result in results], ["i-1", "i-2"])


if __name__ == "__main__":
    unittest.main()
