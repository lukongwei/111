from __future__ import annotations

import unittest

from interest_tracker.models import InterestItem, InterestQuery
from interest_tracker.queries import QueryEngine, group_by_completion, group_by_source, query_summary


class QueryTests(unittest.TestCase):
    def items(self) -> list[InterestItem]:
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc)
        return [
            InterestItem("1", "Python AST", "learn parser", ("python", "ai"), now, views=3, source="manual"),
            InterestItem("2", "Context budget", "study retrieval", ("context", "ai"), now, completed=True, source="sample"),
            InterestItem("3", "Cooking", "recipes", ("life",), now, source="manual"),
        ]

    def test_query_matches_all_tags(self) -> None:
        result = QueryEngine().execute(self.items(), InterestQuery(tags=("ai", "python")))
        self.assertEqual([item.item_id for item in result], ["1"])

    def test_query_can_filter_completion_and_views(self) -> None:
        result = QueryEngine().execute(self.items(), InterestQuery(completed=False, minimum_views=2))
        self.assertEqual([item.item_id for item in result], ["1"])

    def test_query_limit_is_applied(self) -> None:
        result = QueryEngine().execute(self.items(), InterestQuery(limit=2))
        self.assertEqual(len(result), 2)

    def test_broad_query_has_no_text_or_filters(self) -> None:
        self.assertTrue(InterestQuery().is_broad())

    def test_summary_contains_titles_and_keywords(self) -> None:
        summary = query_summary(self.items(), InterestQuery(text="Python"))
        self.assertEqual(summary["match_count"], 1)
        self.assertEqual(summary["titles"], ["Python AST"])

    def test_group_helpers_preserve_objects(self) -> None:
        items = self.items()
        self.assertEqual(set(group_by_source(items)), {"manual", "sample"})
        self.assertEqual(len(group_by_completion(items)["completed"]), 1)


if __name__ == "__main__":
    unittest.main()
