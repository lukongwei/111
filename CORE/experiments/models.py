"""实验系统的结构化对象。

设计边界（必须保持）：

- 这里的对象只描述「实验」「任务卡」「运行」「Trace 事件」「指标」「分析结果」，
  不承载 Workspace 正式工程状态（Problem / Goal / Module / Implementation / Code）。
- ``prompt`` 是实验唯一发送给 Agent 的任务文本；Baseline 与 Workspace 必须使用
  逐字节相同的 prompt，``TaskCard.prompt_hash`` 就是这一约束的可验证凭据。
- ``condition`` 是结构化枚举，禁止用自然语言判断实验条件。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
import hashlib
import json
import uuid
from typing import Any


# ----------------------------------------------------------------------
# 基础工具
# ----------------------------------------------------------------------
def utc_now() -> str:
    """返回 UTC ISO 时间戳（毫秒精度），全系统统一使用。"""

    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


def prompt_hash(prompt: str) -> str:
    """prompt 的稳定指纹：用于证明 Baseline / Workspace 使用同一段文本。"""

    return hashlib.sha256(prompt.encode("utf-8")).hexdigest()


def stable_json(value: Any) -> str:
    """稳定的 JSON 序列化（排序键），用于持久化和指纹计算。"""

    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


# ----------------------------------------------------------------------
# 枚举
# ----------------------------------------------------------------------
class Condition(str, Enum):
    """实验条件。唯一被允许改变的自变量是 Workspace 是否可用。"""

    BASELINE = "baseline"
    WORKSPACE = "workspace"

    @property
    def workspace_enabled(self) -> bool:
        return self is Condition.WORKSPACE


class WorkspaceSetting(str, Enum):
    """实验运行器上的 Workspace 开关（GUI 的 [OFF] [ON] [BOTH]）。"""

    OFF = "off"
    ON = "on"
    BOTH = "both"

    @property
    def conditions(self) -> tuple[Condition, ...]:
        if self is WorkspaceSetting.OFF:
            return (Condition.BASELINE,)
        if self is WorkspaceSetting.ON:
            return (Condition.WORKSPACE,)
        return (Condition.BASELINE, Condition.WORKSPACE)


class DebugSetting(str, Enum):
    """Debug 开关。实验模式默认 ON，正式运行默认 OFF。"""

    ON = "on"
    OFF = "off"

    @property
    def enabled(self) -> bool:
        return self is DebugSetting.ON

    @classmethod
    def from_flag(cls, value: bool) -> "DebugSetting":
        return cls.ON if value else cls.OFF


class ExperimentStatus(str, Enum):
    DRAFT = "draft"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class EventType(str, Enum):
    """Debugger 记录的可观测事件类型。

    Debugger 只记录事实，不判断对错：它记录“Agent 调用了 grep”，
    不记录“这一步是错误的”。
    """

    RUN_STARTED = "RunStarted"
    CONTEXT_REQUESTED = "ContextRequested"
    CONTEXT_RETURNED = "ContextReturned"
    TOOL_CALL_STARTED = "ToolCallStarted"
    TOOL_CALL_FINISHED = "ToolCallFinished"
    FILE_READ = "FileRead"
    FILE_CHANGED = "FileChanged"
    COMMAND_ISSUED = "CommandIssued"
    COMMAND_FINISHED = "CommandFinished"
    TEST_STARTED = "TestStarted"
    TEST_FINISHED = "TestFinished"
    ERROR = "Error"
    RUN_FINISHED = "RunFinished"
    # 扩展：Workspace 不可用时实验运行器拒绝 Agent 的工具调用（结构化权限事实）。
    WORKSPACE_ACCESS_DENIED = "WorkspaceAccessDenied"


#: Trace 事件的规范类型名，用于校验。
EVENT_TYPES = frozenset(item.value for item in EventType)

#: Trace 事件来源，标识事实由谁产生。
EVENT_SOURCES = (
    "runner",       # 实验运行器
    "debugger",     # Debugger 自身
    "agent",        # Agent 决策
    "tool",         # 工具执行层
    "gateway",      # Workspace Gateway
    "workspace-context",  # ContextEngine / Workspace 上下文
    "filesystem",   # 直接文件系统访问
    "permission",   # 实验条件权限判定
    "process",      # 子进程 / 命令执行
)


class Verdict(str, Enum):
    """第一层盲测结论。禁止把「成本下降但成功率下降」称为优化。"""

    INSUFFICIENT_DATA = "insufficient_data"
    COST_REDUCTION = "cost_reduction"
    SUCCESS_IMPROVEMENT = "success_improvement"
    NO_SIGNIFICANT_CHANGE = "no_significant_change"
    COST_REGRESSION = "cost_regression"
    REGRESSION = "regression"
    EFFICIENCY_GAIN_WITH_SUCCESS_REGRESSION = "efficiency_gain_with_success_regression"


VERDICT_LABELS: dict[str, str] = {
    Verdict.INSUFFICIENT_DATA.value: "数据不足，尚不能比较",
    Verdict.COST_REDUCTION.value: "成本下降且成功率未退化",
    Verdict.SUCCESS_IMPROVEMENT.value: "成功率提升",
    Verdict.NO_SIGNIFICANT_CHANGE.value: "未观察到显著差异",
    Verdict.COST_REGRESSION.value: "成本上升",
    Verdict.REGRESSION.value: "成本上升且成功率下降",
    Verdict.EFFICIENCY_GAIN_WITH_SUCCESS_REGRESSION.value:
        "Efficiency Gain With Success Regression（成本下降但成功率下降，不得称为优化）",
}

#: 第一层盲测使用的成本指标（Workspace - Baseline）。
LAYER1_METRICS = (
    "success_rate",
    "input_tokens",
    "output_tokens",
    "total_tokens",
    "tool_calls",
    "steps",
    "duration_ms",
    "cost",
)

#: 第一层派生指标：按「每个成功任务」归一化。
DERIVED_METRICS = (
    "cost_per_success",
    "tokens_per_success",
    "steps_per_success",
    "tool_calls_per_success",
)

METRIC_LABELS: dict[str, str] = {
    "success_rate": "成功率",
    "input_tokens": "输入 Token",
    "output_tokens": "输出 Token",
    "total_tokens": "总 Token",
    "tool_calls": "工具调用",
    "steps": "步数",
    "duration_ms": "耗时(ms)",
    "cost": "成本",
    "cost_per_success": "每次成功成本",
    "tokens_per_success": "每次成功 Token",
    "steps_per_success": "每次成功步数",
    "tool_calls_per_success": "每次成功工具调用",
}


# ----------------------------------------------------------------------
# Debugger / Trace
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class TraceEvent:
    """一条原始可观测事件。写入 Debug Cache 后不可修改。"""

    event_id: str
    run_id: str
    sequence: int
    timestamp: str
    event_type: str
    source: str
    payload: dict[str, Any] = field(default_factory=dict)
    duration_ms: float | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "run_id": self.run_id,
            "sequence": self.sequence,
            "timestamp": self.timestamp,
            "event_type": self.event_type,
            "source": self.source,
            "payload": dict(self.payload),
            "duration_ms": self.duration_ms,
        }


# ----------------------------------------------------------------------
# Experiment / Task / Run
# ----------------------------------------------------------------------
@dataclass
class Experiment:
    """一次可完整复现的 A/B 实验定义。"""

    experiment_id: str
    name: str
    description: str = ""
    created_at: str = field(default_factory=utc_now)
    model: str = "reference-replay-agent"
    model_parameters: dict[str, Any] = field(default_factory=dict)
    repository: str = ""
    git_commit: str | None = None
    task_set: list[str] = field(default_factory=list)
    workspace_conditions: list[str] = field(
        default_factory=lambda: [Condition.BASELINE.value, Condition.WORKSPACE.value]
    )
    repeat_count: int = 1
    status: str = ExperimentStatus.DRAFT.value
    seed: int = 0

    def __post_init__(self) -> None:
        for value in self.workspace_conditions:
            if value not in {item.value for item in Condition}:
                raise ValueError(f"未知的实验条件: {value}")
        if self.repeat_count < 1:
            raise ValueError("repeat_count 必须 >= 1")

    def as_dict(self) -> dict[str, Any]:
        return {
            "experiment_id": self.experiment_id,
            "name": self.name,
            "description": self.description,
            "created_at": self.created_at,
            "model": self.model,
            "model_parameters": dict(self.model_parameters),
            "repository": self.repository,
            "git_commit": self.git_commit,
            "task_set": list(self.task_set),
            "workspace_conditions": list(self.workspace_conditions),
            "repeat_count": self.repeat_count,
            "status": self.status,
            "seed": self.seed,
        }


@dataclass
class TaskCard:
    """一张固定的任务卡。

    ``prompt`` 是实验真正发送给 Agent 的任务文本，只描述「要完成什么」「验收」
    「约束」；不得包含「如何使用 Workspace」「该读哪些文件」「用什么实现方案」。
    Baseline 与 Workspace 使用逐字节相同的 prompt。

    ``reference_plan`` 是实验夹具字段，不是 Prompt 的一部分，也永远不会发送给
    Agent：它只被内置的 ``ReplayAgent`` 使用，用来在没有任何 LLM Provider 的
    情况下验证 Runner → Trace → Cache → Analyzer → GUI 全链路。
    """

    task_id: str
    experiment_id: str
    title: str
    prompt: str
    acceptance_criteria: str = ""
    repository: str = ""
    commit: str | None = None
    category: str = "general"
    difficulty: str = "medium"
    created_at: str = field(default_factory=utc_now)
    reference_plan: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        if not self.prompt.strip():
            raise ValueError("task prompt 不能为空")

    @property
    def prompt_hash(self) -> str:
        return prompt_hash(self.prompt)

    def as_dict(self, include_plan: bool = True) -> dict[str, Any]:
        data: dict[str, Any] = {
            "task_id": self.task_id,
            "experiment_id": self.experiment_id,
            "title": self.title,
            "prompt": self.prompt,
            "prompt_hash": self.prompt_hash,
            "acceptance_criteria": self.acceptance_criteria,
            "repository": self.repository,
            "commit": self.commit,
            "category": self.category,
            "difficulty": self.difficulty,
            "created_at": self.created_at,
            "has_reference_plan": self.reference_plan is not None,
        }
        if include_plan:
            data["reference_plan"] = self.reference_plan
        return data


@dataclass
class AgentRun:
    """一次 Agent 实际执行记录。"""

    run_id: str
    experiment_id: str
    task_id: str
    condition: str
    model: str
    attempt: int = 1
    seed: int = 0
    git_commit: str | None = None
    prompt_hash: str = ""
    start_time: str = field(default_factory=utc_now)
    end_time: str | None = None
    duration_ms: float | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    tool_calls: int = 0
    steps: int = 0
    success: bool = False
    failure_reason: str = ""
    changed_files: list[str] = field(default_factory=list)
    test_result: str = "not_run"
    cost: float = 0.0
    model_parameters: dict[str, Any] = field(default_factory=dict)
    environment: dict[str, Any] = field(default_factory=dict)
    workspace_config: dict[str, Any] = field(default_factory=dict)
    debug_config: dict[str, Any] = field(default_factory=dict)
    trace_event_count: int = 0
    final_message: str = ""

    def __post_init__(self) -> None:
        if self.condition not in {item.value for item in Condition}:
            raise ValueError(f"condition 必须是结构化枚举: {self.condition}")

    @property
    def workspace_enabled(self) -> bool:
        return self.condition == Condition.WORKSPACE.value

    def as_dict(self, include_trace_count: bool = True) -> dict[str, Any]:
        data: dict[str, Any] = {
            "run_id": self.run_id,
            "experiment_id": self.experiment_id,
            "task_id": self.task_id,
            "condition": self.condition,
            "model": self.model,
            "attempt": self.attempt,
            "seed": self.seed,
            "git_commit": self.git_commit,
            "prompt_hash": self.prompt_hash,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "duration_ms": self.duration_ms,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "total_tokens": self.total_tokens,
            "tool_calls": self.tool_calls,
            "steps": self.steps,
            "success": self.success,
            "failure_reason": self.failure_reason,
            "changed_files": list(self.changed_files),
            "test_result": self.test_result,
            "cost": self.cost,
            "model_parameters": dict(self.model_parameters),
            "environment": dict(self.environment),
            "workspace_config": dict(self.workspace_config),
            "debug_config": dict(self.debug_config),
            "final_message": self.final_message,
        }
        if include_trace_count:
            data["trace_event_count"] = self.trace_event_count
        return data


#: 规格中的 Run 与实现字段的别名对照，供文档和 GUI 使用。
RUN_FIELD_ALIASES = {"duration": "duration_ms", "run": "AgentRun"}


# ----------------------------------------------------------------------
# 指标与分析结果
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class Metric:
    """一个带单位和样本量的结构化指标值。"""

    name: str
    value: float | int | None
    unit: str = ""
    sample_size: int = 0
    condition: str | None = None
    aggregation: str = "mean"

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "label": METRIC_LABELS.get(self.name, self.name),
            "value": self.value,
            "unit": self.unit,
            "sample_size": self.sample_size,
            "condition": self.condition,
            "aggregation": self.aggregation,
        }


@dataclass
class AnalysisResult:
    """Analyzer 的输出。只读派生数据，绝不回写原始 Trace。"""

    analysis_id: str
    experiment_id: str
    created_at: str = field(default_factory=utc_now)
    analyzer_version: str = "v0.1"
    resamples: int = 10000
    confidence_level: float = 0.95
    seed: int = 0
    status: str = "ok"
    verdict: str = Verdict.INSUFFICIENT_DATA.value
    verdict_label: str = VERDICT_LABELS[Verdict.INSUFFICIENT_DATA.value]
    notes: list[str] = field(default_factory=list)
    task_count: int = 0
    paired_task_count: int = 0
    pair_count: int = 0
    run_count: int = 0
    layer1: dict[str, Any] = field(default_factory=dict)
    layer2: dict[str, Any] = field(default_factory=dict)
    reproducibility: dict[str, Any] = field(default_factory=dict)
    trace_fingerprint: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "analysis_id": self.analysis_id,
            "experiment_id": self.experiment_id,
            "created_at": self.created_at,
            "analyzer_version": self.analyzer_version,
            "resamples": self.resamples,
            "confidence_level": self.confidence_level,
            "seed": self.seed,
            "status": self.status,
            "verdict": self.verdict,
            "verdict_label": self.verdict_label,
            "notes": list(self.notes),
            "task_count": self.task_count,
            "paired_task_count": self.paired_task_count,
            "pair_count": self.pair_count,
            "run_count": self.run_count,
            "layer1": self.layer1,
            "layer2": self.layer2,
            "reproducibility": self.reproducibility,
            "trace_fingerprint": self.trace_fingerprint,
        }
