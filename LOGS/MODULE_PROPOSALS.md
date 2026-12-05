# AI Workspace 模块边界建议

- 生成时间：2026-12-05T14:09:15+00:00
- 项目：`P-000010`
- 性质：只读建议，不写入语义层，不自动重构代码。

## 算法与约束

- 方法：`constrained_agglomerative_modularity`
- 说明：按关系权重传播分数，并受文件数、行数与 Token 上限约束的确定性图划分
- 分辨率：`1.0`
- 文件上限：`6`
- 目标行数：`1500`
- 硬行数上限：`2200`
- Token 上限：`30000`

## 汇总

- 文件节点：67
- 关系边：113
- 建议模块：25
- 总行数：19594
- 估算 Token：201497
- 模块度：0.51376
- 平均内聚度：0.577616
- 平均耦合度：0.377608

## 建议模块

### MP-001 · CORE

- 职责：边界候选：由规模约束与目录亲和关系形成的文件集合
- 规模：1 个文件 / 2 行 / 约 7 Token
- 内聚度：0.0；耦合度：0.0
- 内部权重：0；外部权重：0
- 超限：否
- 边界理由：
  - 内部关系权重 0.000，跨模块关系权重 0.000，内聚度 0.000，耦合度 0.000。
  - 规模：1 个文件 / 2 行 / 约 7 Token；上限为 6 文件 / 2200 行 / 30000 Token。
- 文件：
  - `CORE/__init__.py`（2 行）

### MP-002 · CORE/adapter

- 职责：边界候选：directory 关系较密的文件集合
- 规模：2 个文件 / 42 行 / 约 304 Token
- 内聚度：1.0；耦合度：0.0
- 内部权重：0.1；外部权重：0
- 超限：否
- 边界理由：
  - 内部关系权重 0.100，跨模块关系权重 0.000，内聚度 1.000，耦合度 0.000。
  - 规模：2 个文件 / 42 行 / 约 304 Token；上限为 6 文件 / 2200 行 / 30000 Token。
  - 主要内部关系：directory。
  - 与现有语义模块重叠最高的是 Agent API（1 个文件，50%）。
- 与现有语义模块的重叠：
  - Agent API（M-000008）：1 个文件，50%
- 文件：
  - `CORE/adapter/__init__.py`（6 行）
  - `CORE/adapter/service.py`（36 行）
- 主要关系证据：
  - `CORE/adapter/__init__.py` ↔ `CORE/adapter/service.py`：{'directory': 1}，权重 0.1

### MP-003 · CORE/agent_bridge

- 职责：Agent 会话、工具 action、策略模式与行为日志
- 规模：4 个文件 / 531 行 / 约 4426 Token
- 内聚度：0.795339；耦合度：0.204661
- 内部权重：7.281938；外部权重：3.747665
- 超限：否
- 边界理由：
  - 内部关系权重 7.282，跨模块关系权重 3.748，内聚度 0.795，耦合度 0.205。
  - 规模：4 个文件 / 531 行 / 约 4426 Token；上限为 6 文件 / 2200 行 / 30000 Token。
  - 主要内部关系：imports、directory、calls。
- 文件：
  - `CORE/agent_bridge/__init__.py`（17 行）
  - `CORE/agent_bridge/behavior.py`（169 行）
  - `CORE/agent_bridge/policy.py`（21 行）
  - `CORE/agent_bridge/service.py`（324 行）
- 主要关系证据：
  - `CORE/agent_bridge/behavior.py` ↔ `CORE/agent_bridge/service.py`：{'calls': 1, 'imports': 1}，权重 3.8581
  - `CORE/agent_bridge/policy.py` ↔ `CORE/agent_bridge/service.py`：{'calls': 1, 'directory': 1, 'imports': 1}，权重 2.4238
  - `CORE/agent_bridge/__init__.py` ↔ `CORE/agent_bridge/policy.py`：{'imports': 1}，权重 0.8
  - `CORE/agent_bridge/__init__.py` ↔ `CORE/agent_bridge/behavior.py`：{'directory': 1}，权重 0.1
  - `CORE/agent_bridge/behavior.py` ↔ `CORE/agent_bridge/policy.py`：{'directory': 1}，权重 0.1

