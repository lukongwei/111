from __future__ import annotations

from datetime import datetime, timezone
import unittest

from interest_tracker.models import InterestItem
from interest_tracker.similarity import (
    compare_items, content_words, keyword_overlap, nearest_neighbors, similarity_explanation, similarity_score,
)


class SimilarityTests(unittest.TestCase):
    def items(self) -> tuple[InterestItem, InterestItem, InterestItem]:
        now = datetime.now(timezone.utc)
        return (
            InterestItem("1", "Python AST", "learn parser indexing", ("python", "ai"), now),
            InterestItem("2", "Python Context", "learn context indexing", ("python", "ai"), now),
            InterestItem("3", "Gardening", "soil vegetables", ("life",), now),
        )

    def test_content_words_remove_small_stop_words(self) -> None:
        self.assertNotIn("and", content_words(self.items()[0]))
        self.assertIn("parser", content_words(self.items()[0]))

    def test_shared_features_produce_positive_score(self) -> None:
        first, second, _ = self.items()
        self.assertGreater(similarity_score(first, second), 0)

    def test_unrelated_items_have_zero_score(self) -> None:
        first, _, third = self.items()
        self.assertEqual(similarity_score(first, third), 0.0)

    def test_compare_contains_shared_tags_and_words(self) -> None:
        first, second, _ = self.items()
        match = compare_items(first, second)
        self.assertIn("python", match.shared_tags)
        self.assertIn("indexing", match.shared_words)
        self.assertIn("1", similarity_explanation(match))

    def test_neighbors_exclude_self_and_limit(self) -> None:
        first, second, third = self.items()
        matches = nearest_neighbors(first, [first, second, third], limit=1)
        self.assertEqual(len(matches), 1)
        self.assertNotEqual(matches[0].related_id, first.item_id)

    def test_keyword_overlap_is_stable(self) -> None:
        first, second, _ = self.items()
        self.assertIn("learn", keyword_overlap(first, second))


if __name__ == "__main__":
    unittest.main()
