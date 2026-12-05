"""Small reusable utilities kept independent from orchestration."""

from __future__ import annotations

from datetime import datetime, timezone
import re
import uuid


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def new_id(prefix: str = "item") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


def normalize_text(text: str) -> str:
    return " ".join(text.casefold().strip().split())


def split_words(text: str) -> tuple[str, ...]:
    return tuple(re.findall(r"[a-z0-9][a-z0-9_-]*", normalize_text(text)))


def clamp(value: float, lower: float = 0.0, upper: float = 1.0) -> float:
    return max(lower, min(upper, value))


def age_days(created_at: datetime, now: datetime | None = None) -> float:
    reference = now or utc_now()
    return max(0.0, (reference - created_at).total_seconds() / 86400)