### MP-004 · CORE/audit

- 职责：操作、决策、变更与 Token 审计
- 规模：2 个文件 / 68 行 / 约 775 Token
- 内聚度：1.0；耦合度：0.0
- 内部权重：0.9；外部权重：0
- 超限：否
- 边界理由：
  - 内部关系权重 0.900，跨模块关系权重 0.000，内聚度 1.000，耦合度 0.000。
  - 规模：2 个文件 / 68 行 / 约 775 Token；上限为 6 文件 / 2200 行 / 30000 Token。
  - 主要内部关系：directory、imports。
- 文件：
  - `CORE/audit/__init__.py`（6 行）
  - `CORE/audit/service.py`（62 行）
- 主要关系证据：
  - `CORE/audit/__init__.py` ↔ `CORE/audit/service.py`：{'directory': 1, 'imports': 1}，权重 0.9

### MP-005 · CORE/common

- 职责：边界候选：directory 关系较密的文件集合
- 规模：2 个文件 / 27 行 / 约 158 Token
- 内聚度：0.181818；耦合度：0.818182
- 内部权重：0.1；外部权重：0.9
- 超限：否
- 边界理由：
  - 内部关系权重 0.100，跨模块关系权重 0.900，内聚度 0.182，耦合度 0.818。
  - 规模：2 个文件 / 27 行 / 约 158 Token；上限为 6 文件 / 2200 行 / 30000 Token。
  - 主要内部关系：directory。
- 文件：
  - `CORE/common/__init__.py`（2 行）
  - `CORE/common/app.py`（25 行）
- 主要关系证据：
  - `CORE/common/__init__.py` ↔ `CORE/common/app.py`：{'directory': 1}，权重 0.1

### MP-006 · scripts + CORE/index

- 职责：边界候选：calls、imports、directory 关系较密的文件集合
- 规模：6 个文件 / 873 行 / 约 8420 Token
- 内聚度：0.780269；耦合度：0.219731
- 内部权重：8.7；外部权重：4.9
- 超限：否
- 边界理由：
  - 内部关系权重 8.700，跨模块关系权重 4.900，内聚度 0.780，耦合度 0.220。
  - 规模：6 个文件 / 873 行 / 约 8420 Token；上限为 6 文件 / 2200 行 / 30000 Token。
  - 主要内部关系：calls、imports、directory。
  - 与现有语义模块重叠最高的是 Acceptance Bootstrap（1 个文件，17%）。
- 与现有语义模块的重叠：
  - Acceptance Bootstrap（M-000009）：1 个文件，17%
- 文件：
  - `CORE/common/config.py`（59 行）
  - `CORE/index/cli.py`（53 行）
  - `CORE/index/commands.py`（77 行）
  - `scripts/bootstrap_ai_workspace_semantics.py`（316 行）
  - `scripts/bootstrap_experiment_demo.py`（290 行）
  - `scripts/register_local_projects.py`（78 行）
- 主要关系证据：
  - `CORE/common/config.py` ↔ `CORE/index/cli.py`：{'calls': 1, 'imports': 1}，权重 1.7
  - `CORE/common/config.py` ↔ `CORE/index/commands.py`：{'calls': 1, 'imports': 1}，权重 1.7
  - `CORE/common/config.py` ↔ `scripts/bootstrap_ai_workspace_semantics.py`：{'calls': 1, 'imports': 1}，权重 1.7
  - `CORE/common/config.py` ↔ `scripts/bootstrap_experiment_demo.py`：{'calls': 1, 'imports': 1}，权重 1.7
  - `CORE/common/config.py` ↔ `scripts/register_local_projects.py`：{'calls': 1, 'imports': 1}，权重 1.7

### MP-007 · CORE/context

- 职责：上下文筛选、关系扩展、Token 整形与按需读取
- 规模：1 个文件 / 27 行 / 约 132 Token
- 内聚度：0.0；耦合度：1.0
- 内部权重：0；外部权重：0.1
- 超限：否
- 边界理由：
  - 内部关系权重 0.000，跨模块关系权重 0.100，内聚度 0.000，耦合度 1.000。
  - 规模：1 个文件 / 27 行 / 约 132 Token；上限为 6 文件 / 2200 行 / 30000 Token。
