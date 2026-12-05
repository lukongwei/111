"""Adjacent filtering logic used to create useful retrieval noise."""

from __future__ import annotations

from .models import InterestItem


def by_tag(items: list[InterestItem], tag: str | None) -> list[InterestItem]:
    if not tag:
        return list(items)
    wanted = tag.casefold().lstrip("#")
    return [item for item in items if wanted in {value.casefold() for value in item.tags}]


def by_source(items: list[InterestItem], source: str | None) -> list[InterestItem]:
    if not source:
        return list(items)
    return [item for item in items if item.source.casefold() == source.casefold()]


def search_items(items: list[InterestItem], query: str) -> list[InterestItem]:
    words = set(query.casefold().split())
    return [item for item in items if words <= set(f"{item.title} {item.text}".casefold().split())]
