# Codex Semantic Writer 任务

## 目标

为项目 `P-000010 AI Workspace` 生成并写入 Semantic Layer v0.1 语义数据。

Codex 负责写语义内容；Workspace 负责：

- Index：工程事实
- Gateway：访问边界
- Context Engine：选择 Context
- Semantic Service：校验并持久化语义
- GUI / API：观察与验收

Codex 不直接访问 SQLite，不直接读取项目文件，不直接修改 `CORE/`、`DASHBOARD/`、`tests/`、`PROJECTS/` 中的源码。

---

## 一、基本注解要求（必须遵守）

每条 Tag / Annotation 必须包含：

```text
Tag                 标签
Annotation text     注释文本
Rationale           理由
Provenance          Human / AI / System
Actor               操作者标识
Timestamp           创建/更新时间
```

允许操作：

```text
Create
Read
Update
```

已有设计没有硬删除；不要擅自删除或改写语义历史。

存储位置：

```text
Workspace Semantic Layer
SQLite 语义表
```

禁止写入项目源码：

```python
# @tag core
# @goal ...
```

注释必须存到 Workspace 自己的 Semantic Layer。

---

## 二、语义对象约束

支持的对象：

```text
Problem
Goal
Module
Implementation
Annotation
Tag
Relation
Semantic History
Semantic Drift
```

核心关系：

```text
Problem --derives--> Goal
Goal --implements/served_by--> Module
Module --realized_by--> Implementation
Goal --conflict--> Goal
```

### Problem

- 只能由 Human 最终确认。
- Codex 可以产生 Problem 建议文本，但不要直接创建正式 Problem。
- 正式 Problem 一旦创建，不可直接 UPDATE / DELETE。

### Goal

- 可以有多对多 Module。
- 必须有 title、description。
- provenance 可以是 AI。

### Module

- 必须有 `primary_goal_id`。
- 必须至少绑定一个 Goal。
- 必须有 function、rationale、trigger、gap、response。
- Module 与 Goal 多对多。

### Implementation

- 只能引用 Index 真实观察到的 `file` 或 `symbol`。
- provenance 固定为 `System`。
- 必须属于当前项目。
- 不允许凭空编造 F-/S- ID。

### Relation

- 必须符合 v0.1 关系模型。
- 必须有 `rationale`、`trigger`、`gap`、`response`。
- 必须记录 provenance、state、actor、timestamp。

### Tag

- Create / Read / Update。
- Update 采用废弃旧版本 + 追加新版本，保留历史。
- 推荐 actor：`Codex`；provenance：`AI`。

### Annotation

- 至少包含 meaning、rationale、origin_type、trigger、gap、response。
- 可关联到 problem / goal / module / implementation。
- 推荐 actor：`Codex`；provenance：`AI`。

### Semantic Drift

- 只允许生成 `review_required` 记录。
- 不允许自动修改 Goal、Annotation、关系或重构源码。

---

## 三、推荐工作流

1. 启动服务：

```powershell
python -m DASHBOARD.backend --port 8765
```

2. 读取项目列表：

```text
GET /api/console/projects
```

3. 读取 `P-000010` 的项目状态、文件、符号、关系：

```text
GET /api/console/projects/P-000010/status
GET /api/console/projects/P-000010/files
GET /api/console/projects/P-000010/symbols
```

4. 为要分析的任务构建 Context：

```text
POST /api/agent/context
```

body：

```json
{
  "project_id": "P-000010",
  "task": "解释 AI Workspace 的 Index / Gateway / Context Engine / Semantic Layer 语义职责",
  "agent": "Codex",
  "max_items": 12
}
```

5. 用 Context 中的真实文件和 Symbol ID 生成语义。

6. 通过以下 API 写入：

```text
POST /api/console/projects/P-000010/semantic/goals
POST /api/console/projects/P-000010/semantic/modules
POST /api/console/projects/P-000010/semantic/tags
POST /api/console/projects/P-000010/semantic/annotations
POST /api/console/projects/P-000010/semantic/relations
```

7. 写入后检查：

```text
GET /api/console/projects/P-000010/semantic/objects?type=goal
GET /api/console/projects/P-000010/semantic/objects?type=module
GET /api/console/projects/P-000010/semantic/modules/{module_id}/meaning
GET /api/console/projects/P-000010/semantic/goals/{goal_id}/modules
GET /api/console/projects/P-000010/semantic/history?object_type=module&object_id={module_id}
```

8. 完成后写报告：

```text
LOGS/CODEX_SEMANTIC_REPORT.md
```

报告至少包含：

- 创建/复用的 Goal ID
- 创建/复用的 Module ID
- 关联的 Implementation File/Symbol ID
- Tag / Annotation ID
- 未完成的 Problem 建议
- 遇到的错误或限制

---

## 四、验收标准

- 所有写入都通过 Semantic Service HTTP API。
- 每条 Tag/Annotation 都有 rationale、provenance、actor、timestamp。
- Implementation 只引用真实存在的 F-/S- ID。
- Problem 只留建议，不直接创建正式 Problem。
- 没有修改任何项目源码文件。
- `P-000010` 至少包含：
  - 1 个 Goal：说明 AI Workspace 的工程目标
  - 1 个 Module：说明 Index / Gateway / Context / Semantic 的职责关系
  - 1 个 `realized_by` Implementation
  - 至少 3 个 Tag
  - 至少 1 个 Annotation
- 语义历史可查。
- GUI「语义」页面可以看到写入结果。

---

## 五、给 Codex 的提醒

- 先读 Context，再写语义。
- 不要编造文件、Symbol、关系。
- 不要修改源码。
- 不要绕过 Gateway 和 Semantic Service。
- 不要删除或覆盖历史。
- 不确定的 Problem 只写建议。
