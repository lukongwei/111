"""Debugger：把 Agent 的可观测行为记录成原始 Trace。

原则：

    Debugger 记录 Agent 的可观测行为，不负责解释行为。

它记录「Agent 调用了 grep」，不记录「这一步是错误的」；判断留给 Analyzer 和 Human。

Debug 开关语义：

- Debug ON：完整写入 TraceEvent 到 Debug Cache。
- Debug OFF：Agent 照常运行，Debugger 只维护计数，不写任何详细 Trace。
  计数（tool_calls / steps 等）属于 Run 的元数据，不是详细轨迹，
  因此关闭 Debug 后 Run 记录仍然完整，Workspace 功能也不受影响。
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator

from .cache import ExperimentCache
from .models import EventType, TraceEvent, new_id, utc_now


#: 事件类型 -> 计数器名称。
COUNTED_EVENTS: dict[str, str] = {
    EventType.TOOL_CALL_STARTED.value: "tool_calls",
    EventType.CONTEXT_REQUESTED.value: "context_requests",
    EventType.FILE_READ.value: "file_reads",
    EventType.FILE_CHANGED.value: "file_changes",
    EventType.COMMAND_ISSUED.value: "commands",
    EventType.TEST_STARTED.value: "tests",
    EventType.ERROR.value: "errors",
    EventType.WORKSPACE_ACCESS_DENIED.value: "workspace_denied",
}


class Debugger:
    """按 Run 维度记录事件、维护计数，并在 Run 结束时落盘。"""

    def __init__(
        self,
        run_id: str,
        cache: ExperimentCache | None = None,
        enabled: bool = True,
    ) -> None:
        self.run_id = run_id
        self.cache = cache
        self.enabled = bool(enabled)
        self._sequence = 0
        self._buffer: list[TraceEvent] = []
        self._flushed = 0
        self.counts: dict[str, int] = {
            "tool_calls": 0,
            "steps": 0,
            "context_requests": 0,
            "file_reads": 0,
            "file_changes": 0,
            "commands": 0,
            "tests": 0,
            "errors": 0,
            "workspace_denied": 0,
        }

    # ------------------------------------------------------------------
    # 状态
    # ------------------------------------------------------------------
    @property
    def recording(self) -> bool:
        """是否真的会把详细 Trace 写入 Debug Cache。"""

        return self.enabled and self.cache is not None

    @property
    def buffered_events(self) -> list[TraceEvent]:
        return list(self._buffer)

    def count(self, name: str, amount: int = 1) -> None:
        if name not in self.counts:
            self.counts[name] = 0
        self.counts[name] += amount

    def count_step(self) -> None:
        self.count("steps")

    # ------------------------------------------------------------------
    # 记录
    # ------------------------------------------------------------------
    def record(
        self,
        event_type: str | EventType,
        source: str,
        payload: dict[str, Any] | None = None,
        duration_ms: float | None = None,
    ) -> TraceEvent | None:
        """记录一条事实。Debug OFF 时只更新计数并返回 ``None``。"""

        value = event_type.value if isinstance(event_type, EventType) else str(event_type)
        counter = COUNTED_EVENTS.get(value)
        if counter:
            self.count(counter)
        if not self.recording:
            return None

        self._sequence += 1
        event = TraceEvent(
            event_id=new_id("E"),
            run_id=self.run_id,
            sequence=self._sequence,
            timestamp=utc_now(),
            event_type=value,
            source=source,
            payload=dict(payload or {}),
            duration_ms=duration_ms,
        )
        self._buffer.append(event)
        return event

    def record_error(
        self,
        message: str,
        source: str = "tool",
        payload: dict[str, Any] | None = None,
    ) -> TraceEvent | None:
        data = {"message": str(message)}
        data.update(payload or {})
        return self.record(EventType.ERROR, source, data)

    @contextmanager
    def span(
        self,
        started_type: str | EventType,
        finished_type: str | EventType,
        source: str,
        payload: dict[str, Any] | None = None,
    ) -> Iterator[dict[str, Any]]:
        """记录一对「开始 / 结束」事件，并把耗时写进结束事件。"""

        import time

        started = time.perf_counter()
        self.record(started_type, source, payload)
        outcome: dict[str, Any] = {}
        try:
            yield outcome
        finally:
            duration_ms = round((time.perf_counter() - started) * 1000.0, 3)
            self.record(finished_type, source, outcome, duration_ms=duration_ms)

    # ------------------------------------------------------------------
    # 落盘
    # ------------------------------------------------------------------
    def flush(self) -> int:
        """把缓冲的 Trace 写入 Debug Cache；Debug OFF 时不写任何内容。"""

        if not self.recording or not self._buffer:
            return 0
        assert self.cache is not None
        pending = self._buffer[self._flushed:]
        written = self.cache.append_events(pending)
        self._flushed += written
        return written

    def discard(self) -> None:
        self._buffer.clear()
        self._flushed = 0
