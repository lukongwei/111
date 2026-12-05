"""Event history analysis for debugging and context-quality experiments."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, timezone

from .models import ActivitySummary, EventKind, InterestEvent
from .utils import age_days


class TimelineAnalyzer:
    """Turn append-only interaction events into small inspection views."""

    def summarize(self, item_id: str, events: list[InterestEvent]) -> ActivitySummary:
        selected = [event for event in events if event.item_id == item_id]
        if not selected:
            return ActivitySummary(item_id, 0, 0, 0, None, None, 0)
        ordered = sorted(selected, key=lambda event: event.occurred_at)
        first = ordered[0].occurred_at
        last = ordered[-1].occurred_at
        active_days = (last.date() - first.date()).days + 1
        return ActivitySummary(
            item_id=item_id,
            event_count=len(selected),
            viewed_count=sum(event.kind == EventKind.VIEWED for event in selected),
            completed_count=sum(event.kind == EventKind.COMPLETED for event in selected),
            first_seen=first,
            last_seen=last,
            active_days=active_days,
        )

    def summarize_all(self, events: list[InterestEvent]) -> list[ActivitySummary]:
        item_ids = sorted({event.item_id for event in events})
        return [self.summarize(item_id, events) for item_id in item_ids]

    def event_counts(self, events: list[InterestEvent]) -> dict[str, int]:
        counts = Counter(event.kind.value for event in events)
        return dict(sorted(counts.items()))

    def daily_activity(self, events: list[InterestEvent]) -> dict[str, int]:
        counts = Counter(event.occurred_at.date().isoformat() for event in events)
        return dict(sorted(counts.items()))

    def recent_events(self, events: list[InterestEvent], days: int = 7, now: datetime | None = None) -> list[InterestEvent]:
        reference = now or datetime.now(timezone.utc)
        return [event for event in events if age_days(event.occurred_at, reference) <= max(0, days)]

    def active_item_ids(self, events: list[InterestEvent], days: int = 30) -> tuple[str, ...]:
        return tuple(sorted({event.item_id for event in self.recent_events(events, days)}))

    def completion_events(self, events: list[InterestEvent]) -> list[InterestEvent]:
        return [event for event in events if event.kind == EventKind.COMPLETED]


def event_density(events: list[InterestEvent]) -> float:
    if not events:
        return 0.0
    dates = {event.occurred_at.date() for event in events}
    return len(events) / max(1, len(dates))


def timeline_rows(events: list[InterestEvent]) -> list[dict[str, object]]:
    return [
        {"item_id": event.item_id, "kind": event.kind.value, "date": event.occurred_at.date().isoformat(),
         "value": event.value, "note": event.note}
        for event in sorted(events, key=lambda current: current.occurred_at)
    ]
