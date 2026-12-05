"""Workspace Kernel command value objects and operation constants."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


COMMAND_OPERATIONS = (
    "create_goal",
    "update_goal",
    "delete_goal",
    "create_module",
    "update_module",
    "delete_module",
    "create_implementation",
    "bind_implementation",
    "create_relation",
    "declare_module",
    "declare_modules",
    "derive_module_relations",
    "change_ownership",
    "transfer_project_ownership",
    "record_file_change",
    "record_file_changes",
)

WRITE_OPERATIONS = COMMAND_OPERATIONS
COMMAND_STATUSES = ("accepted", "rejected")


@dataclass(frozen=True)
class Command:
    """One Workspace Kernel command attempt, accepted or rejected."""

    command_id: str
    actor: str
    operation: str
    parameters: dict[str, Any]
    reason: str
    project_id: str | None = None
    target_type: str | None = None
    target_id: str | None = None
    status: str = "accepted"
    error: str | None = None
    created_at: str = ""

    def to_row(self) -> tuple[Any, ...]:
        import json

        return (
            self.command_id,
            self.project_id,
            self.actor,
            self.operation,
            self.target_type,
            self.target_id,
            json.dumps(self.parameters, ensure_ascii=False, default=str),
            self.reason,
            self.status,
            self.error,
            self.created_at,
        )
