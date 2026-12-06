"""Workspace Kernel domain event model and event-type constants."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


EVENT_TYPES = (
    "GoalCreated",
    "GoalUpdated",
    "GoalDeprecated",
    "ModuleCreated",
    "ModuleUpdated",
    "ModuleDeprecated",
    "ImplementationCreated",
    "ImplementationBound",
    "RelationCreated",
    "OwnershipChanged",
    "FileRecorded",
    "WorkspaceSynced",
)


@dataclass(frozen=True)
class WorkspaceEvent:
    event_id: str
    command_id: str
    event_type: str
    actor: str
    payload: dict[str, Any]
    project_id: str | None = None
    object_type: str | None = None
    object_id: str | None = None
    created_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "command_id": self.command_id,
            "project_id": self.project_id,
            "event_type": self.event_type,
            "actor": self.actor,
            "object_type": self.object_type,
            "object_id": self.object_id,
            "payload": dict(self.payload),
            "created_at": self.created_at,
        }


def event_view(row: Any) -> dict[str, Any]:
    """Convert a sqlite row/dict into the public event dictionary shape."""

    import json

    if hasattr(row, "keys"):
        data = {key: row[key] for key in row.keys()}
    else:
        data = dict(row)
    raw_payload = data.get("payload")
    if isinstance(raw_payload, str):
        try:
            data["payload"] = json.loads(raw_payload)
        except (TypeError, ValueError):
            data["payload"] = raw_payload
    return data
