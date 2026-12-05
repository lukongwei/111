"""Pluggable Agent Bridge service.

``AgentBridgeService`` wraps the existing ConsoleService, ContextGateway and
WorkspaceKernel. It owns no project logic of its own; every action is
delegated to the existing layers and every call is written to the append-only
``agent_behavior_log`` table.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import time
import uuid
from typing import Any

from DASHBOARD.backend.console import ConsoleService
from CORE.index import IndexService
from CORE.kernel import WorkspaceKernel

from .behavior import (
    error_text,
    insert_behavior,
    query_behaviors,
    redact_secrets,
    summarize_result,
)
from .policy import DEFAULT_POLICY_MODE, validate_policy_mode

DIRECT_ACTIONS = frozenset({
    "read_file", "write_file", "list_files", "search_files",
    "run_command", "run_tests", "direct_read", "direct_write",
})

SUPPORTED_ACTIONS = (
    "capabilities",
    "context",
    "request",
    "command",
    "events",
    "impact",
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class AgentBridgeService:
    """Reusable, transport-neutral facade for agent integrations."""

    def __init__(self, database: Any, workspace_root: Any = None, config: Any = None) -> None:
        self.database = database
        self.connection = database.connection
        self.index = IndexService(database)
        self.kernel = WorkspaceKernel(database)
        self.console = ConsoleService(
            self.index, workspace_root=workspace_root, config=config
        )

    # ------------------------------------------------------------------
    # Sessions
    # ------------------------------------------------------------------
    def start_session(
        self,
        agent: Any,
        project_id: Any = None,
        policy_mode: Any = DEFAULT_POLICY_MODE,
        metadata: Any = None,
    ) -> dict[str, Any]:
        agent_text = self._require_text(agent, "agent")
        mode = validate_policy_mode(policy_mode)
        project_text = self._optional_text(project_id)
        if metadata is None:
            metadata = {}
        if not isinstance(metadata, dict):
            raise ValueError("metadata must be a JSON object")
        metadata_text = json.dumps(redact_secrets(metadata), ensure_ascii=False, default=str)
        session_id = f"AS-{uuid.uuid4().hex}"
        now = _utc_now()
        with self.database.transaction() as connection:
            connection.execute(
                "INSERT INTO agent_sessions("
                "session_id, agent, project_id, policy_mode, metadata, "
                "created_at, updated_at"
                ") VALUES (?, ?, ?, ?, ?, ?, ?)",
                (session_id, agent_text, project_text, mode, metadata_text, now, now),
            )
        self._commit_if_needed()
        return self.get_session(session_id)

    def get_session(self, session_id: Any) -> dict[str, Any]:
        row = self.connection.execute(
            "SELECT * FROM agent_sessions WHERE session_id = ?",
            (str(session_id),),
        ).fetchone()
        if row is None:
            raise KeyError(f"unknown agent session: {session_id}")
        return self._session_view(row)

    def session(self, session_id: Any) -> dict[str, Any]:
        return self.get_session(session_id)

    # ------------------------------------------------------------------
    # Tools
    # ------------------------------------------------------------------
    def tool(
        self,
        session_id: Any,
        action: Any,
        arguments: Any = None,
        interface: str = "http",
    ) -> dict[str, Any]:
        """Run one bridge action for a session and log exactly one behavior row."""

        session = self.get_session(session_id)
        action_text = "" if action is None else str(action)
        if arguments is None:
            arguments = {}
        started = time.perf_counter()
        if not isinstance(arguments, dict):
            error = ValueError("arguments must be a JSON object")
            self._record(
                session, action_text, {"_invalid": "[non-object arguments]"},
                {"ok": False, "error": str(error)}, "error", error,
                started, None, interface,
            )
            raise error

        try:
            self._enforce_policy(session, action_text, arguments)
            if action_text not in SUPPORTED_ACTIONS:
                result = {"ok": False, "error": f"unsupported action: {action_text}"}
                self._record(
                    session, action_text, arguments, result, "rejected",
                    result["error"], started, None, interface,
                )
                return result
            result = self._dispatch(session, action_text, arguments)
            command_id = result.get("command_id") if isinstance(result, dict) else None
            status, error = self._status_for(action_text, result)
            self._record(
                session, action_text, arguments, result, status, error,
                started, command_id, interface,
            )
            return result
        except Exception as error:  # noqa: BLE001 - log then let the boundary map it
            self._record(
                session,
                action_text,
                arguments,
                {"ok": False, "error": f"{type(error).__name__}: {error}"},
                "error",
                error,
                started,
                None,
                interface,
            )
            raise

    def behavior(
        self,
        session_id: Any = None,
        project_id: Any = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        return query_behaviors(
            self.connection,
            session_id=session_id or None,
            project_id=project_id or None,
            limit=limit,
        )

    # ------------------------------------------------------------------
    # Action dispatch
    # ------------------------------------------------------------------
    def _dispatch(
        self, session: dict[str, Any], action: str, arguments: dict[str, Any]
    ) -> Any:
        if action == "capabilities":
            return ConsoleService.agent_capabilities()

        if action == "context":
            task = arguments.get("task")
            if not isinstance(task, str) or not task.strip():
                raise ValueError("task is required")
            project_id = self._project_for(session, arguments, required=True)
            agent = arguments.get("agent") or session["agent"]
            max_items = self._int_argument(arguments, "max_items", 8)
            return self.console.agent_context(project_id, task, str(agent), max_items)

        if action == "request":
            payload = dict(arguments)
            project_id = payload.get("project_id") or session.get("project_id")
            if project_id:
                payload["project_id"] = str(project_id)
            payload.setdefault("agent", session["agent"])
            return self.console.agent_request(payload)

        if action == "command":
            return self.kernel.execute(dict(arguments))

        if action == "events":
            project_id = arguments.get("project_id") or session.get("project_id")
            limit = self._int_argument(arguments, "limit", 50)
            return {
                "events": self.kernel.events(
                    str(project_id) if project_id else None, limit
                )
            }

        if action == "impact":
            project_id = self._project_for(session, arguments, required=True)
            object_type = arguments.get("object_type")
            object_id = arguments.get("object_id")
            if not isinstance(object_type, str) or not object_type.strip():
                raise ValueError("object_type is required")
            if not isinstance(object_id, str) or not object_id.strip():
                raise ValueError("object_id is required")
            return {
                "candidates": self.kernel.impact(
                    project_id, object_type.strip(), object_id.strip()
                )
            }

        raise AssertionError(f"unhandled supported action: {action}")

    # ------------------------------------------------------------------
    # Policy enforcement
    # ------------------------------------------------------------------
    @staticmethod
    def _enforce_policy(session: dict[str, Any], action: str, arguments: dict[str, Any]) -> None:
        """Apply policy modes as hard access checks, not just metadata."""

        mode = str(session.get("policy_mode") or "workspace_first")
        requested_mode = arguments.get("policy_mode")
        if requested_mode is not None and str(requested_mode) != mode:
            raise PermissionError("policy_mode cannot be escalated inside a tool call")
        direct_requested = (
            action in DIRECT_ACTIONS
            or bool(arguments.get("direct_access"))
            or bool(arguments.get("allow_direct"))
            or str(arguments.get("scope") or "") == "filesystem"
        )
        if not direct_requested:
            return
        if mode == "workspace_only":
            raise PermissionError("workspace_only forbids direct filesystem or command actions")
        if mode == "workspace_first" and not bool(arguments.get("workspace_unavailable")):
            raise PermissionError(
                "workspace_first allows direct fallback only when workspace_unavailable=true"
            )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _status_for(action: str, result: Any) -> tuple[str, str | None]:
        if isinstance(result, dict) and result.get("ok") is False:
            if result.get("status") == "rejected":
                return "rejected", error_text(result.get("error")) or "rejected"
            return "error", error_text(result.get("error")) or "error"
        return "ok", None

    def _record(
        self,
        session: dict[str, Any],
        action: str,
        arguments: dict[str, Any],
        result: Any,
        status: str,
        error: Any,
        started: float,
        workspace_command_id: str | None,
        interface: str,
    ) -> None:
        duration_ms = max(0, int(round((time.perf_counter() - started) * 1000)))
        with self.database.transaction() as connection:
            insert_behavior(
                connection,
                session_id=session["session_id"],
                agent=session["agent"],
                project_id=session["project_id"],
                policy_mode=session["policy_mode"],
                interface=str(interface or "http"),
                action=action,
                arguments=arguments,
                result_summary=summarize_result(result),
                status=status,
                error=error_text(error),
                duration_ms=duration_ms,
                workspace_command_id=workspace_command_id or None,
                created_at=_utc_now(),
            )
        self._commit_if_needed()

    def _commit_if_needed(self) -> None:
        """Make the audit row durable even if a wrapped service left a transaction open."""

        if self.connection.in_transaction:
            self.connection.commit()

    @staticmethod
    def _session_view(row: Any) -> dict[str, Any]:
        metadata_raw = row["metadata"]
        try:
            metadata = json.loads(metadata_raw) if metadata_raw else {}
        except (TypeError, ValueError):
            metadata = {}
        return {
            "session_id": row["session_id"],
            "agent": row["agent"],
            "project_id": row["project_id"],
            "policy_mode": row["policy_mode"],
            "metadata": metadata,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    @staticmethod
    def _require_text(value: Any, field: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field} is required")
        return value.strip()

    @staticmethod
    def _optional_text(value: Any) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("value must be a string")
        text = value.strip()
        return text or None

    @staticmethod
    def _project_for(
        session: dict[str, Any], arguments: dict[str, Any], required: bool = False
    ) -> str | None:
        value = arguments.get("project_id") or session.get("project_id")
        if value is None or value == "":
            if required:
                raise ValueError("project_id is required")
            return None
        return str(value)

    @staticmethod
    def _int_argument(arguments: dict[str, Any], key: str, default: int) -> int:
        value = arguments.get(key, default)
        if value is None:
            return default
        if isinstance(value, bool):
            raise ValueError(f"{key} must be an integer")
        try:
            return int(value)
        except (TypeError, ValueError) as error:
            raise ValueError(f"{key} must be an integer") from error