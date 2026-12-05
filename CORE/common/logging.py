"""Structured runtime logging for local AI Workspace processes.

Business facts remain in SQLite audit tables (operation_log / token_audit /
workspace_events / experiment trace).  This module adds process-level JSONL
logs for start-up, HTTP requests, module proposals, commands and errors.
"""

from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any


LOGGER_NAME = "aiworkspace"
DEFAULT_LEVEL = "INFO"
DEFAULT_MAX_BYTES = 5 * 1024 * 1024
DEFAULT_BACKUP_COUNT = 5
logging.getLogger(LOGGER_NAME).addHandler(logging.NullHandler())

_SENSITIVE_KEYS = frozenset({
    "password", "passwd", "secret", "token", "credential", "credentials",
    "api_key", "apikey", "private_key", "authorization",
})


def _redact(value: Any, key: str = "") -> Any:
    lowered = key.casefold()
    if any(marker in lowered for marker in _SENSITIVE_KEYS):
        return "***"
    if isinstance(value, dict):
        return {str(k): _redact(v, str(k)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_redact(item) for item in value]
    return value


class JsonLineFormatter(logging.Formatter):
    """One JSON object per line, safe for files and streaming tailers."""

    def format(self, record: logging.LogRecord) -> str:
        component = record.name
        if component.startswith(LOGGER_NAME + "."):
            component = component[len(LOGGER_NAME) + 1:]
        fields = _redact(getattr(record, "fields", {}) or {})
        payload = {
            "timestamp": datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "component": component,
            "event": getattr(record, "event", record.getMessage()),
            "fields": fields,
        }
        return json.dumps(payload, ensure_ascii=False, default=str)


def log_path(logs_dir: Path | str) -> Path:
    return Path(logs_dir).resolve() / "runtime" / "application.jsonl"


def configure_logging(
    logs_dir: Path | str,
    *,
    level: str = DEFAULT_LEVEL,
    max_bytes: int = DEFAULT_MAX_BYTES,
    backup_count: int = DEFAULT_BACKUP_COUNT,
    force: bool = False,
) -> Path:
    """Configure the dedicated ``aiworkspace`` logger and return the log path."""

    logger = logging.getLogger(LOGGER_NAME)
    target = log_path(logs_dir)
    for handler in list(logger.handlers):
        if not force and getattr(handler, "_aiworkspace_handler", False):
            return target
        logger.removeHandler(handler)
        handler.close()
    target.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        target,
        maxBytes=max(1024, int(max_bytes)),
        backupCount=max(0, int(backup_count)),
        encoding="utf-8",
    )
    handler._aiworkspace_handler = True  # type: ignore[attr-defined]
    handler.setFormatter(JsonLineFormatter())
    logger.addHandler(handler)
    logger.setLevel(getattr(logging, str(level or DEFAULT_LEVEL).upper(), logging.INFO))
    logger.propagate = False
    return target


def reset_logging() -> None:
    logger = logging.getLogger(LOGGER_NAME)
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()


def get_logger(component: str) -> logging.Logger:
    return logging.getLogger(f"{LOGGER_NAME}.{component}")


def log_event(component: str, event: str, *, level: int = logging.INFO, **fields: Any) -> None:
    logger = get_logger(component)
    if not logger.isEnabledFor(level):
        return
    logger.log(level, event, extra={"event": event, "fields": _redact(fields)})


def read_recent_events(
    logs_dir: Path | str,
    *,
    limit: int = 100,
    level: str | None = None,
    component: str | None = None,
) -> list[dict[str, Any]]:
    """Read newest log events first, across the current file and rotations."""

    limit_value = int(limit)
    if limit_value < 1 or limit_value > 1000:
        raise ValueError("limit must be between 1 and 1000")
    runtime_dir = Path(logs_dir).resolve() / "runtime"
    current = runtime_dir / "application.jsonl"
    backups: list[tuple[int, Path]] = []
    if runtime_dir.is_dir():
        for candidate in runtime_dir.glob("application.jsonl.*"):
            suffix = candidate.name.rsplit(".", 1)[-1]
            if suffix.isdigit():
                backups.append((int(suffix), candidate))
    backups.sort(key=lambda item: item[0], reverse=True)
    files = [candidate for _, candidate in backups] + [current]
    wanted_level = str(level).upper() if level else None
    wanted_component = str(component) if component else None
    events: deque[dict[str, Any]] = deque(maxlen=limit_value)
    for file_path in files:
        if not file_path.is_file():
            continue
        try:
            lines = file_path.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in lines:
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                event = {
                    "timestamp": "",
                    "level": "RAW",
                    "component": "runtime",
                    "event": "unparseable_log_line",
                    "fields": {"raw": line[:500]},
                }
            if wanted_level and str(event.get("level", "")).upper() != wanted_level:
                continue
            if wanted_component and str(event.get("component", "")) != wanted_component:
                continue
            events.append(event)
    return list(reversed(events))
