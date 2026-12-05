"""Candidate filtering, ranking and recommendation explanations."""

from __future__ import annotations

from .models import InterestItem, Recommendation, ScoredItem
from .utils import clamp


def filter_candidates(items: list[InterestItem], include_completed: bool = False) -> list[InterestItem]:
    return [item for item in items if include_completed or not item.completed]


def diversify(scored: list[ScoredItem], max_per_tag: int = 3) -> list[ScoredItem]:
    counts: dict[str, int] = {}
    selected: list[ScoredItem] = []
    for candidate in sorted(scored, key=lambda value: (-value.score, value.item.title.casefold())):
        primary = candidate.item.tags[0] if candidate.item.tags else "untagged"
        if counts.get(primary, 0) >= max_per_tag:
            continue
        counts[primary] = counts.get(primary, 0) + 1
        selected.append(candidate)
    return selected


def rank_recommendations(scored: list[ScoredItem], limit: int = 5, minimum_score: float = 0.15) -> list[Recommendation]:
    ranked = diversify([item for item in scored if item.score >= minimum_score])
    return [Recommendation(item.item.item_id, item.item.title, clamp(item.score), item.reasons, item.item.tags)
            for item in ranked[:limit]]


def explain_recommendation(recommendation: Recommendation) -> str:
    reasons = ", ".join(recommendation.reasons) or "baseline relevance"
    return f"{recommendation.title}: score={recommendation.score:.2f}; {reasons}"
