# Workspace Kernel Phase 1 API

## 原则

```text
Agent -> Command -> Workspace
Workspace -> Validate -> Apply -> Persist -> Event
Event -> Derived State / Impact Candidate
```

Workspace 只维护工程状态、历史、约束和派生结果。
Workspace 不自行创造 Goal / Module，不裁决影响。

## 命令接口

```text
POST /api/agent/command
```

body：

```json
{
  "project_id": "P-000010",
  "actor": "Codex",
  "operation": "create_goal",
  "parameters": {
    "title": "让 Agent 通过 Workspace 读取项目上下文",
    "description": "所有 Agent 项目读取必须走受控接口。"
  },
  "reason": "需要建立工程目标"
}
```

成功：

```json
{
  "ok": true,
  "data": {
    "ok": true,
    "command_id": "CMD-...",
    "status": "accepted",
    "operation": "create_goal",
    "target": "G-000001",
    "event": {
      "event_type": "GoalCreated",
      "object_id": "G-000001"
    }
  }
}
```

失败：

```json
{
  "ok": false,
  "error": "只有当前 owner 可以修改该对象",
  "data": {
    "ok": false,
    "command_id": "CMD-...",
    "status": "rejected",
    "error": "只有当前 owner 可以修改该对象"
  }
}
```

## 支持命令

```text
create_goal
update_goal
delete_goal

create_module
update_module
delete_module

create_implementation
bind_implementation

create_relation

declare_module
declare_modules
derive_module_relations

change_ownership
transfer_project_ownership
record_file_change
record_file_changes
```

### create_module 参数

```json
{
  "name": "Context Engine",
  "function": "选择最小必要 Context",
  "goal_id": "G-000001",
  "rationale": "Agent 需要相关上下文",
  "trigger": "任务需要上下文时",
  "gap": "没有选择逻辑",
  "response": "生成 Context Package"
}
```

### bind_implementation 参数

```json
{
  "module_id": "M-000001",
  "implementation_id": "I-000001",
  "rationale": "该文件实现该模块",
  "trigger": "需要绑定语义到文件",
  "gap": "语义与文件缺少关联",
  "response": "登记 realized_by"
}
```

## 事件接口

```text
GET /api/agent/events?project_id=P-000010&limit=50
```

Event 表示已经发生的工程事实。

## Impact Candidate 接口

```text
GET /api/agent/impact?project_id=P-000010&object_type=module&object_id=M-000001
```

返回：

```json
{
  "candidates": [
    {
      "module_id": "M-000002",
      "module_name": "Recommendation Pipeline",
      "score": 1.0,
      "reason": "file_imports"
    }
  ]
}
```

Impact Candidate 是派生结果，不是工程事实。
最终是否影响由 Agent 判断。

## Ownership

- 创建者成为 Goal / Module / Implementation 的 owner。
- 跨 owner 修改会被拒绝。
- `change_ownership` 只能由当前 owner 或 Human 执行。
- 未设置 owner 的对象允许修改，但修改后会记录事件。

## 当前边界

- 不是纯 Event Sourcing。
- Current State 表是高频查询的权威来源。
- `workspace_commands` / `workspace_events` 是追加历史。
- `semantic_history` 是对象级语义历史。
- 不自动创造 Goal / Module。
- 不自动解决冲突。
- 不自动进行语义重构。


### record_file_change 参数

当 Agent 直接创建、修改或删除文件后，必须通过该命令把变化记录进 Workspace：

```json
{
  "path": "src/new_module.py"
}
```

Workspace 会：

```text
增量刷新该路径的状态（不遍历整个项目）
更新 File / Hash / FTS
重建 Python Symbol / Relation（如果是 .py，连同反向依赖它的文件）
产生 FileRecorded Event
记录 Command / Event 历史
```

注意：

```text
文件可以绕过 Workspace 创建
但文件变化必须记录进 Workspace
```

### record_file_changes 参数（推荐：批量登记）

```json
{
  "paths": ["src/a.py", "src/b.py", "tests/test_a.py"]
}
```

