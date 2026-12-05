"""Read-side query objects used by the service and manual retrieval experiments."""

from __future__ import annotations

from .models import InterestItem, InterestQuery
from .parser import extract_keywords
from .utils import normalize_text


class QueryEngine:
    """Apply independent query clauses in a predictable order."""

    def execute(self, items: list[InterestItem], query: InterestQuery) -> list[InterestItem]:
        result = sorted(
            [item for item in items if self.matches(item, query)],
            key=lambda item: (item.completed, -item.views, item.title.casefold()),
        )
        return result[:query.limit] if query.limit > 0 else result

    def matches(self, item: InterestItem, query: InterestQuery) -> bool:
        if query.tags and not all(item.has_tag(tag) for tag in query.normalized_tags()):
            return False
        if query.source and item.source.casefold() != query.source.casefold():
            return False
        if query.completed is not None and item.completed != query.completed:
            return False
        if item.views < max(0, query.minimum_views):
            return False
        words = set(normalize_text(query.text).split())
        return not words or words <= set(item.searchable_text().casefold().split())


def query_by_text(items: list[InterestItem], text: str) -> list[InterestItem]:
    return QueryEngine().execute(items, InterestQuery(text=text))


def query_summary(items: list[InterestItem], query: InterestQuery) -> dict[str, object]:
    matches = QueryEngine().execute(items, query)
    return {
        "query": query.text,
        "match_count": len(matches),
        "titles": [item.title for item in matches],
        "keywords": list(extract_keywords(" ".join(item.text for item in matches))),
    }


def group_by_source(items: list[InterestItem]) -> dict[str, list[InterestItem]]:
    grouped: dict[str, list[InterestItem]] = {}
    for item in items:
        grouped.setdefault(item.source, []).append(item)
    return grouped


def group_by_completion(items: list[InterestItem]) -> dict[str, list[InterestItem]]:
    return {
        "completed": [item for item in items if item.completed],
        "pending": [item for item in items if not item.completed],
    }
