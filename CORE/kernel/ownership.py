"""Logical ownership for Workspace Kernel Goal / Module / Implementation."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import threading
from typing import Any, Iterator

from CORE.index.database import IndexDatabase


OWNED_OBJECT_TYPES = {"goal", "module", "implementation"}
ACTOR_KINDS = {"Human", "AI", "System"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def normalize_kind(value: Any, fallback: str = "AI") -> str:
    if isinstance(value, str):
        stripped = value.strip()
        if stripped in ACTOR_KINDS:
            return stripped
        lowered = stripped.lower()
        if lowered in {"human", "ai", "system"}:
            return lowered.capitalize()
    return fallback


def infer_actor_kind(actor: Any, explicit: Any = None) -> str:
    """Infer Human / AI / System from an actor identifier."""

    explicit_kind = normalize_kind(explicit, fallback="") if explicit is not None else ""
    if explicit_kind:
        return explicit_kind
    value = str(actor or "").strip().lower()
    if value == "human" or value.startswith("human:") or value.startswith("human/") or value.startswith("human-"):
        return "Human"
    if value == "system" or value.startswith("system:") or value.startswith("system/") or value.startswith("system-"):
        return "System"
    return "AI"


class OwnershipService:
    """Append-only ownership history with current-owner resolution."""

    def __init__(self, database: IndexDatabase) -> None:
        self.database = database
        self.connection = database.connection
        #: 当前命令的任务会话（线程本地；HTTP 控制台是并发的，不能用实例属性）。
        self._session_local = threading.local()

    # ------------------------------------------------------------------
    # 任务会话
    # ------------------------------------------------------------------

    @contextmanager
    def session_scope(self, session: str | None) -> Iterator[None]:
        """把一条命令绑定到任务会话；AI 之间的接管只在会话内成立。"""

        previous = getattr(self._session_local, "session", None)
        self._session_local.session = session
        try:
            yield
        finally:
            self._session_local.session = previous

    def current_session(self) -> str | None:
        return getattr(self._session_local, "session", None)

    # ------------------------------------------------------------------
    # Actors
    # ------------------------------------------------------------------

    def ensure_actor(self, actor: str, kind: Any = None) -> str:
        actor = str(actor or "").strip()
        if not actor:
            raise ValueError("actor must not be empty")
        resolved = infer_actor_kind(actor, kind)
        self.connection.execute(
            "INSERT OR IGNORE INTO workspace_actors(actor, kind, created_at) VALUES (?, ?, ?)",
            (actor, resolved, _now()),
        )
        row = self.connection.execute(
            "SELECT kind FROM workspace_actors WHERE actor = ?", (actor,)
        ).fetchone()
        if row is not None:
            return str(row[0])
        return resolved

    def actor_kind(self, actor: str) -> str:
        row = self.connection.execute(
            "SELECT kind FROM workspace_actors WHERE actor = ?", (actor,)
        ).fetchone()
        if row is None:
            return infer_actor_kind(actor)
        return str(row[0])

    # ------------------------------------------------------------------
    # Ownership history
    # ------------------------------------------------------------------

    def record_ownership(
        self,
        object_type: str,
        object_id: str,
        owner: str,
        assigned_by: str,
        reason: str,
        command_id: str | None = None,
        previous_owner: str | None = None,
    ) -> dict[str, Any]:
        self._validate_object_type(object_type)
        owner = str(owner or "").strip()
        if not owner:
            raise ValueError("owner must not be empty")
        object_id = str(object_id or "").strip()
        if not object_id:
            raise ValueError("object_id must not be empty")
        self.connection.execute(
            "INSERT INTO workspace_ownership(object_type, object_id, owner, previous_owner, "
            "assigned_by, reason, command_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (object_type, object_id, owner, previous_owner, str(assigned_by or owner),
             str(reason or ""), command_id, _now()),
        )
        current = self.current_owner(object_type, object_id)
        assert current is not None
        return current

    def current_owner(self, object_type: str, object_id: str) -> dict[str, Any] | None:
        self._validate_object_type(object_type)
        row = self.connection.execute(
            "SELECT * FROM workspace_ownership WHERE object_type = ? AND object_id = ? "
            "ORDER BY ownership_id DESC LIMIT 1",
            (object_type, str(object_id)),
        ).fetchone()
        return dict(row) if row is not None else None

    def require_owner(
        self, object_type: str, object_id: str, actor: str, actor_kind: str | None = None,
    ) -> dict[str, Any] | None:
        """Reject actor writes to owned objects. Unowned objects are writable.

        任务会话内的 AI 接管（2026-12-06）：命令带 ``session`` 时，AI 可以改
        另一个 AI 拥有的对象——actor 是自报的，agent 之间的名字差异不是安全边界，
        只是一次多余的 403（E3 实测 7 次）。Human / System 拥有的对象不受影响。
        """

        if object_type not in OWNED_OBJECT_TYPES:
            return None
        current = self.current_owner(object_type, object_id)
        if current is None:
            return None
        if str(current["owner"]) != str(actor):
            session = self.current_session()
            if (
                session
                and self.actor_kind(actor) == "AI"
                and self.actor_kind(str(current["owner"])) == "AI"
            ):
                return current
            raise PermissionError(
                f"actor '{actor}' does not own {object_type} '{object_id}'; "
                f"current owner is '{current['owner']}'"
            )
        return current

    def may_change_ownership(
        self, object_type: str, object_id: str, actor: str, actor_kind: str | None = None,
    ) -> dict[str, Any] | None:
        if object_type not in OWNED_OBJECT_TYPES:
            raise ValueError(f"unsupported ownership object type: {object_type}")
        current = self.current_owner(object_type, object_id)
        if current is None:
            return None
        if str(current["owner"]) == str(actor):
            return current
        if normalize_kind(actor_kind, fallback="") == "Human":
            return current
        raise PermissionError(
            f"actor '{actor}' cannot change ownership of {object_type} '{object_id}'; "
            f"current owner is '{current['owner']}'"
        )

    @staticmethod
    def _validate_object_type(object_type: str) -> None:
        if object_type not in OWNED_OBJECT_TYPES:
            raise ValueError(f"unsupported ownership object type: {object_type}")
