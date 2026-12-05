"""Explicit scoring weights for inspection and controlled experiments."""

from __future__ import annotations

from dataclasses import dataclass

from .utils import clamp


@dataclass(frozen=True)
class ScoreWeights:
    recency: float = 0.30
    engagement: float = 0.25
    signals: float = 0.25
    tags: float = 0.20

    def normalized(self) -> "ScoreWeights":
        total = self.recency + self.engagement + self.signals + self.tags
        if total <= 0:
            raise ValueError("score weights must have a positive total")
        return ScoreWeights(self.recency / total, self.engagement / total,
                            self.signals / total, self.tags / total)

    def as_dict(self) -> dict[str, float]:
        normalized = self.normalized()
        return {"recency": round(normalized.recency, 4), "engagement": round(normalized.engagement, 4),
                "signals": round(normalized.signals, 4), "tags": round(normalized.tags, 4)}


def blend(base: float, adjustment: float, strength: float = 0.2) -> float:
    return clamp(base * (1 - strength) + adjustment * strength)
