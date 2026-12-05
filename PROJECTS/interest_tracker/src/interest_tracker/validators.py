"""Boundary validation shared by CLI and service."""

from __future__ import annotations


def require_text(value: str, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must not be empty")
    return value.strip()


def require_limit(value: int) -> int:
    if isinstance(value, bool) or value < 1 or value > 100:
        raise ValueError("limit must be between 1 and 100")
    return value


def require_non_negative(value: int, field: str) -> int:
    if isinstance(value, bool) or value < 0:
        raise ValueError(f"{field} must be non-negative")
    return value
