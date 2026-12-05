"""Agent 工具层：实验运行器在这里控制 Workspace ON / OFF 权限。

实验原则（不要通过修改 Task Prompt 来实现 OFF/ON）：

- ``workspace_context`` 与 ``workspace_request`` 是 Workspace 专属能力，
  只有在 ``condition = workspace`` 时才出现在 ``available_tools()`` 中。
- condition = baseline 时调用它们会被实验条件权限层拒绝，并记录一条
  ``WorkspaceAccessDenied`` 原始事件（来源 source = ``permission``）。
- Baseline 与 Workspace 共享同一个 Prompt、同一个仓库、同一套直接文件系统
  与命令能力；唯一差异是 Workspace Context API 是否可用。

工具层同时是 Trace 的事实来源：每次工具调用、文件读取、文件修改、命令与测试
都会写成原始事件。Debugger 只记录事实，不判断对错。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import hashlib
import os
import subprocess
import sys
import time
from typing import Any, Callable

from CORE.context import ContextEngine
from CORE.context.shaping import (
    diff_lines,
    estimate_tokens,
    read_summary,
    select_lines,
)
from CORE.gateway import ContextGateway
from CORE.gateway.service import ContextGateway as _GatewayClass
from CORE.index import IndexService
from CORE.protocol import ContextBudget, GatewayRequest
from CORE.semantic import SemanticService

from .debugger import Debugger
from .models import EventType


#: 只有 Workspace 可用时才存在的工具。
WORKSPACE_TOOLS = (
    "workspace_context",
    "workspace_request",
    "workspace_command",
    "workspace_record_changes",
    "workspace_impact",
)

#: Baseline 与 Workspace 都具备的工具。
DIRECT_TOOLS = (
    "list_files",
    "search_files",
    "read_file",
    "write_file",
    "run_command",
    "run_tests",
)

ALL_TOOLS = DIRECT_TOOLS + WORKSPACE_TOOLS

#: 每次实验 Run 使用的独立 Gateway 会话预算，避免消耗控制台会话额度。
EXPERIMENT_BUDGET = ContextBudget(
    max_total_tokens=2_000_000,
    max_files=2_000,
    max_read_operations=20_000,
    max_single_file_tokens=100_000,
    max_request_count=50_000,
)

_TEXT_SUFFIXES = (
    ".py", ".md", ".txt", ".toml", ".cfg", ".ini", ".json", ".yaml", ".yml",
    ".js", ".ts", ".html", ".css", ".sql", ".sh", ".ps1",
)

_IGNORED_DIRECTORIES = frozenset({
    ".git", "__pycache__", ".venv", "venv", "node_modules", ".pytest_cache", ".mypy_cache",
})


class ToolPermissionError(PermissionError):
    """实验条件不允许该工具调用。"""


@dataclass
class ToolResult:
    """一次工具调用的结果。``input_tokens`` 是返回给 Agent 的内容量。"""

    tool: str
    ok: bool
    data: Any = None
    error: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    duration_ms: float = 0.0
    test_result: str = "not_run"

    def as_dict(self) -> dict[str, Any]:
        return {
            "tool": self.tool,
            "ok": self.ok,
            "error": self.error,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "duration_ms": self.duration_ms,
            "test_result": self.test_result,
        }


@dataclass
class ToolboxConfig:
    """工具层的运行条件。"""

    work_root: Path
    policy_mode: str = "direct_allowed"
    project_id: str | None = None
    workspace_enabled: bool = False
    agent: str = "experiment-agent"
    run_id: str = "run"
    command_timeout: int = 300
    max_output_chars: int = 20000
    extra_context: dict[str, Any] = field(default_factory=dict)


class AgentToolbox:
    """实验 Agent 唯一允许使用的工具集合。"""

    def __init__(
        self,
        config: ToolboxConfig,
        debugger: Debugger,
        index: IndexService | None = None,
        semantic: SemanticService | None = None,
        kernel: Any = None,
    ) -> None:
        if config.policy_mode not in {"workspace_only", "workspace_first", "direct_allowed"}:
            raise ValueError("policy_mode must be workspace_only, workspace_first or direct_allowed")
        self.config = config
        self.debugger = debugger
        self.work_root = Path(config.work_root).resolve()
        self.workspace_enabled = bool(config.workspace_enabled)
        self._index = index
        self._semantic = semantic
        self._kernel = kernel
        self._gateway: ContextGateway | None = None
        self._context: ContextEngine | None = None
        if self.workspace_enabled and index is not None:
            gateway = _ExperimentGateway(index, session_id=f"experiment:{config.run_id}")
            self._gateway = gateway
            self._context = ContextEngine(gateway, semantic=semantic)
        self._call_counts: dict[str, int] = {}
        self._read_counts: dict[str, int] = {}
        #: 会话工作集：已经投喂过哪些内容（path -> {fingerprint, content}）。
        #: 用来「同一份正文只投喂一次」以及「只回改动 diff」。
        self._delivered: dict[str, dict[str, Any]] = {}

    # ------------------------------------------------------------------
    # 条件控制
    # ------------------------------------------------------------------
    def available_tools(self) -> tuple[str, ...]:
        """当前实验条件下 Agent 可以看到的工具。"""

        if self.config.policy_mode == "workspace_only":
            return WORKSPACE_TOOLS if self.workspace_available else ()
        if self.config.policy_mode == "workspace_first":
            return WORKSPACE_TOOLS if self.workspace_available else DIRECT_TOOLS
        if self.workspace_enabled and self._gateway is not None:
            return ALL_TOOLS
        return DIRECT_TOOLS

    @property
    def workspace_available(self) -> bool:
        return self.workspace_enabled and self._gateway is not None

    def tool_call_counts(self) -> dict[str, int]:
        return dict(self._call_counts)

    def read_counts(self) -> dict[str, int]:
        return dict(self._read_counts)

    def delivered_working_set(self) -> list[dict[str, Any]]:
        """会话工作集快照：投喂过哪些路径、指纹、被读了几次。

        用于实验分析（重复读取、重复投喂），不参与 Agent 可见内容。
        """

        return [
            {
                "path": path,
                "fingerprint": entry["fingerprint"],
                "read_count": self._read_counts.get(path, 0),
            }
            for path, entry in sorted(self._delivered.items())
        ]

    # ------------------------------------------------------------------
    # 统一调用入口
    # ------------------------------------------------------------------
    def call(self, tool: str, arguments: dict[str, Any] | None = None) -> ToolResult:
        """调用一个工具，并把开始/结束/失败都记成原始事件。"""

        arguments = dict(arguments or {})
        available = self.available_tools()
        if tool not in ALL_TOOLS:
            return self._reject(tool, arguments, f"未知工具: {tool}", record_error=True)
        if tool in DIRECT_TOOLS and self.config.policy_mode == "workspace_only":
            return self._reject(tool, arguments, "policy_mode=workspace_only forbids direct tools", record_error=True)
        if (
            tool in DIRECT_TOOLS
            and self.config.policy_mode == "workspace_first"
            and self.workspace_available
        ):
            return self._reject(tool, arguments, "policy_mode=workspace_first forbids direct tools while Workspace is available", record_error=True)
        if tool in WORKSPACE_TOOLS and tool not in available:
            return self._reject(
                tool,
                arguments,
                "Workspace 已关闭：本次实验条件不允许访问 Workspace Context API",
            )
        if tool in DIRECT_TOOLS and tool not in available:
            return self._reject(tool, arguments, f"当前条件不允许工具: {tool}", record_error=True)

        payload = {"tool": tool, "arguments": redact_arguments(arguments)}
        started = time.perf_counter()
        self.debugger.record(EventType.TOOL_CALL_STARTED, "tool", payload)
        self._call_counts[tool] = self._call_counts.get(tool, 0) + 1
        handler: Callable[[dict[str, Any]], ToolResult] = getattr(self, f"_tool_{tool}")
        try:
            result = handler(arguments)
        except Exception as error:  # noqa: BLE001 - 工具失败必须变成可观测事实
            result = ToolResult(tool=tool, ok=False, error=f"{type(error).__name__}: {error}")
            self.debugger.record_error(
                result.error, source="tool", payload={"tool": tool, "arguments": redact_arguments(arguments)}
            )
        result.duration_ms = round((time.perf_counter() - started) * 1000.0, 3)
        self.debugger.record(
            EventType.TOOL_CALL_FINISHED,
            "tool",
            {**result.as_dict(), "arguments": redact_arguments(arguments)},
            duration_ms=result.duration_ms,
        )
        return result

    def _reject(
        self,
        tool: str,
        arguments: dict[str, Any],
        message: str,
        record_error: bool = False,
    ) -> ToolResult:
        """拒绝一次工具调用，并留下结构化事实。"""

        payload = {"tool": tool, "arguments": redact_arguments(arguments), "reason": message,
                   "condition": "workspace" if self.workspace_enabled else "baseline"}
        if tool in WORKSPACE_TOOLS:
            self.debugger.record(EventType.WORKSPACE_ACCESS_DENIED, "permission", payload)
        if record_error:
            self.debugger.record_error(message, source="tool", payload={"tool": tool})
        self.debugger.record(
            EventType.TOOL_CALL_FINISHED, "tool",
            {"tool": tool, "ok": False, "error": message},
        )
        return ToolResult(tool=tool, ok=False, error=message)

    # ------------------------------------------------------------------
    # Workspace 专属工具
    # ------------------------------------------------------------------
    def _tool_workspace_context(self, arguments: dict[str, Any]) -> ToolResult:
        task = _as_text(arguments, "task")
        max_items = _as_int(arguments, "max_items", 8)
        if not task.strip():
            return ToolResult(tool="workspace_context", ok=False, error="task 不能为空")
        if self._context is None or self.config.project_id is None:
            return ToolResult(
                tool="workspace_context", ok=False,
                error="Workspace 上下文不可用：缺少 project_id 或 Context Engine",
            )
        self.debugger.record(
            EventType.CONTEXT_REQUESTED, "workspace-context",
            {"task": task, "max_items": max_items, "project_id": self.config.project_id},
        )
        package = self._context.assemble(
            self.config.project_id, task, agent=self.config.agent, max_items=max_items,
        )
        items: list[dict[str, Any]] = []
        total_tokens = 0
        for item in package.items:
            tokens = estimate_tokens(item.content or "")
            total_tokens += tokens
            items.append({
                "id": item.id,
                "kind": item.kind,
                "path": item.path,
                "score": item.score,
                "reason": item.reason,
                "tokens": tokens,
                "semantic": item.semantic,
                "content": item.content,
            })
        self.debugger.record(
            EventType.CONTEXT_RETURNED, "workspace-context",
            {
                "task": task,
                "project_id": self.config.project_id,
                "item_count": len(items),
                "total_tokens": total_tokens,
                "items": [
                    {key: value for key, value in item.items() if key != "content"}
                    for item in items
                ],
                "reasons": [item["reason"] for item in items],
            },
        )
        return ToolResult(
            tool="workspace_context", ok=True,
            data={"task": task, "items": items, "total_tokens": total_tokens},
            input_tokens=total_tokens,
        )

    def _tool_workspace_request(self, arguments: dict[str, Any]) -> ToolResult:
        if self._gateway is None or self.config.project_id is None:
            return ToolResult(
                tool="workspace_request", ok=False,
                error="Workspace Gateway 不可用：缺少 project_id",
            )
        payload = dict(arguments)
        payload.setdefault("project_id", self.config.project_id)
        payload.setdefault("agent", self.config.agent)
        payload.setdefault("scope", "current_project")
        request = GatewayRequest.from_dict(payload)
        response = self._gateway.handle(request)
        if not response.ok:
            self.debugger.record_error(
                response.error or "Gateway 请求失败", source="gateway",
                payload={"op": request.op, "id": request.id},
            )
            return ToolResult(tool="workspace_request", ok=False, error=response.error or "")
        tokens = 0
        if request.op == "read" and isinstance(response.data, dict):
            content = str(response.data.get("content") or "")
            tokens = estimate_tokens(content)
            self.debugger.record(
                EventType.FILE_READ, "gateway",
                {
                    "path": response.data.get("path"),
                    "object_id": response.data.get("id"),
                    "tokens": tokens,
                    "via": "workspace-gateway",
                    "reason": "通过 Workspace Gateway 读取",
                },
            )
        elif isinstance(response.data, list):
            tokens = estimate_tokens("\n".join(str(item) for item in response.data))
        elif isinstance(response.data, dict):
            tokens = estimate_tokens(str(response.data))
        return ToolResult(
            tool="workspace_request", ok=True, data=response.as_dict(), input_tokens=tokens,
        )

    # ------------------------------------------------------------------
    # Workspace 状态写入（批量，避免"每个对象一次调用"的平方级成本）
    # ------------------------------------------------------------------
    def _tool_workspace_command(self, arguments: dict[str, Any]) -> ToolResult:
        """提交一条 Workspace Kernel 命令（语义写入、ownership 等）。"""

        operation = _as_text(arguments, "operation")
        if not operation:
            return ToolResult(tool="workspace_command", ok=False, error="operation 不能为空")
        parameters = arguments.get("parameters")
        if parameters is not None and not isinstance(parameters, dict):
            return ToolResult(
                tool="workspace_command", ok=False, error="parameters 必须是 JSON 对象",
            )
        reason = _as_text(arguments, "reason") or "Agent 通过 Workspace 提交命令"
        return self._execute_command(operation, dict(parameters or {}), reason)

    def _tool_workspace_record_changes(self, arguments: dict[str, Any]) -> ToolResult:
        """一次登记多个文件变化：一次命令、一次增量刷新。

        等价于批量调用 record_file_change，但只算**一步**——因为每一步都要重发整段历史，
        逐个登记会让"维护状态"本身成为主要成本。
        """

        paths = arguments.get("paths", arguments.get("files"))
        if isinstance(paths, str):
            paths = [paths]
        if not isinstance(paths, list) or not paths:
            return ToolResult(
                tool="workspace_record_changes", ok=False, error="paths 必须是非空数组",
            )
        reason = _as_text(arguments, "reason") or "登记文件变化，使 Workspace 状态与磁盘一致"
        return self._execute_command(
            "record_file_changes", {"paths": [str(item) for item in paths]}, reason,
            tool="workspace_record_changes",
        )

    def _tool_workspace_impact(self, arguments: dict[str, Any]) -> ToolResult:
        """一次查询拿到影响面，替代"十几次 grep 摸依赖链"。"""

        object_type = _as_text(arguments, "object_type")
        object_id = _as_text(arguments, "object_id")
        if not object_type or not object_id:
            return ToolResult(
                tool="workspace_impact", ok=False, error="object_type 与 object_id 不能为空",
            )
        if self._kernel is None or not self.config.project_id:
            return ToolResult(tool="workspace_impact", ok=False, error="Workspace Kernel 不可用")
        candidates = self._kernel.impact(self.config.project_id, object_type, object_id)
        text = "\n".join(
            f"{item.get('object_type')}:{item.get('object_id')} — {item.get('reason', '')}"
            for item in candidates
        )
        return ToolResult(
            tool="workspace_impact", ok=True,
            data={"object_type": object_type, "object_id": object_id,
                  "count": len(candidates), "candidates": candidates},
            input_tokens=estimate_tokens(text),
        )

    def _execute_command(
        self, operation: str, parameters: dict[str, Any], reason: str,
        tool: str = "workspace_command",
    ) -> ToolResult:
        if self._kernel is None:
            return ToolResult(tool=tool, ok=False, error="Workspace Kernel 不可用")
        payload: dict[str, Any] = {
            "actor": self.config.agent,
            "operation": operation,
            "parameters": dict(parameters),
            "reason": reason,
        }
        if self.config.project_id:
            payload["project_id"] = self.config.project_id
            payload["parameters"].setdefault("project_id", self.config.project_id)
        response = self._kernel.execute(payload)
        ok = bool(isinstance(response, dict) and response.get("ok"))
        summary: dict[str, Any] = {
            "operation": operation,
            "status": response.get("status") if isinstance(response, dict) else None,
            "target": response.get("target") if isinstance(response, dict) else None,
            "error": response.get("error") if isinstance(response, dict) else "命令执行失败",
        }
        data = response.get("data") if isinstance(response, dict) else None
        if isinstance(data, dict):
            summary["result"] = {
                key: value for key, value in data.items()
                if key not in {"content", "diff"}
            }
        if not ok:
            self.debugger.record_error(
                str(summary["error"] or "命令被拒绝"), source="workspace-kernel",
                payload={"operation": operation},
            )
        return ToolResult(
            tool=tool, ok=ok, data=summary,
            error="" if ok else str(summary["error"] or "命令被拒绝"),
        )

    # ------------------------------------------------------------------
    # 直接文件系统与命令工具（Baseline / Workspace 都具备）
    # ------------------------------------------------------------------
    def _tool_list_files(self, arguments: dict[str, Any]) -> ToolResult:
        pattern = _as_text(arguments, "pattern") or "**/*"
        limit = _as_int(arguments, "limit", 200)
        paths: list[str] = []
        for path in sorted(self.work_root.glob(pattern)):
            if not path.is_file() or _is_ignored(path.relative_to(self.work_root)):
                continue
            paths.append(path.relative_to(self.work_root).as_posix())
            if len(paths) >= limit:
                break
        return ToolResult(
            tool="list_files", ok=True, data={"paths": paths, "count": len(paths)},
            input_tokens=estimate_tokens("\n".join(paths)),
        )

    def _tool_search_files(self, arguments: dict[str, Any]) -> ToolResult:
        query = _as_text(arguments, "query")
        limit = _as_int(arguments, "limit", 20)
        if not query:
            return ToolResult(tool="search_files", ok=False, error="query 不能为空")
        needle = query.casefold()
        matches: list[dict[str, Any]] = []
        for path in sorted(self.work_root.rglob("*")):
            if len(matches) >= limit:
                break
            if not path.is_file() or _is_ignored(path.relative_to(self.work_root)):
                continue
            if path.suffix.casefold() not in _TEXT_SUFFIXES:
                continue
            try:
                lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                continue
            for number, line in enumerate(lines, start=1):
                if needle in line.casefold():
                    matches.append({
                        "path": path.relative_to(self.work_root).as_posix(),
                        "line": number,
                        "text": line.strip()[:200],
                    })
                    break
        return ToolResult(
            tool="search_files", ok=True,
            data={"query": query, "matches": matches, "count": len(matches)},
            input_tokens=estimate_tokens("\n".join(item["text"] for item in matches)),
        )

    def _tool_read_file(self, arguments: dict[str, Any]) -> ToolResult:
        """读文件默认只回「结构 + 规模 + 指针」，正文要按行范围显式取。

        理由：Agent 的每一步都要把整段历史重发一次，正文一旦进入对话就会被反复计费。
        """

        relative = _as_text(arguments, "path")
        reason = _as_text(arguments, "reason") or "Agent 直接读取文件"
        mode = (_as_text(arguments, "mode") or "summary").casefold()
        if mode not in {"summary", "lines", "full"}:
            return ToolResult(tool="read_file", ok=False,
                              error="mode 必须是 summary|lines|full")
        target = self._resolve(relative)
        if _GatewayClass._is_sensitive_path(relative):
            raise ValueError("敏感文件禁止读取")
        content = target.read_text(encoding="utf-8", errors="replace")
        key = target.relative_to(self.work_root).as_posix()
        shaped = read_summary(key, content)
        self._read_counts[key] = self._read_counts.get(key, 0) + 1
        repeat_index = self._read_counts[key]
        delivered = self._delivered.get(key)

        if mode == "lines":
            start = _as_int(arguments, "start_line", 1)
            end = _as_int(arguments, "end_line", start)
            text = select_lines(content, start, end)
            payload: dict[str, Any] = {
                "path": key, "mode": "lines", "start_line": start,
                "end_line": min(end, shaped["lines"]), "content": text,
                "lines": shaped["lines"],
            }
        elif mode == "full":
            text = content
            payload = {
                "path": key, "mode": "full", "content": text,
                "lines": shaped["lines"], "bytes": shaped["bytes"],
                "note": "已按显式请求返回整份正文；正文此后会随每一步重发，请谨慎使用。",
            }
        elif delivered and delivered["fingerprint"] == shaped["fingerprint"]:
            # 会话工作集：同一份内容只投喂一次。
            text = (f"{key}：内容未变（指纹 {shaped['fingerprint']}），"
                    "不重复提供正文；需要具体行请用 mode=\"lines\"。")
            payload = {
                "path": key, "mode": "unchanged",
                "fingerprint": shaped["fingerprint"], "lines": shaped["lines"],
                "summary": text,
            }
        else:
            text = shaped["summary"]
            payload = {
                "path": key, "mode": "summary", "summary": text,
                "symbols": shaped["symbols"], "lines": shaped["lines"],
                "bytes": shaped["bytes"], "fingerprint": shaped["fingerprint"],
                "full_tokens": shaped["full_tokens"],
                "inline_full_text": shaped.get("inline_full_text", False),
            }
            if delivered and delivered["fingerprint"] != shaped["fingerprint"]:
                change = diff_lines(delivered["content"], content)
                payload["changed_since_last_read"] = {
                    "added_lines": change["added_lines"],
                    "removed_lines": change["removed_lines"],
                    "diff": change["diff"],
                }
                if change["changed"]:
                    text = f"{text}\n\n自上次读取后的改动：\n{change['diff']}"

        self._delivered[key] = {"fingerprint": shaped["fingerprint"], "content": content}
        tokens = estimate_tokens(text)
        self.debugger.record(
            EventType.FILE_READ, "filesystem",
            {"path": key, "mode": mode, "tokens": tokens,
             "full_tokens": shaped["full_tokens"], "reason": reason,
             "via": "direct-filesystem", "repeat_index": repeat_index},
        )
        return ToolResult(
            tool="read_file", ok=True,
            data={**payload, "tokens": tokens},
            input_tokens=tokens,
        )

    def _tool_write_file(self, arguments: dict[str, Any]) -> ToolResult:
        relative = _as_text(arguments, "path")
        content = arguments.get("content")
        if not isinstance(content, str):
            return ToolResult(tool="write_file", ok=False, error="content 必须是字符串")
        target = self._resolve(relative, must_exist_parent=True)
        before = target.read_text(encoding="utf-8", errors="replace") if target.exists() else ""
        before_hash = hashlib.sha256(before.encode("utf-8")).hexdigest() if target.exists() else None
        target.write_text(content, encoding="utf-8")
        after_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
        key = target.relative_to(self.work_root).as_posix()
        self.debugger.record(
            EventType.FILE_CHANGED, "filesystem",
            {
                "path": key,
                "before_hash": before_hash,
                "after_hash": after_hash,
                "bytes_before": len(before.encode("utf-8")),
                "bytes_after": len(content.encode("utf-8")),
            },
        )
        return ToolResult(
            tool="write_file", ok=True,
            data={"path": key, "before_hash": before_hash, "after_hash": after_hash},
            output_tokens=estimate_tokens(content),
        )

    def _tool_run_command(self, arguments: dict[str, Any]) -> ToolResult:
        command = _as_command(arguments.get("command"))
        return self._run(command, tool="run_command", purpose="command")

    def _tool_run_tests(self, arguments: dict[str, Any]) -> ToolResult:
        command = _as_command(arguments.get("command"))
        return self._run(command, tool="run_tests", purpose="test")

    def _run(self, command: list[str], tool: str, purpose: str) -> ToolResult:
        if not command:
            return ToolResult(tool=tool, ok=False, error="command 不能为空")
        display = " ".join(command)
        self.debugger.record(
            EventType.COMMAND_ISSUED, "process",
            {"command": display, "purpose": purpose, "cwd": str(self.work_root)},
        )
        if purpose == "test":
            self.debugger.record(EventType.TEST_STARTED, "process", {"command": display})
        environment = dict(os.environ)
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        environment["PYTHONIOENCODING"] = "utf-8"
        started = time.perf_counter()
        try:
            completed = subprocess.run(
                command,
                cwd=str(self.work_root),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.config.command_timeout,
                env=environment,
                check=False,
            )
            exit_code = completed.returncode
            stdout = completed.stdout or ""
            stderr = completed.stderr or ""
            timed_out = False
        except subprocess.TimeoutExpired as error:
            exit_code = -1
            stdout = error.stdout if isinstance(error.stdout, str) else ""
            stderr = f"命令超时（{self.config.command_timeout}s）"
            timed_out = True
        duration_ms = round((time.perf_counter() - started) * 1000.0, 3)
        stdout_tail = stdout[-self.config.max_output_chars:]
        stderr_tail = stderr[-self.config.max_output_chars:]
        test_result = "not_run"
        if purpose == "test":
            test_result = "passed" if exit_code == 0 else "failed"
            self.debugger.record(
                EventType.TEST_FINISHED, "process",
                {
                    "command": display,
                    "ok": exit_code == 0,
                    "exit_code": exit_code,
                    "stdout_tail": stdout_tail,
                    "stderr_tail": stderr_tail,
                    "timed_out": timed_out,
                },
                duration_ms=duration_ms,
            )
        self.debugger.record(
            EventType.COMMAND_FINISHED, "process",
            {
                "command": display,
                "purpose": purpose,
                "exit_code": exit_code,
                "ok": exit_code == 0,
                "timed_out": timed_out,
                "stdout_tail": stdout_tail,
                "stderr_tail": stderr_tail,
            },
            duration_ms=duration_ms,
        )
        if exit_code != 0 and purpose != "test":
            self.debugger.record_error(
                stderr_tail.strip() or f"命令退出码 {exit_code}",
                source="process",
                payload={"command": display, "exit_code": exit_code},
            )
        tokens = estimate_tokens(stdout_tail + stderr_tail)
        return ToolResult(
            tool=tool,
            ok=exit_code == 0,
            data={
                "command": display,
                "exit_code": exit_code,
                "stdout": stdout_tail,
                "stderr": stderr_tail,
                "timed_out": timed_out,
            },
            error="" if exit_code == 0 else (stderr_tail.strip() or f"命令退出码 {exit_code}"),
            input_tokens=tokens,
            duration_ms=duration_ms,
            test_result=test_result,
        )

    # ------------------------------------------------------------------
    # 路径安全
    # ------------------------------------------------------------------
    def _resolve(self, relative: str, must_exist_parent: bool = False) -> Path:
        if not relative:
            raise ValueError("path 不能为空")
        candidate = Path(relative)
        if candidate.is_absolute():
            raise ValueError("只允许项目内相对路径")
        resolved = (self.work_root / candidate).resolve()
        if resolved != self.work_root and self.work_root not in resolved.parents:
            raise ValueError("路径越界：不允许访问工作目录之外的文件")
        if must_exist_parent and not resolved.parent.is_dir():
            raise ValueError(f"父目录不存在: {resolved.parent}")
        return resolved


class _ExperimentGateway(ContextGateway):
    """每个 Run 一个独立 Gateway 会话，避免消耗控制台会话预算。"""

    def __init__(self, index: IndexService, session_id: str) -> None:
        super().__init__(index)
        self.session_id = session_id
        self.budget = EXPERIMENT_BUDGET
        self._register_budget()


def _is_ignored(relative: Path) -> bool:
    return any(part in _IGNORED_DIRECTORIES for part in relative.parts)


def _as_text(arguments: dict[str, Any], key: str) -> str:
    value = arguments.get(key)
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError(f"{key} 必须是字符串")
    return value


def _as_int(arguments: dict[str, Any], key: str, default: int) -> int:
    value = arguments.get(key, default)
    if isinstance(value, bool):
        raise ValueError(f"{key} 必须是整数")
    try:
        return int(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{key} 必须是整数") from error


def _as_command(value: Any) -> list[str]:
    """把计划里的命令规范化成 argv，支持 ``{python}`` 占位符。"""

    if value is None:
        return []
    if isinstance(value, str):
        parts = [value]
    elif isinstance(value, list) and all(isinstance(item, str) for item in value):
        parts = list(value)
    else:
        raise ValueError("command 必须是字符串或字符串数组")
    return [item.replace("{python}", sys.executable) for item in parts]


def redact_arguments(arguments: dict[str, Any]) -> dict[str, Any]:
    """Trace 中不保存整篇文件内容，只保留长度等形状信息。"""

    redacted: dict[str, Any] = {}
    for key, value in arguments.items():
        if key == "content" and isinstance(value, str):
            redacted[key] = f"<{len(value)} chars>"
        else:
            redacted[key] = value
    return redacted