- 文件：
  - `CORE/context/__init__.py`（27 行）

### MP-008 · CORE/context + CORE/gateway

- 职责：边界候选：imports、calls、directory 关系较密的文件集合
- 规模：6 个文件 / 1715 行 / 约 16919 Token
- 内聚度：0.833332；耦合度：0.166668
- 内部权重：18.36899；外部权重：7.347665
- 超限：否
- 边界理由：
  - 内部关系权重 18.369，跨模块关系权重 7.348，内聚度 0.833，耦合度 0.167。
  - 规模：6 个文件 / 1715 行 / 约 16919 Token；上限为 6 文件 / 2200 行 / 30000 Token。
  - 主要内部关系：imports、calls、directory。
  - 与现有语义模块重叠最高的是 Context Engine（2 个文件，33%）。
- 与现有语义模块的重叠：
  - Context Engine（M-000005）：2 个文件，33%
  - Gateway Layer（M-000004）：1 个文件，17%
- 文件：
  - `CORE/context/engine.py`（298 行）
  - `CORE/context/shaping.py`（211 行）
  - `CORE/experiments/tools.py`（774 行）
  - `CORE/gateway/__init__.py`（6 行）
  - `CORE/gateway/service.py`（328 行）
  - `CORE/protocol/models.py`（98 行）
- 主要关系证据：
  - `CORE/experiments/tools.py` ↔ `CORE/context/shaping.py`：{'calls': 1, 'imports': 1}，权重 4.1372
  - `CORE/gateway/service.py` ↔ `CORE/protocol/models.py`：{'calls': 1, 'imports': 1}，权重 3.3126
  - `CORE/context/engine.py` ↔ `CORE/protocol/models.py`：{'calls': 1, 'imports': 1}，权重 2.9477
  - `CORE/context/engine.py` ↔ `CORE/context/shaping.py`：{'calls': 1, 'directory': 1, 'imports': 1}，权重 2.4238
  - `CORE/gateway/service.py` ↔ `CORE/context/shaping.py`：{'calls': 1, 'imports': 1}，权重 2.3238

### MP-009 · CORE/experiments

- 职责：A/B 实验、Trace、Debug Cache 与统计分析
- 规模：3 个文件 / 1114 行 / 约 10008 Token
- 内聚度：0.264648；耦合度：0.735352
- 内部权重：3.671497；外部权重：20.403243
- 超限：否
- 边界理由：
  - 内部关系权重 3.671，跨模块关系权重 20.403，内聚度 0.265，耦合度 0.735。
  - 规模：3 个文件 / 1114 行 / 约 10008 Token；上限为 6 文件 / 2200 行 / 30000 Token。
  - 主要内部关系：calls、imports、directory。
- 文件：
  - `CORE/experiments/__init__.py`（94 行）
  - `CORE/experiments/agents.py`（386 行）
  - `CORE/experiments/runner.py`（634 行）
- 主要关系证据：
  - `CORE/experiments/agents.py` ↔ `CORE/experiments/runner.py`：{'calls': 1, 'imports': 1}，权重 3.5715
  - `CORE/experiments/__init__.py` ↔ `CORE/experiments/agents.py`：{'directory': 1}，权重 0.1

### MP-010 · CORE/experiments

- 职责：A/B 实验、Trace、Debug Cache 与统计分析
- 规模：1 个文件 / 904 行 / 约 8590 Token
- 内聚度：0.0；耦合度：1.0
- 内部权重：0；外部权重：7.884081
- 超限：否
- 边界理由：
  - 内部关系权重 0.000，跨模块关系权重 7.884，内聚度 0.000，耦合度 1.000。
  - 规模：1 个文件 / 904 行 / 约 8590 Token；上限为 6 文件 / 2200 行 / 30000 Token。
- 文件：
  - `CORE/experiments/analyzer.py`（904 行）

### MP-011 · CORE/experiments

- 职责：A/B 实验、Trace、Debug Cache 与统计分析
- 规模：4 个文件 / 1838 行 / 约 16663 Token
- 内聚度：0.553174；耦合度：0.446826
- 内部权重：14.509248；外部权重：23.439659
- 超限：否
- 边界理由：
  - 内部关系权重 14.509，跨模块关系权重 23.440，内聚度 0.553，耦合度 0.447。
  - 规模：4 个文件 / 1838 行 / 约 16663 Token；上限为 6 文件 / 2200 行 / 30000 Token。
  - 主要内部关系：imports、calls、directory。
