"""Agent 执行器：实验系统与真实 Agent 之间的可插拔边界。

重要说明（不要把它读成 LLM）：

本仓库没有 LLM Provider。为了让 ``Run → Trace → Cache → Analyze → GUI``
全链路可运行、可测试，这里提供一个内置的**确定性参考 Agent**
（``ReferenceReplayAgent``）：它按 Task Card 之外、实验夹具字段
``reference_plan`` 中记录的确定性工具调用计划执行。

- 它不被伪装成 LLM，也不用于对「Workspace 是否降低 LLM 成本」下任何结论。
- 真实实验必须通过 ``SubprocessAgent``（或自行实现 ``AgentExecutor``）接入真实
  Agent；计划字段对真实 Agent 完全无用。

TODO（未实现，不得假装完成）：

- 真实 LLM Provider 适配器。
- 子进程 Agent 的工具权限强制。当前 ``SubprocessAgent`` 只通过环境变量
  ``WORKSPACE_ENABLED`` 与任务包声明条件；拥有本机文件/网络权限的进程理论上仍可
  绕过（与 ``SECURITY_BOUNDARY.md`` 一致：应用层 Gateway 不是 OS 沙箱）。
  真正强制需要独立 OS 用户 / 沙箱 / MCP 工具限制。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import json
import os
import subprocess
import sys
from typing import Any, Protocol, runtime_checkable

from .debugger import Debugger
from .models import Condition, EventType, stable_json, utc_now
from .tools import AgentToolbox, ToolResult, estimate_tokens


@dataclass
class AgentInvocation:
    """一次 Agent 执行的全部输入条件（可完整复现）。"""

    run_id: str
    task_id: str
    prompt: str
    condition: str
    work_root: Path
    scratch_dir: Path
    project_id: str | None
    tools: AgentToolbox
    debugger: Debugger
    model: str = "reference-replay-agent"
    model_parameters: dict[str, Any] = field(default_factory=dict)
    seed: int = 0
    max_steps: int = 40
    reference_plan: dict[str, Any] | None = None
    debug_enabled: bool = True

    @property
    def workspace_enabled(self) -> bool:
        return self.condition == Condition.WORKSPACE.value


@dataclass
class AgentOutcome:
    """Agent 执行结果（由 Runner 补齐 changed_files 等环境事实）。"""

    success: bool
    failure_reason: str = ""
    test_result: str = "not_run"
    steps: int = 0
    tool_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    final_message: str = ""
    transcript: list[dict[str, Any]] = field(default_factory=list)
    changed_files: list[str] = field(default_factory=list)

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens


@runtime_checkable
class AgentExecutor(Protocol):
    """真实 Agent 只需实现这一条方法。"""

    name: str

    def execute(self, invocation: AgentInvocation) -> AgentOutcome:  # pragma: no cover - 协议
        ...


# ----------------------------------------------------------------------
# 内置确定性参考 Agent
# ----------------------------------------------------------------------
class ReferenceReplayAgent:
    """按 ``reference_plan`` 重放确定性工具调用的参考 Agent（实验夹具）。

    ``is_reference_fixture`` 为 True，Run 记录会在 ``model_parameters`` 中携带该标记，
    GUI 与文档据此提示「这不是 LLM 结论」。
    """

    name = "reference-replay-agent"
    is_reference_fixture = True

    def execute(self, invocation: AgentInvocation) -> AgentOutcome:
        plan = invocation.reference_plan or invocation.model_parameters.get("plan") or {}
        raw_steps = plan.get("steps") if isinstance(plan, dict) else None
        if not isinstance(raw_steps, list) or not raw_steps:
            return AgentOutcome(
                success=False,
                failure_reason="Task Card 未提供可重放的 reference_plan，参考 Agent 无法执行",
                final_message="缺少 reference_plan",
            )

        steps = [
            step for step in raw_steps
            if isinstance(step, dict) and _step_applies(step.get("when"), invocation.condition)
        ]
        truncated = False
        if len(steps) > invocation.max_steps:
            steps = steps[: invocation.max_steps]
            truncated = True

        outcome = AgentOutcome(success=True, input_tokens=estimate_tokens(invocation.prompt))
        failure = ""
        # 参考 Agent 的「短期状态」：只保存上一次 Workspace 上下文请求的结果，
        # 让后续步骤真的依赖 Workspace 输出，而不是各走各的固定计划。
        context_state: dict[str, Any] = {"paths": [], "ids": [], "items": []}
        for index, step in enumerate(steps, start=1):
            tool = str(step.get("tool") or "")
            arguments = _substitute(step.get("args") or {}, invocation, context_state)
            invocation.debugger.count_step()
            result = invocation.tools.call(tool, arguments)
            if tool == "workspace_context" and result.ok and isinstance(result.data, dict):
                items = result.data.get("items") or []
                context_state["items"] = items
                context_state["paths"] = [
                    str(item.get("path")) for item in items if item.get("path")
                ]
                context_state["ids"] = [
                    str(item.get("id")) for item in items if item.get("id")
                ]
            outcome.steps = index
            outcome.transcript.append({
                "step": index,
                "tool": tool,
                "arguments": _trim(arguments),
                "ok": result.ok,
                "error": result.error,
                "tokens": result.input_tokens + result.output_tokens,
            })
            outcome.input_tokens += result.input_tokens
            outcome.output_tokens += result.output_tokens + estimate_tokens(stable_json(arguments))
            if result.test_result != "not_run":
                outcome.test_result = result.test_result
            if not result.ok:
                if step.get("optional"):
                    continue
                failure = f"步骤 {index}（{tool}）失败：{result.error}"
                if tool in {"workspace_context", "workspace_request"}:
                    failure = (
                        f"步骤 {index}（{tool}）被实验条件权限拒绝：{result.error}"
                    )
                break

        if truncated and not failure:
            failure = f"计划步骤数超过 max_steps={invocation.max_steps}，执行被截断"

        requires_test = bool((plan.get("success_criteria") or {}).get("require_test_pass", True))
        if not failure and requires_test and outcome.test_result != "passed":
            if outcome.test_result == "not_run":
                failure = "计划未运行任何测试，无法满足验收条件"
            else:
                failure = "测试未通过"

        outcome.success = not failure
        outcome.failure_reason = failure
        outcome.tool_calls = invocation.debugger.counts.get("tool_calls", 0)
        outcome.final_message = (
            f"参考 Agent 完成 {outcome.steps} 步；测试结果 {outcome.test_result}"
            if outcome.success else failure
        )
        return outcome


# ----------------------------------------------------------------------
# 子进程 Agent
# ----------------------------------------------------------------------
class SubprocessAgent:
    """把真实 Agent 作为独立进程运行（推荐的真实实验接入方式）。

    任务包（JSON）写入 ``scratch_dir/task.json``，结果写回 ``scratch_dir/result.json``：

    ```json
    {"success": true, "failure_reason": "", "test_result": "passed",
     "input_tokens": 1200, "output_tokens": 300, "steps": 7, "tool_calls": 9,
     "trace": [{"event_type": "RunStarted", "source": "agent", "payload": {}}]}
    ```

    子进程通过 ``WORKSPACE_ENABLED`` / ``DEBUG_ENABLED`` 环境变量获知实验条件，
    并按任务包声明的 ``tools`` 列表工作。
    """

    name = "subprocess-agent"

    def __init__(self, command: list[str], timeout: int = 3600) -> None:
        if not command:
            raise ValueError("agent command 不能为空")
        self.command = [str(item) for item in command]
        self.timeout = int(timeout)

    def execute(self, invocation: AgentInvocation) -> AgentOutcome:
        scratch = Path(invocation.scratch_dir)
        scratch.mkdir(parents=True, exist_ok=True)
        task_file = scratch / "task.json"
        result_file = scratch / "result.json"
        if result_file.exists():
            result_file.unlink()
        bundle = {
            "run_id": invocation.run_id,
            "task_id": invocation.task_id,
            "prompt": invocation.prompt,
            "condition": invocation.condition,
            "workspace_enabled": invocation.workspace_enabled,
            "project_id": invocation.project_id,
            "work_root": str(invocation.work_root),
            "model": invocation.model,
            "model_parameters": invocation.model_parameters,
            "seed": invocation.seed,
            "max_steps": invocation.max_steps,
            "tools": list(invocation.tools.available_tools()),
            "created_at": utc_now(),
        }
        task_file.write_text(json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8")

        environment = dict(os.environ)
        environment.update({
            "EXPERIMENT_TASK_FILE": str(task_file),
            "EXPERIMENT_RESULT_FILE": str(result_file),
            "EXPERIMENT_RUN_ID": invocation.run_id,
            "EXPERIMENT_CONDITION": invocation.condition,
            "WORKSPACE_ENABLED": "1" if invocation.workspace_enabled else "0",
            "DEBUG_ENABLED": "1" if invocation.debug_enabled else "0",
            "PYTHONIOENCODING": "utf-8",
        })
        invocation.debugger.record(
            EventType.COMMAND_ISSUED, "process",
            {"command": " ".join(self.command), "purpose": "agent", "cwd": str(invocation.work_root)},
        )
        try:
            completed = subprocess.run(
                [item.replace("{python}", sys.executable) for item in self.command],
                cwd=str(invocation.work_root),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.timeout,
                env=environment,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return AgentOutcome(success=False, failure_reason=f"Agent 进程超时（{self.timeout}s）")

        invocation.debugger.record(
            EventType.COMMAND_FINISHED, "process",
            {"command": " ".join(self.command), "purpose": "agent",
             "exit_code": completed.returncode, "stdout_tail": completed.stdout[-4000:],
             "stderr_tail": completed.stderr[-4000:]},
        )
        if not result_file.is_file():
            return AgentOutcome(
                success=False,
                failure_reason=f"Agent 进程未写出结果文件（exit={completed.returncode}）",
                final_message=(completed.stderr or completed.stdout or "")[-2000:],
            )
        try:
            payload = json.loads(result_file.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            return AgentOutcome(success=False, failure_reason=f"结果文件无法解析: {error}")
        if not isinstance(payload, dict):
            return AgentOutcome(success=False, failure_reason="结果文件必须是 JSON 对象")

        for raw_event in payload.get("trace") or []:
            if not isinstance(raw_event, dict):
                continue
            invocation.debugger.record(
                str(raw_event.get("event_type") or "Error"),
                str(raw_event.get("source") or "agent"),
                raw_event.get("payload") if isinstance(raw_event.get("payload"), dict) else {},
                duration_ms=raw_event.get("duration_ms"),
            )
        return AgentOutcome(
            success=bool(payload.get("success")),
            failure_reason=str(payload.get("failure_reason") or ""),
            test_result=str(payload.get("test_result") or "not_run"),
            steps=int(payload.get("steps") or 0),
            tool_calls=int(payload.get("tool_calls") or 0),
            input_tokens=int(payload.get("input_tokens") or 0),
            output_tokens=int(payload.get("output_tokens") or 0),
            final_message=str(payload.get("final_message") or ""),
            changed_files=[str(item) for item in (payload.get("changed_files") or [])],
        )


# ----------------------------------------------------------------------
# 辅助
# ----------------------------------------------------------------------
def default_executor() -> AgentExecutor:
    """默认执行器：内置确定性参考 Agent。"""

    return ReferenceReplayAgent()


def _step_applies(when: Any, condition: str) -> bool:
    if when is None or when == "" or when == "always":
        return True
    if when == "workspace":
        return condition == Condition.WORKSPACE.value
    if when == "baseline":
        return condition == Condition.BASELINE.value
    raise ValueError(f"未知的 when 条件: {when}")


def _substitute(value: Any, invocation: AgentInvocation, context: dict[str, Any]) -> Any:
    """计划中的占位符替换。

    ``$prompt`` / ``$work_root`` / ``$project_id`` 是运行条件。
    ``$context_path_first_source`` / ``$context_path_first`` / ``$context_paths`` /
    ``$context_ids`` / ``$context_count`` 来自上一次 Workspace Context API 的返回，
    因此使用它们的步骤真的依赖 Workspace；Workspace 关闭或返回空上下文时，
    这些占位符会解析为空，后续步骤会明确失败，而不是假装成功。
    """

    if isinstance(value, str):
        if value == "$context_paths":
            return list(context.get("paths") or [])
        if value == "$context_ids":
            return list(context.get("ids") or [])
        if value == "$context_count":
            return len(context.get("paths") or [])
        if value == "$context_path_first":
            paths = context.get("paths") or []
            return paths[0] if paths else ""
        if value == "$context_path_first_source":
            paths = context.get("paths") or []
            for path in paths:
                if path.startswith("src/") or "/src/" in path:
                    return path
            return paths[0] if paths else ""
        if value.startswith("$context_path_containing:"):
            # 计划声明「要改的是包含这段路径片段的文件」，但真实路径来自 Workspace 返回。
            needle = value.split(":", 1)[1]
            for path in context.get("paths") or []:
                if needle in path:
                    return path
            return ""
        return (
            value
            .replace("$prompt", invocation.prompt)
            .replace("$work_root", str(invocation.work_root))
            .replace("$project_id", invocation.project_id or "")
        )
    if isinstance(value, list):
        return [_substitute(item, invocation, context) for item in value]
    if isinstance(value, dict):
        return {key: _substitute(item, invocation, context) for key, item in value.items()}
    return value


def _trim(arguments: dict[str, Any]) -> dict[str, Any]:
    from .tools import redact_arguments

    return redact_arguments(arguments)


__all__ = [
    "AgentExecutor",
    "AgentInvocation",
    "AgentOutcome",
    "ReferenceReplayAgent",
    "SubprocessAgent",
    "ToolResult",
    "default_executor",
]
