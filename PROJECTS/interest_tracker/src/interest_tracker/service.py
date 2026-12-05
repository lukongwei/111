"""Application use cases connecting parser, scoring, recommender and storage."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from pathlib import Path

from .config import AppConfig, ensure_config_directory
from .filters import by_source, by_tag, search_items
from .models import (
    ActivitySummary, ContextPackage, ContextSnippet, EventKind, InterestEvent,
    InterestItem, InterestQuery, Recommendation, SimilarityMatch,
)
from .metrics import InterestMetrics, calculate_metrics
from .parser import parse_text
from .profiles import InterestProfile, profile_from_items
from .recommender import filter_candidates, rank_recommendations
from .reports import (
    build_report, report_by_source, report_by_tag, report_completion_by_tag,
    report_event_quality, report_quality, report_ranked_titles,
    report_recommendation_reasons, report_recommendation_spread,
    report_retrieval_readiness, report_source_balance, report_tag_pairs,
    report_text_lengths, report_title_lengths, report_view_histogram,
)
from .scoring import score_many
from .queries import QueryEngine
from .similarity import nearest_neighbors
from .storage import JsonlStore, StorageBundle
from .timeline import TimelineAnalyzer
from .utils import new_id, utc_now
from .validators import require_limit, require_non_negative, require_text


class InterestService:
    """Coordinate domain operations while keeping storage replaceable."""

    def __init__(self, config: AppConfig, store: JsonlStore | None = None) -> None:
        self.config = config
        ensure_config_directory(config)
        self.store = store or JsonlStore(config.data_file)
        self.events = StorageBundle(config.data_file).events
        self.query_engine = QueryEngine()
        self.timeline = TimelineAnalyzer()

    def add_item(self, title: str, text: str, tags: str | list[str] | None = None, source: str = "manual") -> InterestItem:
        title = require_text(title, "title")
        text = require_text(text, "text")
        parsed = parse_text(f"{title} {text}", tags)
        item = InterestItem(new_id("interest"), title, parsed.normalized, parsed.tags, utc_now(), source=source)
        self.store.save(item)
        self.events.append(InterestEvent(new_id("event"), item.item_id, EventKind.CREATED, item.created_at))
        return item

    def import_items(self, items: list[InterestItem]) -> int:
        for item in items:
            self.store.save(item)
            self.events.append(InterestEvent(new_id("event"), item.item_id, EventKind.CREATED, item.created_at, note="import"))
        return len(items)

    def list_items(self, tag: str | None = None, source: str | None = None, query: str | None = None) -> list[InterestItem]:
        items = self.store.list_items()
        tags = (tag,) if tag else ()
        return self.query_engine.execute(items, InterestQuery(query or "", tags, source))

    def mark_viewed(self, item_id: str) -> InterestItem:
        items = self.store.list_items()
        for index, item in enumerate(items):
            if item.item_id == item_id:
                updated = item.with_view()
                items[index] = updated
                self.store.replace(items)
                self.events.append(InterestEvent(new_id("event"), item_id, EventKind.VIEWED, utc_now()))
                return updated
        raise KeyError(f"unknown item: {item_id}")

    def complete(self, item_id: str) -> InterestItem:
        items = self.store.list_items()
        for index, item in enumerate(items):
            if item.item_id == item_id:
                updated = item.with_completion()
                items[index] = updated
                self.store.replace(items)
                self.events.append(InterestEvent(new_id("event"), item_id, EventKind.COMPLETED, utc_now()))
                return updated
        raise KeyError(f"unknown item: {item_id}")

    def recommend(self, limit: int | None = None, preferred_tags: set[str] | None = None,
                  include_completed: bool = False, now: datetime | None = None) -> list[Recommendation]:
        items = filter_candidates(self.store.list_items(), include_completed)
        parsed = {item.item_id: parse_text(item.text, item.tags) for item in items}
        scored = score_many(items, parsed, preferred_tags, self.config.decay_days, now)
        return rank_recommendations(scored, require_limit(limit or self.config.default_limit), self.config.minimum_score)

    def report(self, limit: int | None = None) -> dict[str, object]:
        items = self.store.list_items()
        recommendations = self.recommend(limit)
        return {**build_report(items, recommendations), "metrics": calculate_metrics(items).as_dict(),
                "profile": profile_from_items(items).as_dict(), "by_source": report_by_source(items),
                "by_tag": report_by_tag(items), "quality": report_quality(items),
                "event_quality": report_event_quality(items, self.events.list_events()),
                "recommendation_spread": report_recommendation_spread(recommendations),
                "tag_pairs": report_tag_pairs(items),
                "title_lengths": report_title_lengths(items), "text_lengths": report_text_lengths(items),
                "source_balance": report_source_balance(items), "completion_by_tag": report_completion_by_tag(items),
                "view_histogram": report_view_histogram(items),
                "retrieval_readiness": report_retrieval_readiness(items),
                "ranked_titles": report_ranked_titles(recommendations),
                "recommendation_reasons": report_recommendation_reasons(recommendations)}

    def metrics(self) -> InterestMetrics:
        return calculate_metrics(self.store.list_items())

    def profile(self, limit: int = 5) -> InterestProfile:
        return profile_from_items(self.store.list_items(), limit)

    def validate_storage(self) -> dict[str, object]:
        items = self.store.list_items()
        invalid = [item.item_id for item in items if not item.title or not item.text]
        validation = StorageBundle(self.config.data_file).validate()
        return {"path": str(Path(self.config.data_file)), "items": len(items), "invalid": invalid,
                "events": validation["events"], "orphan_events": validation["orphan_events"],
                "ok": not invalid and bool(validation["ok"])}

    def adjust_views(self, item_id: str, amount: int) -> InterestItem:
        amount = require_non_negative(amount, "amount")
        item = self.mark_viewed(item_id)
        if amount <= 1:
            return item
        items = self.store.list_items()
        for index, current in enumerate(items):
            if current.item_id == item_id:
                updated = replace(current, views=current.views + amount - 1)
                items[index] = updated
                self.store.replace(items)
                return updated
        return item

    def events_for(self, item_id: str | None = None) -> list[InterestEvent]:
        return self.events.list_events(item_id)

    def query(self, query: InterestQuery) -> list[InterestItem]:
        return self.query_engine.execute(self.store.list_items(), query)

    def similar(self, item_id: str, limit: int = 5) -> list[SimilarityMatch]:
        items = self.store.list_items()
        target = next((item for item in items if item.item_id == item_id), None)
        if target is None:
            raise KeyError(f"unknown item: {item_id}")
        return nearest_neighbors(target, items, limit)

    def activity(self, item_id: str) -> ActivitySummary:
        if not any(item.item_id == item_id for item in self.store.list_items()):
            raise KeyError(f"unknown item: {item_id}")
        return self.timeline.summarize(item_id, self.events.list_events())

    def context(self, task: str, limit: int = 5, max_characters: int = 4000) -> ContextPackage:
        task = require_text(task, "task")
        candidates = self.query(InterestQuery(text=task, limit=limit))
        if not candidates:
            candidates = self.store.list_items()[:limit]
        snippets: list[ContextSnippet] = []
        used = 0
        truncated = False
        for item in candidates:
            remaining = max_characters - used
            if remaining <= 0:
                truncated = True
                break
            text = item.text[:remaining]
            if len(text) < len(item.text):
                truncated = True
            snippets.append(ContextSnippet(item.item_id, item.title, text, 1.0, "query match", item.source))
            used += len(text)
        return ContextPackage(task, tuple(snippets), used, truncated)

    def activity_report(self) -> dict[str, object]:
        events = self.events.list_events()
        return {
            "event_counts": self.timeline.event_counts(events),
            "daily_activity": self.timeline.daily_activity(events),
            "summaries": [summary.to_dict() for summary in self.timeline.summarize_all(events)],
        }

    def remove_item(self, item_id: str) -> InterestItem:
        items = self.store.list_items()
        removed = next((item for item in items if item.item_id == item_id), None)
        if removed is None:
            raise KeyError(f"unknown item: {item_id}")
        self.store.replace([item for item in items if item.item_id != item_id])
        return removed

    def duplicate(self, item_id: str, source: str = "duplicate") -> InterestItem:
        original = next((item for item in self.store.list_items() if item.item_id == item_id), None)
        if original is None:
            raise KeyError(f"unknown item: {item_id}")
        return self.add_item(original.title, original.text, list(original.tags), source)

    def reparse(self, item_id: str) -> tuple[str, ...]:
        item = next((current for current in self.store.list_items() if current.item_id == item_id), None)
        if item is None:
            raise KeyError(f"unknown item: {item_id}")
        return parse_text(item.searchable_text(), item.tags).signals
