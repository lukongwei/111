"""Agent 实验、调试、数据分析系统。

回答两个问题：

1. 在控制其他变量不变的情况下，Workspace 是否降低 Agent 完成软件工程任务的成本？
2. 如果降低了，具体是通过什么 Workspace 机制改变了 Agent 的工程行为？

模块布局（与现有 ``CORE/<domain>/`` 包风格一致，而非机械套用目录模板）：

```text
CORE/experiments/
├── models.py        Experiment / TaskCard / AgentRun / TraceEvent / Metric / AnalysisResult
├── cache.py         Debug Cache（独立 SQLite）与只读 TraceReader
├── debugger.py      Debugger 与 Debug 开关
├── tools.py         条件权限控制的 Agent 工具层（Workspace ON / OFF 在此生效）
├── agents.py        AgentExecutor 边界 + 内置确定性参考 Agent + 子进程 Agent
├── runner.py        Experiment Runner（受控变量、沙箱、Run 记录）
├── analyzer.py      Analyzer（第一层盲测 + Bootstrap CI；第二层机制分析）
└── service.py       应用层门面（GUI / HTTP 只调用这里）
```

铁律：

- Debugger 只记录事实，不解释行为。
- Analyzer 只读 Debug Cache，不修改原始 Trace。
- Debug 数据与 Workspace 正式工程状态分离，关闭 Debugger 不影响 Workspace 功能。
- Workspace ON / OFF 由实验运行器的工具权限控制，不通过修改 Task Prompt 实现。
"""

from .agents import (
    AgentExecutor,
    AgentInvocation,
    AgentOutcome,
    ReferenceReplayAgent,
    SubprocessAgent,
    default_executor,
)
from .analyzer import Analyzer, AnalyzerConfig, bootstrap_pair_difference
from .cache import CacheError, ExperimentCache, TraceReader
from .debugger import Debugger
from .models import (
    AgentRun,
    AnalysisResult,
    Condition,
    DebugSetting,
    EventType,
    Experiment,
    ExperimentStatus,
    Metric,
    TaskCard,
    TraceEvent,
    Verdict,
    WorkspaceSetting,
    prompt_hash,
)
from .runner import ExperimentRunner, RunConfiguration
from .service import ExperimentService
from .tools import AgentToolbox, ToolPermissionError, ToolResult, ToolboxConfig

__all__ = [
    "AgentExecutor",
    "AgentInvocation",
    "AgentOutcome",
    "AgentRun",
    "AgentToolbox",
    "AnalysisResult",
    "Analyzer",
    "AnalyzerConfig",
    "CacheError",
    "Condition",
    "DebugSetting",
    "Debugger",
    "EventType",
    "Experiment",
    "ExperimentCache",
    "ExperimentRunner",
    "ExperimentService",
    "ExperimentStatus",
    "Metric",
    "ReferenceReplayAgent",
    "RunConfiguration",
    "SubprocessAgent",
    "TaskCard",
    "ToolPermissionError",
    "ToolResult",
    "ToolboxConfig",
    "TraceEvent",
    "TraceReader",
    "Verdict",
    "WorkspaceSetting",
    "bootstrap_pair_difference",
    "default_executor",
    "prompt_hash",
]
