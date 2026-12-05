from __future__ import annotations

from datetime import datetime, timedelta, timezone
import unittest

from interest_tracker.models import EventKind, InterestEvent
from interest_tracker.timeline import TimelineAnalyzer, event_density, timeline_rows


class TimelineContextTests(unittest.TestCase):
    def events(self) -> list[InterestEvent]:
        base = datetime(2026, 10, 1, tzinfo=timezone.utc)
        return [
            InterestEvent("e1", "i1", EventKind.CREATED, base),
            InterestEvent("e2", "i1", EventKind.VIEWED, base + timedelta(days=1)),
            InterestEvent("e3", "i1", EventKind.COMPLETED, base + timedelta(days=2)),
            InterestEvent("e4", "i2", EventKind.CREATED, base),
        ]

    def test_summary_counts_event_kinds(self) -> None:
        summary = TimelineAnalyzer().summarize("i1", self.events())
        self.assertEqual(summary.event_count, 3)
        self.assertEqual(summary.viewed_count, 1)
        self.assertEqual(summary.completed_count, 1)
        self.assertEqual(summary.active_days, 3)

    def test_missing_item_summary_is_empty(self) -> None:
        summary = TimelineAnalyzer().summarize("missing", self.events())
        self.assertEqual(summary.event_count, 0)
        self.assertIsNone(summary.first_seen)

    def test_summary_all_is_sorted(self) -> None:
        summaries = TimelineAnalyzer().summarize_all(self.events())
        self.assertEqual([summary.item_id for summary in summaries], ["i1", "i2"])

    def test_event_counts_and_daily_activity(self) -> None:
        analyzer = TimelineAnalyzer()
        self.assertEqual(analyzer.event_counts(self.events())["viewed"], 1)
        self.assertEqual(len(analyzer.daily_activity(self.events())), 3)

    def test_completion_events_and_rows(self) -> None:
        analyzer = TimelineAnalyzer()
        self.assertEqual(len(analyzer.completion_events(self.events())), 1)
        self.assertEqual(timeline_rows(self.events())[0]["kind"], "created")

    def test_density_is_events_per_active_day(self) -> None:
        self.assertAlmostEqual(event_density(self.events()), 4 / 3)


if __name__ == "__main__":
    unittest.main()