- 文件：
  - `CORE/experiments/cache.py`（698 行）
  - `CORE/experiments/debugger.py`（167 行）
  - `CORE/experiments/models.py`（481 行）
  - `CORE/experiments/service.py`（492 行）
- 主要关系证据：
  - `CORE/experiments/cache.py` ↔ `CORE/experiments/models.py`：{'calls': 1, 'imports': 1}，权重 3.9364
  - `CORE/experiments/models.py` ↔ `CORE/experiments/service.py`：{'calls': 1, 'imports': 1}，权重 3.9364
  - `CORE/experiments/debugger.py` ↔ `CORE/experiments/models.py`：{'calls': 1, 'directory': 1, 'imports': 1}，权重 3.4126
  - `CORE/experiments/cache.py` ↔ `CORE/experiments/service.py`：{'calls': 1, 'imports': 1}，权重 2.3238
  - `CORE/experiments/cache.py` ↔ `CORE/experiments/debugger.py`：{'directory': 1, 'imports': 1}，权重 0.9

### MP-012 · CORE/semantic + CORE/index

- 职责：边界候选：imports、directory、calls 关系较密的文件集合
- 规模：5 个文件 / 2064 行 / 约 22798 Token
- 内聚度：0.460021；耦合度：0.539979
- 内部权重：5.748494；外部权重：13.495329
- 超限：否
- 边界理由：
  - 内部关系权重 5.748，跨模块关系权重 13.495，内聚度 0.460，耦合度 0.540。
  - 规模：5 个文件 / 2064 行 / 约 22798 Token；上限为 6 文件 / 2200 行 / 30000 Token。
  - 主要内部关系：imports、directory、calls。
  - 与现有语义模块重叠最高的是 Semantic Layer（3 个文件，60%）。
- 与现有语义模块的重叠：
  - Semantic Layer（M-000006）：3 个文件，60%
  - Index Layer（M-000003）：1 个文件，20%
- 文件：
  - `CORE/index/__init__.py`（7 行）
  - `CORE/index/database.py`（606 行）
  - `CORE/semantic/__init__.py`（6 行）
  - `CORE/semantic/models.py`（30 行）
  - `CORE/semantic/service.py`（1415 行）
- 主要关系证据：
  - `CORE/semantic/models.py` ↔ `CORE/semantic/service.py`：{'calls': 1, 'directory': 1, 'imports': 1}，权重 3.2485
  - `CORE/semantic/__init__.py` ↔ `CORE/semantic/models.py`：{'directory': 1, 'imports': 1}，权重 0.9
  - `CORE/index/__init__.py` ↔ `CORE/index/database.py`：{'imports': 1}，权重 0.8
  - `CORE/index/database.py` ↔ `CORE/semantic/service.py`：{'imports': 1}，权重 0.8

### MP-013 · CORE/index

- 职责：项目事实索引、搜索、Symbol 与代码关系
- 规模：6 个文件 / 1480 行 / 约 15202 Token
- 内聚度：0.762801；耦合度：0.237199
- 内部权重：15.551164；外部权重：9.671496
- 超限：否
- 边界理由：
  - 内部关系权重 15.551，跨模块关系权重 9.671，内聚度 0.763，耦合度 0.237。
  - 规模：6 个文件 / 1480 行 / 约 15202 Token；上限为 6 文件 / 2200 行 / 30000 Token。
  - 主要内部关系：calls、imports、directory。
  - 与现有语义模块重叠最高的是 Index Layer（3 个文件，50%）。
- 与现有语义模块的重叠：
  - Index Layer（M-000003）：3 个文件，50%
- 文件：
  - `CORE/index/exclusions.py`（53 行）
  - `CORE/index/metadata.py`（49 行）
  - `CORE/index/models.py`（74 行）
  - `CORE/index/relations.py`（238 行）
  - `CORE/index/service.py`（951 行）
  - `CORE/index/symbols.py`（115 行）
