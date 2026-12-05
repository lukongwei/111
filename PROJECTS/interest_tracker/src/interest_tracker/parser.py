"""Deterministic text parsing for titles, notes and tags."""

from __future__ import annotations

from .models import ParsedText
from .utils import normalize_text, split_words


INTEREST_SIGNALS = frozenset({
    "learn", "learning", "build", "building", "study", "research",
    "python", "ast", "ai", "recommendation", "index", "context",
})


def parse_tags(raw_tags: str | list[str] | tuple[str, ...] | None) -> tuple[str, ...]:
    if raw_tags is None:
        return ()
    values = raw_tags.split(",") if isinstance(raw_tags, str) else raw_tags
    cleaned = {normalize_text(str(value)).lstrip("#") for value in values}
    return tuple(sorted(value for value in cleaned if value))


def parse_text(text: str, tags: str | list[str] | tuple[str, ...] | None = None) -> ParsedText:
    normalized = normalize_text(text)
    tokens = split_words(normalized)
    signals = tuple(sorted(set(tokens) & INTEREST_SIGNALS))
    return ParsedText(normalized, tokens, parse_tags(tags), signals)


def extract_keywords(text: str, limit: int = 8) -> tuple[str, ...]:
    seen: set[str] = set()
    keywords: list[str] = []
    for token in split_words(text):
        if len(token) < 3 or token in seen:
            continue
        seen.add(token)
        keywords.append(token)
        if len(keywords) >= limit:
            break
    return tuple(keywords)


def merge_text(title: str, text: str) -> str:
    return normalize_text(f"{title} {text}")