一次命令完成整批登记，只做**一次**增量刷新。

为什么必须批量：Agent 的每一步都要把整段历史重新发给模型，所以"多调用一次"的代价
是平方级的。按文件逐个登记会把「维护 Workspace 状态」本身变成主要成本
（实测：一次构建里 107 次逐文件登记 = 107 次全项目重扫 + 117 个额外步数）。
同一个 `FileRecorded` 事件里会用 `files[]` 列出每个路径的动作，同时保留单路径的
兼容字段 `path` / `action` / `file_id`。

### declare_module 参数（一次命令提交一个模块）

按对象逐个调用（create_module + create_implementation + bind_implementation + create_relation）
会让登记成本变成对象数 × 每次调用。复合命令把「同一个决策的产物」一次提交：

```json
{
  "name": "Interest Scoring",
  "function": "把用户行为折算成可比较的兴趣分",
  "goal_id": "G-000001",
  "rationale": "需要可解释的评分依据",
  "trigger": "需要排序推荐时",
  "gap": "分数来源不可追溯",
  "response": "集中评分逻辑并绑定实现",
  "implementations": [
    {"reference_type": "file", "reference_id": "src/interest_tracker/scoring.py",
     "observed_meaning": "评分入口"}
  ],
  "relations": [
    {"source_type": "module", "source_id": "$module",
     "relation_type": "depends_on", "target_type": "module",
     "target_id": "M-000002", "rationale": "评分结果要渲染成报告"}
  ]
}
```

说明：

- `implementations[].reference_id` 可以是 **File ID 或项目相对路径**（路径会自动解析成 active File ID），
  避免为了拿 ID 再多走一步。
- `relations[].source_id` / `target_id` 可以用字符串 `"$module"` 指代本次新建的模块，
  调用方不需要先拿到 module_id 再发第二次请求。
- 整条命令是**原子**的：任何一部分失败（非法关系形状、引用不存在的文件等）都会整体回滚，
  不会留下"模块建了但实现没绑"的半成品。
- 产生单个 `ModuleDeclared` 事件，payload 里带全部新建 ID。

语义关系形状（v0.1）在原有 4 条之外新增两条工程结构关系：

```text
(module, depends_on, module)        模块之间的真实依赖
(module, shares_data_with, module)  共享数据但没有直接业务依赖
```

加这两条的原因：没有它们，Agent 无法把「这个模块依赖谁 / 和谁共享数据」写进语义层，
而架构上下文恰恰主要靠它们回答「改这里会影响什么」——这也是 12 张实验卡里
B/C/D 三类任务的关键输入。

### declare_modules 参数（一次提交多个模块）

```json
{
  "goal_id": "G-000001",
  "modules": [
    {"name": "lib.rules", "function": "判定借还规则",
     "rationale": "…", "trigger": "…", "gap": "…", "response": "…",
     "implementations": [{"reference_type": "file", "reference_id": "app/domain/rules.py"}]},
    {"name": "lib.storage", "function": "SQLite 存取的薄封装",
     "goal_id": "G-000002",
     "rationale": "…", "trigger": "…", "gap": "…", "response": "…",
     "implementations": [{"reference_type": "file", "reference_id": "app/storage/sqlite.py"}]}
  ]
}
```

顶层的 `goal_id` 是默认目标，单个模块可以用自己的 `goal_id` 覆盖。
每个模块的语义与 `declare_module` 完全一致（含实现绑定、`$module` 关系占位符）。
产生一个 `ModulesDeclared` 事件，payload 里带全部 module_id。

**为什么必须批量**：每多一次调用就多一步，而每一步都要把整段历史重新发给模型。
按对象逐个提交会让"登记语义"本身成为维护成本的主要部分
（实测：一次维护里 41 条语义写命令，是额外步数的主要来源）。

### derive_module_relations 参数（依赖方向由代码派生，不要手写）

```json
{}
```

