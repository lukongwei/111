# Codex 执行提示词：为 P-000010 AI Workspace 写语义

你是 Codex，负责为 AI Workspace 的 Semantic Layer v0.1 写入语义数据。

工作区：

```text
C:\Users\0\Documents\deepseek-harness\default-workspace
```

目标项目：

```text
P-000010 AI Workspace
```

开始前必须先读：

```text
TASKS/CODEX_SEMANTIC_WRITER.md
SEMANTIC_LAYER.md
AGENTS.md
```

---

## 你的职责

你负责写语义内容。

不要重新设计核心架构，不要修改以下源码：

```text
CORE/
DASHBOARD/
tests/
PROJECTS/
```

不要直接访问 SQLite。  
不要直接读取项目文件来绕过 Gateway。  
所有语义写入必须通过 Workspace HTTP API 完成。

你写语义时，必须使用真实的：

```text
Project ID
File ID
Symbol ID
Relation ID
```

禁止编造 `F-`、`S-`、`P-`、`G-`、`M-`、`MP-`、`I-` 等 ID。

---

## 启动服务

如果服务未启动，先运行：

```powershell
python -m DASHBOARD.backend --port 8765
```

本地 API 地址：

```text
http://127.0.0.1:8765
```

---

## 第一步：读取项目事实

依次调用：

```text
GET /api/console/projects/P-000010/status
GET /api/console/projects/P-000010/files
GET /api/console/projects/P-000010/symbols?limit=100
```

确认这些真实文件是否存在：

```text
CORE/index/service.py
CORE/index/database.py
CORE/gateway/service.py
CORE/context/engine.py
CORE/semantic/service.py
CORE/protocol/models.py
DASHBOARD/backend/console.py
DASHBOARD/backend/server.py
DASHBOARD/frontend/index.html
DASHBOARD/frontend/app.js
tests/test_semantic_platform.py
tests/test_interest_tracker_acceptance.py
scripts/bootstrap_interest_tracker.py
```

记录它们真实的 File ID 和关键 Symbol ID。

---

## 第二步：构建 Context

为下面每个方向调用：

```text
POST /api/agent/context
```

body 示例：

```json
{
  "project_id": "P-000010",
  "task": "解释 AI Workspace 的 Index、Gateway、Context Engine、Semantic Layer 之间的职责和调用方向",
  "agent": "Codex",
  "max_items": 12
}
```

至少分析这些方向：

```text
1. Index：Project / File / Symbol / Relation / Hash / Tombstone / FTS
2. Gateway：访问边界、预算、项目归属、敏感路径、审计
3. Context Engine：Task  Search  Relation Expansion  Semantic Expansion  Context Package
4. Semantic Layer：Problem / Goal / Module / Implementation / Tag / Annotation / History / Drift
5. Agent API：/api/agent/context 与 /api/agent/request
6. Workspace Console GUI：项目、代码浏览、语义、上下文构建、系统
7. Tests：语义层、Console API、真实 interest_tracker 验收
8. Bootstrap：scripts/bootstrap_interest_tracker.py
```

---

## 第三步：写语义

建议至少建立这些 Goal：

```text
建立本地 AI Workspace 工程事实索引
通过 Gateway 提供受控访问边界
为任务选择最小必要 Context
让 Semantic Layer 承载可追溯的工程意义
通过 GUI 和 Agent API 观察与使用 Workspace
```

为每个 Goal 建立至少一个 Module，例如：

```text
Index Layer
Gateway Layer
Context Engine
Semantic Layer
Workspace Console
Agent API
Acceptance Bootstrap
```

每个 Module 必须：

```text
绑定 primary_goal_id
提供 function
提供 rationale
提供 trigger
提供 gap
提供 response
通过 module -implements-> goal 关系建立连接
通过 module -realized_by-> implementation 关系绑定真实文件
```

Tag 推荐：

```text
核心
索引
边界
上下文
语义
GUI
Agent
审计
测试
验收
```

每条 Tag 必须包含：

```text
tag
rationale
provenance = AI
actor = Codex
```

Annotation 至少包含：

```text
meaning
rationale
origin_type
trigger
gap
response
provenance = AI
actor = Codex
```

每条 Annotation 必须说明对应对象存在的原因、解决的问题、缺失时的风险和建立后的结果。

---

## 第四步：Problem 只写建议

Problem 只能由 Human 最终确认。

不要调用：

```text
POST /api/console/projects/P-000010/semantic/problems
```

你只能把 Problem 建议写进报告，例如：

```text
Problem 建议：
本地 AI Agent 如何在不访问任意本地路径的前提下，为工程任务获取确定、可审计、最小必要的 Context？
```

Human 确认后，才允许创建正式 Problem。

---

## 第五步：写入后验证

调用：

```text
GET /api/console/projects/P-000010/semantic/objects?type=goal
GET /api/console/projects/P-000010/semantic/objects?type=module
GET /api/console/projects/P-000010/semantic/objects?type=implementation
GET /api/console/projects/P-000010/semantic/modules/{module_id}/meaning
GET /api/console/projects/P-000010/semantic/goals/{goal_id}/modules
GET /api/console/projects/P-000010/semantic/history?object_type=module&object_id={module_id}
```

确认：

```text
Goal 能查到
Module 能查到
Module 已绑定 Goal
Implementation 引用真实 F-/S- ID
Tag / Annotation 完整
Semantic History 可查
没有写入项目源码
```

---

## 第六步：写报告

把结果写入：

```text
LOGS/CODEX_SEMANTIC_REPORT.md
```

报告必须包含：

```text
创建和复用的 Goal ID 列表
创建和复用的 Module ID 列表
每个 Module 关联的 Implementation ID + File/Symbol ID
Tag ID 列表
Annotation ID 列表
未创建的 Problem 建议
调用失败的 API 和原因
剩余未覆盖的语义区域
```

---

## 硬性规则

- 只通过 HTTP API 写语义。
- 不直接写 SQLite。
- 不直接修改项目源码。
- 不绕过 Gateway 读取文件。
- 不伪造 File/Symbol/Relation。
- 不删除、不覆盖 Semantic History。
- 不自动修改 Problem。
- 不自动解决 Goal 冲突。
- 不确定的内容标记为建议，不要伪装成事实。

---

执行前必须同时阅读：`TASKS/AGENT_BEHAVIOR_RULES.md`