- 主要关系证据：
  - `CORE/index/metadata.py` ↔ `CORE/index/service.py`：{'calls': 1, 'imports': 1}，权重 3.3126
  - `CORE/index/models.py` ↔ `CORE/index/service.py`：{'calls': 1, 'imports': 1}，权重 3.3126
  - `CORE/index/exclusions.py` ↔ `CORE/index/service.py`：{'calls': 1, 'imports': 1}，权重 3.1485
  - `CORE/index/service.py` ↔ `CORE/index/symbols.py`：{'calls': 1, 'directory': 1, 'imports': 1}，权重 2.7888
  - `CORE/index/relations.py` ↔ `CORE/index/service.py`：{'calls': 1, 'imports': 1}，权重 2.6888

### MP-014 · CORE/index

- 职责：项目事实索引、搜索、Symbol 与代码关系
- 规模：1 个文件 / 109 行 / 约 976 Token
- 内聚度：0.0；耦合度：1.0
- 内部权重：0；外部权重：2.523832
- 超限：否
- 边界理由：
  - 内部关系权重 0.000，跨模块关系权重 2.524，内聚度 0.000，耦合度 1.000。
  - 规模：1 个文件 / 109 行 / 约 976 Token；上限为 6 文件 / 2200 行 / 30000 Token。
  - 与现有语义模块重叠最高的是 Index Layer（1 个文件，100%）。
- 与现有语义模块的重叠：
  - Index Layer（M-000003）：1 个文件，100%
- 文件：
  - `CORE/index/search.py`（109 行）

### MP-015 · CORE/kernel

- 职责：命令、事件、所有权、影响候选与写侧一致性
- 规模：6 个文件 / 1943 行 / 约 20997 Token
- 内聚度：0.64773；耦合度：0.35227
- 内部权重：18.242992；外部权重：19.842993
- 超限：否
- 边界理由：
  - 内部关系权重 18.243，跨模块关系权重 19.843，内聚度 0.648，耦合度 0.352。
  - 规模：6 个文件 / 1943 行 / 约 20997 Token；上限为 6 文件 / 2200 行 / 30000 Token。
  - 主要内部关系：imports、calls、directory。
- 文件：
  - `CORE/kernel/__init__.py`（22 行）
  - `CORE/kernel/dispatcher.py`（1206 行）
  - `CORE/kernel/event.py`（65 行）
  - `CORE/kernel/impact.py`（399 行）
  - `CORE/kernel/ownership.py`（156 行）
  - `CORE/kernel/service.py`（95 行）
- 主要关系证据：
  - `CORE/kernel/dispatcher.py` ↔ `CORE/kernel/event.py`：{'calls': 1, 'directory': 1, 'imports': 1}，权重 2.4238
  - `CORE/kernel/ownership.py` ↔ `CORE/kernel/service.py`：{'calls': 1, 'directory': 1, 'imports': 1}，权重 2.4238
  - `CORE/kernel/dispatcher.py` ↔ `CORE/kernel/ownership.py`：{'calls': 1, 'imports': 1}，权重 2.3238
  - `CORE/kernel/dispatcher.py` ↔ `CORE/kernel/service.py`：{'calls': 1, 'imports': 1}，权重 2.3238
  - `CORE/kernel/event.py` ↔ `CORE/kernel/service.py`：{'calls': 1, 'imports': 1}，权重 2.3238

### MP-016 · CORE/kernel

- 职责：命令、事件、所有权、影响候选与写侧一致性
- 规模：1 个文件 / 63 行 / 约 374 Token
- 内聚度：0.0；耦合度：1.0
- 内部权重：0；外部权重：1.8
- 超限：否
- 边界理由：
  - 内部关系权重 0.000，跨模块关系权重 1.800，内聚度 0.000，耦合度 1.000。
  - 规模：1 个文件 / 63 行 / 约 374 Token；上限为 6 文件 / 2200 行 / 30000 Token。
- 文件：
  - `CORE/kernel/command.py`（63 行）

### MP-017 · CORE/kernel

- 职责：命令、事件、所有权、影响候选与写侧一致性
- 规模：1 个文件 / 889 行 / 约 8888 Token
- 内聚度：0.0；耦合度：1.0
- 内部权重：0；外部权重：1.8
- 超限：否
- 边界理由：
  - 内部关系权重 0.000，跨模块关系权重 1.800，内聚度 0.000，耦合度 1.000。
  - 规模：1 个文件 / 889 行 / 约 8888 Token；上限为 6 文件 / 2200 行 / 30000 Token。