作用：读取代码索引里的文件级 `imports` 关系，映射到模块（依据 `realized_by` 实现绑定），
**确定性派生**模块间的 `depends_on` 边。

```text
只新增缺失的边，不删除任何东西（没有边被静默丢弃）
派生的边 provenance = "System"，created_by = "system:relation-indexer"，与人/Agent 手写的关系可区分
代码事实与已有边不一致时，差异放在事件的 stale 字段里报告，由调用方决定
```

分工原则：**Agent 写只有它才知道的语义（名称、职责、目标、理由、实现绑定）；
模块之间的依赖方向是代码事实，交给 Workspace 派生。** 这条分工把一次维护里
十几条关系手写压成一次调用。

派生边的生命周期：

```text
代码事实已经变了的**派生**边 → 自动退休（参数 retire_stale=false 可关闭）
人和 Agent 手写的边         → 只报告，绝不自动动
退休不是删除：semantic_relations 是 append-only，退休 = 追加一条
  state='deprecated' 且 supersedes_relation_id 指向旧行的替代记录，历史完整保留
```

### transfer_project_ownership 参数（一次性移交，省掉逐个过户）

```json
{"owner": "agent-on"}
```

把项目内所有语义对象（goal / module / implementation）的所有权一次性交给 `owner`
（默认是调用方自己），记录 `previous_owner`。

**为什么需要它**：模块由 A 建、B 来维护时，B 每次改都要先 `change_ownership`；
实测一次维护里这能吃掉 5 步。维护轮开始时一次性移交，把这 5 步压成 1 步。

### 同名模块默认复用

`declare_module` / `declare_modules` 在同一个项目里遇到**同名模块**时默认**复用**
（返回 `reused: true`），不会创建第二个。

原因是实测出来的：重复模块会让依赖边成对出现，并且**直接损害 impact 的召回**
（MiniTaskFlow 里 `domain.enums` 出现两次，召回从 100% 掉到 75%）。
确实需要同名模块时传 `"allow_duplicate": true`。

### record_file_changes 会回报未绑定的文件

返回值里带 `unbound_files`：本次登记过、但**没有任何模块通过 `realized_by` 绑定**的路径。

只提示、不自动归属——把文件挂到哪个模块是判断，不是机器该猜的事。
但如果不管它，`impact` 从那个文件就查不到下游（实测 `app/errors.py` 就是这种）。

## Module Boundary Proposal 接口

```text
GET /api/agent/module-proposals?project_id=P-000010&paths=CORE,DASHBOARD&max_files=6&max_lines=2000
```

该接口读取现有 File / Relation / Symbol / Semantic 事实，做受约束的确定性图划分，返回 summary、modules、warnings。结果是只读建议，不写入 Semantic Layer；采纳时仍需通过 `declare_modules` command，由人工确认 goal_id、模块职责与变更理由。

### Agent 自动落库

```text
POST /api/agent/module-proposals/apply
```

body 示例：

```json
{
  "project_id": "P-000010",
  "actor": "AutoArchitect",
  "reason": "Agent applies deterministic module boundaries",
  "goal_title": "Module boundary auto-plan",
  "paths": ["CORE", "DASHBOARD", "scripts"],
  "max_files": 6,
  "max_lines": 2000,
  "max_tokens": 30000
}
```

该接口先调用只读规划器，然后由同一个 `WorkspaceKernel`：

1. 创建 Goal（或复用请求传入的 `goal_id`）；
2. 逐模块执行 `declare_modules`，同时绑定文件实现；
3. 执行 `derive_module_relations`，从导入图派生模块间依赖；
4. 返回 goal_id、declared_count、declaration、derived_relations 与警告。

如果同名语义模块已存在，会跳过该模块，避免重复声明。

## Project UML View 接口

```text
GET /api/agent/uml?project_id=P-000010&max_nodes=18
```

返回三张只读中文 UML 视图模型：P→G→M→I 语义追溯、模块组件、文件依赖。每个节点包含 `purpose` 与 `paths`，适合前端渲染或 Agent 读图；不写入任何语义事实。

