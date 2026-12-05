"""Small deterministic fixture importer for manual Workspace experiments."""

from __future__ import annotations

from .models import InterestItem
from .utils import new_id, utc_now


DEFAULT_ITEMS = (
    ("Python AST", "Learn AST parsing and code indexing", "python,ai"),
    ("Context selection", "Study context budgets and retrieval quality", "context,index"),
    ("Recommendation design", "Research explainable recommendation scoring", "ai,recommendation"),
    ("Testing relations", "Build tests for imports and function calls", "python,testing"),
)


def sample_items() -> list[InterestItem]:
    return [
        InterestItem(new_id("interest"), title, text, tuple(tag.strip() for tag in tags.split(",")), utc_now(), source="sample")
        for title, text, tags in DEFAULT_ITEMS
    ]