- 文件：
  - `CORE/kernel/module_planner.py`（889 行）

### MP-018 · CORE/maintenance

- 职责：项目根目录、扫描失败与孤儿数据健康检查
- 规模：2 个文件 / 38 行 / 约 383 Token
- 内聚度：1.0；耦合度：0.0
- 内部权重：0.9；外部权重：0
- 超限：否
- 边界理由：
  - 内部关系权重 0.900，跨模块关系权重 0.000，内聚度 1.000，耦合度 0.000。
  - 规模：2 个文件 / 38 行 / 约 383 Token；上限为 6 文件 / 2200 行 / 30000 Token。
  - 主要内部关系：directory、imports。
- 文件：
  - `CORE/maintenance/__init__.py`（6 行）
  - `CORE/maintenance/service.py`（32 行）
- 主要关系证据：
  - `CORE/maintenance/__init__.py` ↔ `CORE/maintenance/service.py`：{'directory': 1, 'imports': 1}，权重 0.9

### MP-019 · CORE/protocol

- 职责：跨层结构化请求与响应模型
- 规模：1 个文件 / 6 行 / 约 51 Token
- 内聚度：0.0；耦合度：1.0
- 内部权重：0；外部权重：0.1
- 超限：否
- 边界理由：
  - 内部关系权重 0.000，跨模块关系权重 0.100，内聚度 0.000，耦合度 1.000。
  - 规模：1 个文件 / 6 行 / 约 51 Token；上限为 6 文件 / 2200 行 / 30000 Token。
- 文件：
  - `CORE/protocol/__init__.py`（6 行）

### MP-020 · DASHBOARD

- 职责：边界候选：由规模约束与目录亲和关系形成的文件集合
- 规模：1 个文件 / 2 行 / 约 9 Token
- 内聚度：0.0；耦合度：0.0
- 内部权重：0；外部权重：0
- 超限：否
- 边界理由：
  - 内部关系权重 0.000，跨模块关系权重 0.000，内聚度 0.000，耦合度 0.000。
  - 规模：1 个文件 / 2 行 / 约 9 Token；上限为 6 文件 / 2200 行 / 30000 Token。
- 文件：
  - `DASHBOARD/__init__.py`（2 行）

### MP-021 · DASHBOARD/backend

- 职责：控制台 HTTP API、查询编排与展示适配
- 规模：6 个文件 / 1766 行 / 约 19502 Token
- 内聚度：0.783959；耦合度：0.216041
- 内部权重：9.884081；外部权重：5.447665
- 超限：否
- 边界理由：
  - 内部关系权重 9.884，跨模块关系权重 5.448，内聚度 0.784，耦合度 0.216。
  - 规模：6 个文件 / 1766 行 / 约 19502 Token；上限为 6 文件 / 2200 行 / 30000 Token。
  - 主要内部关系：directory、imports、calls。
  - 与现有语义模块重叠最高的是 Workspace Console（2 个文件，33%）。
- 与现有语义模块的重叠：
  - Workspace Console（M-000007）：2 个文件，33%
  - Agent API（M-000008）：2 个文件，33%
- 文件：
  - `DASHBOARD/backend/__init__.py`（6 行）
  - `DASHBOARD/backend/__main__.py`（15 行）
  - `DASHBOARD/backend/console.py`（896 行）
  - `DASHBOARD/backend/experiments.py`（124 行）
  - `DASHBOARD/backend/server.py`（683 行）
  - `DASHBOARD/backend/service.py`（42 行）
- 主要关系证据：
  - `DASHBOARD/backend/server.py` ↔ `DASHBOARD/backend/experiments.py`：{'calls': 1, 'directory': 1, 'imports': 1}，权重 3.0477
  - `DASHBOARD/backend/console.py` ↔ `DASHBOARD/backend/server.py`：{'calls': 1, 'imports': 1}，权重 2.9477
  - `DASHBOARD/backend/server.py` ↔ `DASHBOARD/backend/service.py`：{'calls': 1, 'directory': 1, 'imports': 1}，权重 2.7888
  - `DASHBOARD/backend/__init__.py` ↔ `DASHBOARD/backend/service.py`：{'imports': 1}，权重 0.8
  - `DASHBOARD/backend/__init__.py` ↔ `DASHBOARD/backend/__main__.py`：{'directory': 1}，权重 0.1

