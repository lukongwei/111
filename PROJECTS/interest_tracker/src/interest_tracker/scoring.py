"""Explainable interest scoring rules."""

from __future__ import annotations

from datetime import datetime

from .models import InterestItem, ParsedText, ScoredItem
from .utils import age_days, clamp
from .weights import ScoreWeights


def recency_factor(item: InterestItem, decay_days: int, now: datetime | None = None) -> float:
    return clamp(1.0 - age_days(item.created_at, now) / max(1, decay_days))


def engagement_factor(item: InterestItem) -> float:
    view_signal = clamp(item.views / 10)
    completion_signal = 0.25 if item.completed else 0.0
    return clamp(view_signal + completion_signal)


def signal_factor(parsed: ParsedText) -> float:
    return clamp(len(parsed.signals) / 4)


def tag_factor(item: InterestItem, preferred_tags: set[str]) -> float:
    if not preferred_tags:
        return 0.0
    return clamp(len(set(item.tags) & preferred_tags) / len(preferred_tags))


def score_item(
    item: InterestItem,
    parsed: ParsedText,
    preferred_tags: set[str] | None = None,
    decay_days: int = 30,
    now: datetime | None = None,
    weights: ScoreWeights | None = None,
) -> ScoredItem:
    tags = preferred_tags or set()
    selected = (weights or ScoreWeights()).normalized()
    parts = {
        "recency": recency_factor(item, decay_days, now) * selected.recency,
        "engagement": engagement_factor(item) * selected.engagement,
        "signals": signal_factor(parsed) * selected.signals,
        "tags": tag_factor(item, tags) * selected.tags,
    }
    reasons = tuple(f"{name}={value:.2f}" for name, value in parts.items() if value > 0)
    return ScoredItem(item, clamp(sum(parts.values())), reasons)


def score_many(
    items: list[InterestItem], parsed_by_id: dict[str, ParsedText], preferred_tags: set[str] | None = None,
    decay_days: int = 30, now: datetime | None = None, weights: ScoreWeights | None = None,
) -> list[ScoredItem]:
    return [score_item(item, parsed_by_id[item.item_id], preferred_tags, decay_days, now, weights) for item in items]
