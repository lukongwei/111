from __future__ import annotations

from datetime import datetime, timezone
import unittest

from interest_tracker.metrics import calculate_metrics, engagement_label, score_band
from interest_tracker.models import InterestItem, ScoredItem
from interest_tracker.profiles import InterestProfile, ProfileBuilder, profile_from_items


class ProfileMetricTests(unittest.TestCase):
    def items(self) -> list[InterestItem]:
        now = datetime.now(timezone.utc)
        return [
            InterestItem("1", "Python", "learn", ("python",), now, views=2, source="manual"),
            InterestItem("2", "Context", "study", ("context", "python"), now, views=4, completed=True, source="sample"),
        ]

    def test_profile_counts_tags_sources_and_completion(self) -> None:
        profile = ProfileBuilder().build(self.items())
        self.assertEqual(profile.preferred_tags[0], "python")
        self.assertEqual(profile.active_sources, ("manual", "sample"))
        self.assertEqual(profile.completion_rate, 0.5)

    def test_empty_profile_is_zeroed(self) -> None:
        profile = profile_from_items([])
        self.assertEqual(profile, InterestProfile((), (), 0.0, 0.0))

    def test_profile_compare_reports_changes(self) -> None:
        builder = ProfileBuilder()
        old = builder.build(self.items())
        new = builder.build(self.items() + [InterestItem("3", "AI", "build", ("ai",), old_created := datetime.now(timezone.utc))])
        comparison = builder.compare(old, new)
        self.assertIn("ai", comparison["new_tags"])

    def test_metrics_include_pending_and_tagged_ratio(self) -> None:
        metrics = calculate_metrics(self.items())
        self.assertEqual(metrics.total, 2)
        self.assertEqual(metrics.completed, 1)
        self.assertEqual(metrics.pending, 1)
        self.assertEqual(metrics.tagged_ratio, 1.0)

    def test_metrics_can_include_scores(self) -> None:
        items = self.items()
        scored = [ScoredItem(items[0], 0.4), ScoredItem(items[1], 0.8)]
        self.assertAlmostEqual(calculate_metrics(items, scored).score_average, 0.6)

    def test_engagement_labels_are_stable(self) -> None:
        self.assertEqual(engagement_label(self.items()[0]), "noticed")
        self.assertEqual(engagement_label(self.items()[1]), "completed")

    def test_score_bands_have_three_levels(self) -> None:
        self.assertEqual(score_band(0.9), "high")
        self.assertEqual(score_band(0.5), "medium")
        self.assertEqual(score_band(0.1), "low")


if __name__ == "__main__":
    unittest.main()