### MP-022 · DASHBOARD/frontend

- 职责：浏览器界面与交互
- 规模：1 个文件 / 3447 行 / 约 40043 Token
- 内聚度：0.0；耦合度：0.0
- 内部权重：0；外部权重：0
- 超限：是
- 边界理由：
  - 内部关系权重 0.000，跨模块关系权重 0.000，内聚度 0.000，耦合度 0.000。
  - 规模：1 个文件 / 3447 行 / 约 40043 Token；上限为 6 文件 / 2200 行 / 30000 Token。
  - 与现有语义模块重叠最高的是 Workspace Console（1 个文件，100%）。
- 与现有语义模块的重叠：
  - Workspace Console（M-000007）：1 个文件，100%
- 文件：
  - `DASHBOARD/frontend/app.js`（3447 行）

### MP-023 · scripts

- 职责：运维、引导与演示脚本
- 规模：1 个文件 / 1 行 / 约 7 Token
- 内聚度：0.0；耦合度：1.0
- 内部权重：0；外部权重：0.1
- 超限：否
- 边界理由：
  - 内部关系权重 0.000，跨模块关系权重 0.100，内聚度 0.000，耦合度 1.000。
  - 规模：1 个文件 / 1 行 / 约 7 Token；上限为 6 文件 / 2200 行 / 30000 Token。
- 文件：
  - `scripts/__init__.py`（1 行）

### MP-024 · scripts

- 职责：运维、引导与演示脚本
- 规模：2 个文件 / 581 行 / 约 5469 Token
- 内聚度：0.5；耦合度：0.5
- 内部权重：0.1；外部权重：0.2
- 超限：否
- 边界理由：
  - 内部关系权重 0.100，跨模块关系权重 0.200，内聚度 0.500，耦合度 0.500。
  - 规模：2 个文件 / 581 行 / 约 5469 Token；上限为 6 文件 / 2200 行 / 30000 Token。
  - 主要内部关系：directory。
  - 与现有语义模块重叠最高的是 Acceptance Bootstrap（1 个文件，50%）。
- 与现有语义模块的重叠：
  - Acceptance Bootstrap（M-000009）：1 个文件，50%
- 文件：
  - `scripts/bootstrap_interest_tracker.py`（434 行）
  - `scripts/propose_modules.py`（147 行）
- 主要关系证据：
  - `scripts/bootstrap_interest_tracker.py` ↔ `scripts/propose_modules.py`：{'directory': 1}，权重 0.1

### MP-025 · scripts

- 职责：运维、引导与演示脚本
- 规模：1 个文件 / 64 行 / 约 396 Token
- 内聚度：0.0；耦合度：1.0
- 内部权重：0；外部权重：0.1
- 超限：否
- 边界理由：
  - 内部关系权重 0.000，跨模块关系权重 0.100，内聚度 0.000，耦合度 1.000。
  - 规模：1 个文件 / 64 行 / 约 396 Token；上限为 6 文件 / 2200 行 / 30000 Token。
- 文件：
  - `scripts/run_tests.py`（64 行）

## 警告

- 以下模块自身超过硬限制，需要人工继续拆分：MP-022
- 存在单文件模块；可能是合理边界，也可能是弱关系导致的碎片：MP-001、MP-007、MP-010、MP-014、MP-016、MP-017、MP-019、MP-020、MP-022、MP-023

## 如何落库

本报告不会自动写入语义层。请人工确认 `goal_id`、模块名称、职责和边界理由后，使用 WorkspaceKernel 的 `declare_modules` 命令写入。

```text
{
  "operation": "declare_modules",
  "note": "本结果是只读建议；人工确认 goal_id 与边界后，再通过 WorkspaceKernel 的 declare_modules 命令写入语义层。",
  "required_human_decision": [
    "goal_id",
    "module_name",
    "module_function",
    "boundary_rationale"
  ]
}
```

