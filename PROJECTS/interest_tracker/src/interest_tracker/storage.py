"""Small JSONL storage adapter."""

from __future__ import annotations

import json
from pathlib import Path

from .models import InterestEvent, InterestItem


class JsonlStore:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)

    def save(self, item: InterestItem) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(item.to_record(), ensure_ascii=False) + "\n")

    def list_items(self) -> list[InterestItem]:
        if not self.path.exists():
            return []
        items: list[InterestItem] = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                items.append(InterestItem.from_record(json.loads(line)))
        return items

    def replace(self, items: list[InterestItem]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        content = "".join(json.dumps(item.to_record(), ensure_ascii=False) + "\n" for item in items)
        self.path.write_text(content, encoding="utf-8")

    def count(self) -> int:
        return len(self.list_items())


class EventStore:
    """Append-only JSONL event history kept beside the item store."""

    def __init__(self, path: Path | str) -> None:
        path = Path(path)
        self.path = path.with_name(f"{path.stem}.events{path.suffix or '.jsonl'}")

    def append(self, event: InterestEvent) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event.to_record(), ensure_ascii=False) + "\n")

    def list_events(self, item_id: str | None = None) -> list[InterestEvent]:
        if not self.path.exists():
            return []
        events = [InterestEvent.from_record(json.loads(line)) for line in self.path.read_text(encoding="utf-8").splitlines() if line.strip()]
        return [event for event in events if item_id is None or event.item_id == item_id]

    def count(self) -> int:
        return len(self.list_events())


class StorageBundle:
    """Group item and event stores without hiding either persistence boundary."""

    def __init__(self, item_path: Path | str) -> None:
        self.items = JsonlStore(item_path)
        self.events = EventStore(item_path)

    def validate(self) -> dict[str, object]:
        items = self.items.list_items()
        events = self.events.list_events()
        item_ids = {item.item_id for item in items}
        orphan_events = [event.event_id for event in events if event.item_id not in item_ids]
        return {"items": len(items), "events": len(events), "orphan_events": orphan_events,
                "ok": not orphan_events}
