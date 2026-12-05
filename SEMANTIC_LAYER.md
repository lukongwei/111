# Semantic Layer v0.1

本文档是 Workspace Semantic Layer 的实现约束摘要。完整形式语义以用户确认的《Semantic Layer 形式语义模型》为上位规范；实现可以改变存储和 API，但不能静默改变核心对象语义。

## 核心闭环

```text
Human -> Mathematical Problem -> Engineering Goal -> Module -> Implementation
```

实现反向保留可追溯关系：

```text
Implementation -> Module -> Goal -> Problem
```

当前对象类型：

- `problem`：Human 定义的 Mathematical Problem，ID 使用 `MP-` 前缀以区别 Project ID。
- `goal`：AI 组织的 Engineering Goal。
- `module`：实现一个或多个 Goal 的工程单元。
- `implementation`：System 观察到的文件、Symbol、运行实体或其他实现事实。

Semantic Layer 是图，不是树。Problem 与 Goal、Goal 与 Module、Module 与 Implementation 都允许多对多关系。

## 当前强制不变量

1. Problem 只能经当前受信任的管理调用创建，数据库触发器禁止直接 UPDATE/DELETE；`human="Human"` 是应用声明，不是身份认证。正式 Human 确认提案流程尚未实现，AI 修改请求会拒绝。
2. Module 必须持有有效 `primary_goal_id` 外键；创建时同时建立 `module -implements-> goal` 关系，不允许产生孤立的有效 Module。
3. 每个有效语义关系必须有非空 `rationale`，并记录 `Trigger / Gap / Response`。
4. `provenance` 必须区分 `Human`、`AI`、`System`；Implementation 的事实来源固定为 `System`。
5. Semantic history 只追加，不因修改、废弃或回滚删除旧版本。
6. 实现事实与语义判断分离；System 观察到的文件事实不能伪装成 AI 推断。
7. Drift 只生成 `review_required` 记录，不自动改写 Annotation 或 Problem。

## v0.1 已实现能力

- 对象：Problem、Goal、Module、Implementation 的创建、查询、列表与状态生命周期。
- 关系：`problem -derives-> goal`、`module -implements-> goal`、`module -realized_by-> implementation`、`goal -conflict-> goal`，均带 rationale 与 Trigger / Gap / Response。
- 标签：`add_tag` / `update_tag` / `tags_for`；更新采用「废弃旧版本 + 追加新版本」而非硬删除，并写入语义历史。
- 注释：`annotate` / `annotations_for` / `update_annotation`；支持编辑 meaning、reason 字段、provenance 与 actor，并写入历史。
- Provenance：Human、AI、System 三值区分；脚本可声明 Human provenance 与 actor。
- 组合查询：`get_module_meaning`、`get_goal_modules`、`get_problem_chain`、`get_module_problem_chain`。
- 语义搜索：对名称、描述、标签、注释和关系理由做确定性中英文匹配，返回 score / reason / snippet。
- ContextEngine 集成：`ContextEngine(gateway, semantic=...)` 会把语义命中的 Module / Goal / Problem 展开到 Implementation 文件 / Symbol，并为 `ContextItem` 附加可选 `semantic` 元数据。

## 演示数据引导

`scripts/bootstrap_interest_tracker.py` 在 `PROJECTS/interest_tracker` 上幂等写入演示语义链：

```powershell
python scripts/bootstrap_interest_tracker.py
```

```text
Problem 个性化内容推荐 (Human)
  -> Goal Calculate user interest score
     -> Module Interest Scoring
        -> Implementation src/interest_tracker/scoring.py (System)
     -> Module Recommendation Pipeline (支撑模块)
        -> Implementation src/interest_tracker/service.py, recommender.py
```

`Interest Scoring` 模块带 `核心`、`评分`、`推荐` 标签（Human / 人工）和注释 `核心业务评分逻辑`（Human）。重复运行不会重复插入对象、关系、标签或注释，也不会修改项目文件。

## 代码入口

当前全量测试：204 个用例，203 通过，1 跳过（Windows 符号链接权限限制）。

- [CORE/semantic/service.py](CORE/semantic/service.py)：Semantic Layer 持久化服务。
- [CORE/semantic/models.py](CORE/semantic/models.py)：Semantic 对象和关系模型。
- [CORE/index/database.py](CORE/index/database.py)：Semantic schema、历史和 Problem 保护。
- [CORE/context/engine.py](CORE/context/engine.py)：ContextEngine 语义扩展。
- [DASHBOARD/backend/console.py](DASHBOARD/backend/console.py)：控制台语义 API 适配。
- [DASHBOARD/backend/CONSOLE_API_CONTRACT.md](DASHBOARD/backend/CONSOLE_API_CONTRACT.md)：语义与上下文 API 契约。
- [tests/test_semantic_platform.py](tests/test_semantic_platform.py)：语义平台焦点测试。
- [tests/test_contracts.py](tests/test_contracts.py)：I1、I2、I5、I6 等契约测试。
- [tests/test_interest_tracker_acceptance.py](tests/test_interest_tracker_acceptance.py)：真实示例项目端到端验收。

## 当前明确不实现

以下内容属于 Review / Optimization 层，不是 v0.1 的自动行为：

- Module 必要性、冗余性和可替代性判断。
- Goal 最优性和自动排序。
- Goal 冲突自动消解。
- Module 自动合并或拆分。
- AI 自动修改 Mathematical Problem。
- 完整 Semantic Drift 自动判定。
- Embedding / 向量检索 / LLM 自动语义推断。

AI 可以提出建议，但这些建议必须保留来源、理由和状态，不能伪装成 Human 已确认的语义。

## 已知限制

- 语义搜索是确定性的名称 / 关键词 / 中文二元组匹配，不是语义向量理解。
- SQLite FTS5 对中文按连续 CJK 串分词，中文任务串直接 Text Search 基本不会命中；中文语义定位依赖本层的标签、注释、关系与 ContextEngine 扩展。
- 无 Human 身份认证；`Human` 与 actor `人工` 是应用声明，正式确认工作流尚未实现。
