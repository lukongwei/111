from __future__ import annotations

from datetime import datetime, timezone
import unittest

from interest_tracker.models import InterestItem, ScoredItem
from interest_tracker.recommender import (
    diversify, explain_recommendation, filter_candidates, rank_recommendations,
)


class RecommenderTests(unittest.TestCase):
    def item(self, item_id: str, title: str, tags: tuple[str, ...], completed: bool = False) -> InterestItem:
        return InterestItem(item_id, title, title, tags, datetime.now(timezone.utc), completed=completed)

    def test_completed_items_are_filtered_by_default(self) -> None:
        items = [self.item("1", "pending", ("a",)), self.item("2", "done", ("b",), True)]
        self.assertEqual([item.item_id for item in filter_candidates(items)], ["1"])
        self.assertEqual(len(filter_candidates(items, include_completed=True)), 2)

    def test_diversify_limits_primary_tag(self) -> None:
        scored = [ScoredItem(self.item(str(i), str(i), ("python",)), 0.9 - i / 100) for i in range(5)]
        self.assertEqual(len(diversify(scored, max_per_tag=2)), 2)

    def test_rank_removes_low_scores_and_limits_results(self) -> None:
        scored = [
            ScoredItem(self.item("1", "high", ("a",)), 0.9, ("strong",)),
            ScoredItem(self.item("2", "low", ("b",)), 0.1, ("weak",)),
        ]
        result = rank_recommendations(scored, limit=1)
        self.assertEqual([item.title for item in result], ["high"])

    def test_ranking_is_deterministic_for_equal_scores(self) -> None:
        scored = [ScoredItem(self.item("1", "Zulu", ("z",)), 0.5), ScoredItem(self.item("2", "Alpha", ("a",)), 0.5)]
        self.assertEqual([item.title for item in rank_recommendations(scored)], ["Alpha", "Zulu"])

    def test_recommendation_explanation_is_human_readable(self) -> None:
        scored = ScoredItem(self.item("1", "Python", ("python",)), 0.8, ("signals=0.25",))
        recommendation = rank_recommendations([scored])[0]
        self.assertIn("Python", explain_recommendation(recommendation))
        self.assertIn("signals=0.25", explain_recommendation(recommendation))

    def test_empty_recommendation_list_is_valid(self) -> None:
        self.assertEqual(rank_recommendations([]), [])


if __name__ == "__main__":
    unittest.main()
