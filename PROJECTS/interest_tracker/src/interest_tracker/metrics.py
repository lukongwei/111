"""Deterministic metrics for inspecting fixture quality."""

from __future__ import annotations

from dataclasses import dataclass
from statistics import mean

from .models import InterestItem, ScoredItem
from .utils import clamp


@dataclass(frozen=True)
class InterestMetrics:
    total: int
    completed: int
    pending: int
    average_views: float
    tagged_ratio: float
    source_count: int
    score_average: float = 0.0

    def as_dict(self) -> dict[str, object]:
        return {
            "total": self.total,
            "completed": self.completed,
            "pending": self.pending,
            "average_views": round(self.average_views, 3),
            "tagged_ratio": round(self.tagged_ratio, 3),
            "source_count": self.source_count,
            "score_average": round(self.score_average, 3),
        }


def calculate_metrics(items: list[InterestItem], scored: list[ScoredItem] | None = None) -> InterestMetrics:
    total = len(items)
    if not total:
        return InterestMetrics(0, 0, 0, 0.0, 0.0, 0, 0.0)
    completed = sum(item.completed for item in items)
    tagged = sum(bool(item.tags) for item in items)
    scores = [candidate.score for candidate in scored or []]
    return InterestMetrics(
        total=total,
        completed=completed,
        pending=total - completed,
        average_views=mean(item.views for item in items),
        tagged_ratio=clamp(tagged / total),
        source_count=len({item.source for item in items}),
        score_average=mean(scores) if scores else 0.0,
    )


def engagement_label(item: InterestItem) -> str:
    if item.completed:
        return "completed"
    if item.views >= 5:
        return "high-attention"
    if item.views > 0:
        return "noticed"
    return "unseen"


def score_band(score: float) -> str:
    if score >= 0.75:
        return "high"
    if score >= 0.4:
        return "medium"
    return "low"
