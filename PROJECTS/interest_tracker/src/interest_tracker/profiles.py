"""Interest profile construction used by recommendation and reports."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from .models import InterestItem
from .utils import clamp


@dataclass(frozen=True)
class InterestProfile:
    preferred_tags: tuple[str, ...]
    active_sources: tuple[str, ...]
    average_views: float
    completion_rate: float

    def as_dict(self) -> dict[str, object]:
        return {
            "preferred_tags": list(self.preferred_tags),
            "active_sources": list(self.active_sources),
            "average_views": round(self.average_views, 3),
            "completion_rate": round(self.completion_rate, 3),
        }


class ProfileBuilder:
    """Build a small explainable profile from local interest history."""

    def __init__(self, minimum_tag_count: int = 1) -> None:
        self.minimum_tag_count = max(1, minimum_tag_count)

    def build(self, items: list[InterestItem], limit: int = 5) -> InterestProfile:
        if not items:
            return InterestProfile((), (), 0.0, 0.0)
        tag_counts = Counter(tag for item in items for tag in item.tags)
        source_counts = Counter(item.source for item in items)
        preferred_tags = tuple(tag for tag, count in tag_counts.most_common()
                               if count >= self.minimum_tag_count)[:limit]
        active_sources = tuple(source for source, _ in source_counts.most_common())[:limit]
        average_views = sum(item.views for item in items) / len(items)
        completion_rate = sum(item.completed for item in items) / len(items)
        return InterestProfile(preferred_tags, active_sources, average_views, clamp(completion_rate))

    def compare(self, first: InterestProfile, second: InterestProfile) -> dict[str, object]:
        return {
            "new_tags": sorted(set(second.preferred_tags) - set(first.preferred_tags)),
            "removed_tags": sorted(set(first.preferred_tags) - set(second.preferred_tags)),
            "view_delta": round(second.average_views - first.average_views, 3),
            "completion_delta": round(second.completion_rate - first.completion_rate, 3),
        }


def profile_from_items(items: list[InterestItem], limit: int = 5) -> InterestProfile:
    return ProfileBuilder().build(items, limit)

