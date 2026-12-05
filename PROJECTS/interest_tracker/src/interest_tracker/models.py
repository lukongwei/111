"""Domain objects shared by parser, scorer and service layers."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any


@dataclass(frozen=True)
class ParsedText:
    normalized: str
    tokens: tuple[str, ...]
    tags: tuple[str, ...]
    signals: tuple[str, ...]

    def contains(self, term: str) -> bool:
        return term.casefold() in self.tokens

    def signal_ratio(self) -> float:
        return len(self.signals) / max(1, len(self.tokens))


class EventKind(StrEnum):
    """User actions that influence future recommendation scores."""

    CREATED = "created"
    VIEWED = "viewed"
    COMPLETED = "completed"
    SKIPPED = "skipped"
    BOOKMARKED = "bookmarked"


@dataclass(frozen=True)
class InterestEvent:
    event_id: str
    item_id: str
    kind: EventKind
    occurred_at: datetime
    value: float = 1.0
    note: str = ""

    def to_record(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "item_id": self.item_id,
            "kind": self.kind.value,
            "occurred_at": self.occurred_at.isoformat(),
            "value": self.value,
            "note": self.note,
        }

    @classmethod
    def from_record(cls, record: dict[str, Any]) -> "InterestEvent":
        return cls(
            event_id=str(record["event_id"]), item_id=str(record["item_id"]),
            kind=EventKind(str(record["kind"])),
            occurred_at=datetime.fromisoformat(str(record["occurred_at"])),
            value=float(record.get("value", 1.0)), note=str(record.get("note", "")),
        )


@dataclass(frozen=True)
class InterestItem:
    item_id: str
    title: str
    text: str
    tags: tuple[str, ...]
    created_at: datetime
    views: int = 0
    completed: bool = False
    source: str = "manual"

    def searchable_text(self) -> str:
        return " ".join((self.title, self.text, *self.tags))

    def has_tag(self, tag: str) -> bool:
        return tag.casefold().lstrip("#") in {value.casefold() for value in self.tags}

    def with_view(self) -> "InterestItem":
        return InterestItem(self.item_id, self.title, self.text, self.tags, self.created_at,
                            self.views + 1, self.completed, self.source)

    def with_completion(self, completed: bool = True) -> "InterestItem":
        return InterestItem(self.item_id, self.title, self.text, self.tags, self.created_at,
                            self.views, completed, self.source)

    def to_record(self) -> dict[str, Any]:
        record = asdict(self)
        record["created_at"] = self.created_at.isoformat()
        record["tags"] = list(self.tags)
        return record

    @classmethod
    def from_record(cls, record: dict[str, Any]) -> "InterestItem":
        return cls(
            item_id=str(record["item_id"]), title=str(record["title"]),
            text=str(record["text"]), tags=tuple(str(tag) for tag in record.get("tags", [])),
            created_at=datetime.fromisoformat(str(record["created_at"])),
            views=int(record.get("views", 0)), completed=bool(record.get("completed", False)),
            source=str(record.get("source", "manual")),
        )


@dataclass(frozen=True)
class ScoredItem:
    item: InterestItem
    score: float
    reasons: tuple[str, ...] = field(default_factory=tuple)

    def reason_text(self) -> str:
        return "; ".join(self.reasons) if self.reasons else "baseline relevance"

    def above(self, threshold: float) -> bool:
        return self.score >= threshold


@dataclass(frozen=True)
class Recommendation:
    item_id: str
    title: str
    score: float
    reasons: tuple[str, ...]
    tags: tuple[str, ...]

    def primary_tag(self) -> str:
        return self.tags[0] if self.tags else "untagged"

    def is_high_confidence(self) -> bool:
        return self.score >= 0.75

    def to_dict(self) -> dict[str, Any]:
        return {
            "item_id": self.item_id,
            "title": self.title,
            "score": round(self.score, 4),
            "reasons": list(self.reasons),
            "tags": list(self.tags),
        }


@dataclass(frozen=True)
class InterestQuery:
    """A serializable read-side query used by the service and CLI."""

    text: str = ""
    tags: tuple[str, ...] = ()
    source: str | None = None
    completed: bool | None = None
    minimum_views: int = 0
    limit: int = 20

    def normalized_tags(self) -> tuple[str, ...]:
        return tuple(sorted({tag.casefold().lstrip("#") for tag in self.tags if tag.strip()}))

    def is_broad(self) -> bool:
        return not self.text.strip() and not self.tags and self.source is None


@dataclass(frozen=True)
class SimilarityMatch:
    """Explainable relation between two interest records."""

    item_id: str
    related_id: str
    score: float
    shared_tags: tuple[str, ...]
    shared_words: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "item_id": self.item_id,
            "related_id": self.related_id,
            "score": round(self.score, 4),
            "shared_tags": list(self.shared_tags),
            "shared_words": list(self.shared_words),
        }


@dataclass(frozen=True)
class ContextSnippet:
    """A bounded piece of project context suitable for an LLM callback."""

    item_id: str
    title: str
    text: str
    relevance: float
    reason: str
    source: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "item_id": self.item_id,
            "title": self.title,
            "text": self.text,
            "relevance": round(self.relevance, 4),
            "reason": self.reason,
            "source": self.source,
        }


@dataclass(frozen=True)
class ContextPackage:
    """Deterministic context payload used to test downstream LLM adapters."""

    task: str
    snippets: tuple[ContextSnippet, ...]
    total_characters: int
    truncated: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "task": self.task,
            "snippets": [snippet.to_dict() for snippet in self.snippets],
            "total_characters": self.total_characters,
            "truncated": self.truncated,
        }

    def titles(self) -> tuple[str, ...]:
        return tuple(snippet.title for snippet in self.snippets)


@dataclass(frozen=True)
class ActivitySummary:
    """A compact event timeline summary."""

    item_id: str
    event_count: int
    viewed_count: int
    completed_count: int
    first_seen: datetime | None
    last_seen: datetime | None
    active_days: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "item_id": self.item_id,
            "event_count": self.event_count,
            "viewed_count": self.viewed_count,
            "completed_count": self.completed_count,
            "first_seen": self.first_seen.isoformat() if self.first_seen else None,
            "last_seen": self.last_seen.isoformat() if self.last_seen else None,
            "active_days": self.active_days,
        }
