"""Behavior logging and query helpers for the Agent Bridge.

The helpers stay independent of HTTP so a future stdio MCP server or CLI
adapter can reuse the same append-only audit trail.
"""

from __future__ import annotations

import json
from typing import Any

ARGUMENTS_LIMIT = 4000
RESULT_SUMMARY_LIMIT = 600
ERROR_LIMIT = 500

_SECRET_MARKERS = (
    "api_key",
    "apikey",
    "secret",
    "token",
    "password",
    "passwd",
    "authorization",
    "credential",
    "private_key",
    "access_key",
)


def redact_secrets(value: Any) -> Any:
    """Recursively replace secret-looking values before they are persisted."""

    if isinstance(value, dict):
        redacted: dict[str, Any] = {}
        for key, item in value.items():
            key_text = str(key)
            folded = key_text.casefold()
            if any(marker in folded for marker in _SECRET_MARKERS):
                redacted[key_text] = "[REDACTED]"
            else:
                redacted[key_text] = redact_secrets(item)
        return redacted
    if isinstance(value, (list, tuple)):
        return [redact_secrets(item) for item in value]
    return value


def to_json(value: Any, limit: int | None = None) -> str:
    """Serialize *value* with a hard upper bound on the stored text length."""

    try:
        text = json.dumps(redact_secrets(value), ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        text = json.dumps(str(value), ensure_ascii=False)
    if limit is not None and len(text) > limit:
        return text[:limit]
    return text


def arguments_json(arguments: Any) -> str:
    return to_json(arguments, ARGUMENTS_LIMIT)


def summarize_result(result: Any) -> str:
    """Return a compact, truncated, secret-free summary of a tool result."""

    return to_json(result, RESULT_SUMMARY_LIMIT)


def error_text(error: Any) -> str | None:
    if error is None:
        return None
    text = str(error)
    if not text:
        return None
    return text[:ERROR_LIMIT]


def decode_arguments(raw: Any) -> Any:
    if not isinstance(raw, str):
        return raw
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return raw


def insert_behavior(
    connection: Any,
    *,
    session_id: str,
    agent: str,
    project_id: str | None,
    policy_mode: str,
    interface: str,
    action: str,
    arguments: Any,
    result_summary: str,
    status: str,
    error: str | None,
    duration_ms: int,
    workspace_command_id: str | None,
    created_at: str,
) -> int:
    """Insert one append-only behavior row and return its id."""

    cursor = connection.execute(
        "INSERT INTO agent_behavior_log("
        "session_id, agent, project_id, policy_mode, interface, action, "
        "arguments, result_summary, status, error, duration_ms, "
        "workspace_command_id, created_at"
        ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            session_id,
            agent,
            project_id,
            policy_mode,
            interface,
            action,
            arguments_json(arguments),
            result_summary,
            status,
            error,
            int(duration_ms),
            workspace_command_id,
            created_at,
        ),
    )
    return int(cursor.lastrowid)


def query_behaviors(
    connection: Any,
    session_id: str | None = None,
    project_id: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """Return newest-first behavior rows with JSON arguments decoded."""

    try:
        limit_value = int(limit)
    except (TypeError, ValueError) as error:
        raise ValueError("limit must be an integer") from error
    if limit_value < 1:
        raise ValueError("limit must be a positive integer")
    limit_value = min(limit_value, 1000)

    sql = "SELECT * FROM agent_behavior_log"
    clauses: list[str] = []
    parameters: list[Any] = []
    if session_id:
        clauses.append("session_id = ?")
        parameters.append(str(session_id))
    if project_id:
        clauses.append("project_id = ?")
        parameters.append(str(project_id))
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY behavior_id DESC LIMIT ?"
    parameters.append(limit_value)

    rows = connection.execute(sql, parameters).fetchall()
    return [behavior_view(row) for row in rows]


def behavior_view(row: Any) -> dict[str, Any]:
    data = {key: row[key] for key in row.keys()}
    data["arguments"] = decode_arguments(data.get("arguments"))
    return data