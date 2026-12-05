# AI Workspace 项目复查包

> 用途：这份文档用于人工复查，也可以整体复制给其他 GPT 做架构、代码和安全审查。
>
> 代码基线：`faf859e fix: harden gateway and audit security boundaries`（基础 MVP 提交为 `1225cc1`）
>
> 当前工作区增量：Semantic Layer v0.1、`DASHBOARD/backend/console.py` 控制台 API、简体中文原生前端、`scripts/bootstrap_interest_tracker.py` 与 `tests/test_interest_tracker_acceptance.py`（尚未提交）
>
> 当前全量测试：204 个用例，203 通过，1 跳过（Windows 符号链接权限限制）
>
> 复查日期：2026-10-03（Asia/Tokyo）

## 0. 先看结论

这是一个本地 AI Workspace 的全链路 MVP，不是生产级完成品。

在 Workspace 之外，本仓库还实现了 Agent 实验基础设施，用来回答：

```text
在控制其他变量不变的情况下，Workspace 是否降低 Agent 完成软件工程任务的成本？
如果降低，是通过什么 Workspace 机制改变了 Agent 的工程行为？
```

它由 `CORE/experiments/`、`/api/console/experiments/*` 与 GUI 的 `#/experiments` 组成；
内置 Agent 是确定性参考夹具（本仓库没有 LLM Provider），不能作为真实 LLM 结论。

核心目标：

```text
让计算机负责定位，让 LLM 负责认知。
```

核心访问边界：

```text
Agent / LLM
    |
    v
Context Gateway
    |
    v
Context Engine
    |
    v
Index Service
    |
    v
SQLite + Project Filesystem
```

设计要求是：Agent 不得直接遍历文件系统、读取任意绝对路径或直接访问 SQLite。

当前已经实现：

- Filesystem Index
- SQLite 持久化
- 稳定 Project ID / File ID
- 增量扫描、Hash、删除历史、移动识别
- Name / Path / Text / Metadata Search
- Python AST Symbol Index
- 基础 `imports` / `calls` / `tests` / `contains` Relation
- Context Gateway
- 项目隔离、敏感路径保护、读取粒度、Context Budget
- Context Engine（关系扩展 + 可选语义扩展）
- 模型无关 Agent Adapter
- Dashboard JSON HTTP API、`/api/console/*` 控制台 API 与 `/api/system/*` 系统 API
- 简体中文原生工作区控制台（项目 / 代码浏览 / 语义 / 上下文构建 / 系统）
- Operation / Decision / Change / Token Audit
- Maintenance 健康检查
- Semantic Layer v0.1：Problem、Goal、Module、Implementation、可追溯关系、Provenance、标签、注释、History、组合查询和 Drift Review 记录
- `scripts/bootstrap_interest_tracker.py` 幂等演示引导与真实项目验收测试

本轮安全修复后的结论：

- 下文“协议遵守路径”上的跨项目对象校验、敏感路径拒绝、删除状态检查、读取时物理文件校验、持久预算和审计 UPDATE/DELETE 防护已补强并加入回归测试。
- Dashboard 现在拒绝非回环绑定，项目 API 不返回绝对 `root_path`；它仍无认证，且同机本地其他进程仍可能调用。
- 同进程、同 OS 用户运行的不可信 Agent 仍能绕过 Python Gateway 直接尝试读文件或 SQLite。此项不能靠应用代码封装解决，必须部署 OS/进程沙箱。

当前不能宣称为生产级的部分：

- 只对 Python 做 AST Symbol / Relation。
- Relation 是基础确定性分析，不是完整静态类型分析。
- Dashboard 现在是标准库 JSON HTTP API 加简体中文原生前端；无框架、无构建步骤、无外部 CDN，仅允许回环地址且无认证。
- SQLite FTS5 对中文按连续 CJK 串分词，中文任务串直接 Text Search 基本不会命中；中文语义定位依赖 Semantic Layer 与 ContextEngine 语义扩展。
- Git History、复杂 Git rename、文档冲突检查、Token 异常检测和多进程并发写入仍未完成。
- Semantic Layer 的自动 Review、Goal 冲突消解、必要性/最优性判断、Human 身份认证与 Problem 修改确认工作流、完整 Drift 检测仍未完成。

## 1. 当前治理状态

根目录 [`AGENTS.md`](AGENTS.md)、[`PROJECT.md`](PROJECT.md) 与 `_SYSTEM/` 规范已同步到 Phase 0 到 Phase 10 的核心 MVP 基线。本轮安全修复已包含在复查基线提交 `aead420` 中；基础提交 `1225cc1` 不包含这些修复。

治理规则要求后续修改先阅读项目文档、更新实现与文档、运行全量测试，并明确区分 Gateway 应用层控制与 OS/进程隔离。详见 [`SECURITY_BOUNDARY.md`](SECURITY_BOUNDARY.md)。

## 2. 项目目录

```text
AI_WORKSPACE/
├── _SYSTEM/
│   ├── CONSTITUTION.md       系统不可违反的边界
│   ├── AGENT_PROTOCOL.md     Agent / Gateway 协议说明
│   ├── FILE_RULES.md         文件访问、身份和日志规则
│   └── DOCUMENTATION_RULES.md 文档维护规则
├── CORE/
│   ├── index/                文件事实层、搜索、Symbol、Relation
│   ├── gateway/              Agent 唯一访问入口
│   ├── context/              Context 组装
│   ├── protocol/             结构化 Request / Response 模型
│   ├── adapter/              模型无关 Agent Adapter
│   ├── experiments/          A/B 实验运行器、Debugger、Debug Cache、Analyzer
│   ├── audit/                Append-only 审计写入器
│   ├── maintenance/          确定性健康检查
│   └── common/               配置和启动入口
├── PROJECTS/                 项目目录、项目模板与实验夹具项目（experiment_target）
├── DASHBOARD/
│   ├── backend/              Dashboard JSON HTTP API、Console API、System API、Experiments API
│   ├── frontend/             简体中文原生前端（HTML / CSS / JS）
│   └── data/                 中央 SQLite 数据库与独立 Debug Cache（experiments.sqlite3）
├── scripts/                  引导与运维脚本（含 run_tests.py、bootstrap_experiment_demo.py）
├── LOGS/                     决策和日志说明
├── TASKS/                    Task 记录
├── tests/                    自动化测试
├── config/system.toml        系统配置
├── PROJECT.md                当前项目状态
└── REVIEW_PACKAGE.md         本复查包
```

## 3. 架构图

### 3.1 运行时架构

```text
                         用户任务
                            |
                            v
                    Agent / LLM Adapter
                            |
                            | Structured Request
                            v
                  +-----------------------+
                  |   Context Gateway    |
                  |-----------------------|
                  | Request Validation    |
                  | Project Isolation     |
                  | Sensitive Protection |
                  | Context Budget        |
                  | Operation Audit       |
                  +-----------+-----------+
                              |
                              v
                  +-----------------------+
                  |    Context Engine    |
                  |-----------------------|
                  | Candidate Search      |
                  | Deterministic Ranking |
                  | Relation Expansion    |
                  | Progressive Read      |
                  | Context Assembly      |
                  +-----------+-----------+
                              |
                              v
                  +-----------------------+
                  |     Index Service     |
                  |-----------------------|
                  | Filesystem Scanner    |
                  | SQLite                 |
                  | FTS5 Search            |
                  | Python AST            |
                  | Symbol / Relation     |
                  | Metadata / Hash       |
                  +-----------+-----------+
                              |
             +----------------+----------------+
             |                                 |
             v                                 v
        SQLite Index                    Registered Projects
```

### 3.2 信息获取流程

```text
用户：修改兴趣评分算法
        |
        v
Agent Adapter
        |
        v
Gateway SEARCH
        |
        v
Index: FTS5 找候选文件
        |
        v
Context Engine: 排序 + 关系扩展
        |
        v
Gateway READ Symbol / File
        |
        v
预算过滤后的 Context Package
        |
        v
LLM 生成修改建议或代码变更
```

中文任务在 FTS5 无法命中时，ContextEngine 会补充 SemanticService 语义候选，并把 Module / Goal / Problem 展开到 Implementation 文件 / Symbol；每个 ContextItem 可携带可选 `semantic` 元数据。

### 3.3 代码依赖方向

```text
protocol  -> 定义结构化数据
index     -> 只负责事实定位和确定性索引
gateway   -> 控制外部访问，不让 Agent 直接碰 Index
context   -> 通过 Gateway 组装 Context
adapter   -> 将 Context Package 交给任意模型回调
dashboard -> 只读共享数据库聚合视图
audit     -> 追加审计事实
maintenance -> 读取系统事实做健康检查
```

复查重点：`context` 不应该绕过 `gateway` 直接读取文件；`adapter` 不应该绕过 `gateway` 直接访问 Index；Dashboard 不应该建立项目自己的第二套数据存储。

## 4. 模块职责与主要文件

### Index

主要文件：

- [`CORE/index/database.py`](CORE/index/database.py)：SQLite schema、schema version、事务。
- [`CORE/index/service.py`](CORE/index/service.py)：项目注册、扫描、文件查询、Search/Code 查询入口。
- [`CORE/index/search.py`](CORE/index/search.py)：Name、Path、Text、Metadata Search。
- [`CORE/index/symbols.py`](CORE/index/symbols.py)：Python AST Symbol。
- [`CORE/index/relations.py`](CORE/index/relations.py)：基础关系。
- [`CORE/index/metadata.py`](CORE/index/metadata.py)：Hash、大小、时间和语言识别。
- [`CORE/index/exclusions.py`](CORE/index/exclusions.py)：默认排除规则。

核心持久化表：

```text
projects
files
file_paths
directories
index_runs
scan_warnings
file_text_fts
symbols
relations
```

文件身份规则：

```text
路径变化 != 文件身份变化
```

`File ID` 使用 SQLite 单调计数器分配。内容 Hash 唯一匹配时可识别移动；无法证明的移动按删除 + 新增处理，并记录 warning。

### Gateway

主要文件：

- [`CORE/gateway/service.py`](CORE/gateway/service.py)
- [`CORE/protocol/models.py`](CORE/protocol/models.py)

支持操作：

```text
search
describe
read
relate
history
status
```

预算字段：

```text
max_total_tokens
max_files
max_read_operations
max_single_file_tokens
max_request_count
```

### Context Engine

主要文件：

- [`CORE/context/engine.py`](CORE/context/engine.py)

流程：

```text
Task
  -> SEARCH
  -> 确定性排序
  -> RELATE 扩展
  -> READ
  -> ContextPackage
```

Context Engine 不应该直接调用 `open()`、`os.walk()` 或 `Path.read_text()` 读取项目文件。

### Adapter

主要文件：

- [`CORE/adapter/service.py`](CORE/adapter/service.py)

当前 Adapter 接收一个模型回调：

```python
AgentAdapter.run(request, model_callback)
```

核心系统不绑定 GPT、Claude、Qwen、DeepSeek 等具体模型。

### Dashboard

主要文件：

- [`DASHBOARD/backend/server.py`](DASHBOARD/backend/server.py)
- [`DASHBOARD/backend/service.py`](DASHBOARD/backend/service.py)

当前 API：

```text
GET  /api/console/projects
POST /api/console/projects
POST /api/console/projects/{pid}/scan
POST /api/console/projects/{pid}/code
GET  /api/console/projects/{pid}/search
GET  /api/console/projects/{pid}/semantic/modules/{mid}/meaning
GET  /api/console/projects/{pid}/semantic/goals/{gid}/modules
POST /api/console/projects/{pid}/context
GET  /api/system/overview
GET  /api/system/health
GET  /api/system/audit
GET  /api/system/status
GET  /api/overview
GET  /api/projects
GET  /api/alerts
```

Dashboard 只读共享 SQLite 聚合结果，不是另一个项目数据库。

### Console / 前端

主要文件：

- [`DASHBOARD/backend/console.py`](DASHBOARD/backend/console.py)：ConsoleService 与 ConsoleGateway，桥接 Index、Semantic 和 Context。
- [`DASHBOARD/backend/server.py`](DASHBOARD/backend/server.py)：`/api/console/*` 与 `/api/system/*` 路由、UTF-8 JSON、静态资源。
- [`DASHBOARD/backend/CONSOLE_API_CONTRACT.md`](DASHBOARD/backend/CONSOLE_API_CONTRACT.md)：冻结的 API 契约。
- [`DASHBOARD/frontend/index.html`](DASHBOARD/frontend/index.html)、`styles.css`、`app.js`：简体中文原生前端。

前端只调用 JSON API，不直接读 SQLite 或项目文件。启动方式：

```powershell
python -m DASHBOARD.backend --port 8765
```

浏览器访问 <http://127.0.0.1:8765/>，页面包括项目、代码浏览、语义、上下文构建和系统。

### Semantic Layer

主要文件：

- [`CORE/semantic/service.py`](CORE/semantic/service.py)：Problem、Goal、Module、Implementation、关系、标签、注释、组合查询。
- [`CORE/index/database.py`](CORE/index/database.py)：Semantic schema（版本 6）、历史与 Problem 保护。
- [`CORE/context/engine.py`](CORE/context/engine.py)：可选 SemanticService 集成，ContextItem 携带 `semantic`。

演示引导：

```powershell
python scripts/bootstrap_interest_tracker.py
```

该命令幂等注册、扫描并索引 `PROJECTS/interest_tracker`，写入 Problem `个性化内容推荐` -> Goal `Calculate user interest score` -> Module `Interest Scoring` -> Implementation `scoring.py`，并附加标签、注释和支撑推荐流程的模块；重复运行不会重复插入。

### Audit

主要文件：

- [`CORE/audit/service.py`](CORE/audit/service.py)

写入类型：

```text
operation_log
decision_log
change_log
token_audit
```

当前 API 只提供追加写入，不提供静默修改历史的接口。

### Experiments（A/B 实验、Debugger、Analyzer）

主要文件：

- [`CORE/experiments/models.py`](CORE/experiments/models.py)：Experiment / TaskCard / AgentRun / TraceEvent / Metric / AnalysisResult 与结构化枚举。
- [`CORE/experiments/cache.py`](CORE/experiments/cache.py)：独立 Debug Cache（`DASHBOARD/data/experiments.sqlite3`）与只读 `TraceReader`。
- [`CORE/experiments/debugger.py`](CORE/experiments/debugger.py)：只记录事实的 Trace 写入器与 Debug 开关。
- [`CORE/experiments/tools.py`](CORE/experiments/tools.py)：实验条件权限层（Workspace ON / OFF 在这里生效）。
- [`CORE/experiments/agents.py`](CORE/experiments/agents.py)：`AgentExecutor` 边界、确定性参考 Agent、子进程 Agent。
- [`CORE/experiments/runner.py`](CORE/experiments/runner.py)：受控变量、沙箱快照、Run 记录与复现信息。
- [`CORE/experiments/analyzer.py`](CORE/experiments/analyzer.py)：第一层配对盲测 + Bootstrap 95% CI；第二层机制分析。
- [`DASHBOARD/backend/experiments.py`](DASHBOARD/backend/experiments.py) 与 [`DASHBOARD/backend/EXPERIMENTS_API.md`](DASHBOARD/backend/EXPERIMENTS_API.md)：HTTP 契约。

需要复查的边界：

1. Task Prompt 是否在两个条件间逐字节相同（`prompt_hash` 校验）？
2. Workspace ON / OFF 是否由工具权限控制，而不是靠修改 Prompt？
3. Debug Cache 是否与正式 Index 物理分离？Analyzer 是否真的无法写入原始 Trace？
4. Debug OFF 时 Run 是否仍然完整记录，且 Workspace 功能不受影响？
5. 实验是否修改了源仓库？（Runner 只在 `PROJECTS/_experiment_sandbox/.../work` 副本上运行）
6. 内置 `reference-replay-agent` 是否被明确标注为夹具，而不是被当成真实 LLM 结论？

设计与 TODO 见 [`EXPERIMENTS.md`](EXPERIMENTS.md)。

## 5. 主要 API 示例

### 注册和扫描

```powershell
python -m CORE.index.commands register demo C:\path\to\demo
python -m CORE.index.commands scan P-000001
python -m CORE.index.commands code P-000001
```

### 搜索

```powershell
python -m CORE.index.commands search P-000001 "interest score" --mode text
python -m CORE.index.commands search P-000001 "scorer" --mode name
python -m CORE.index.commands search P-000001 "src/" --mode path
python -m CORE.index.commands search P-000001 "python" --mode metadata
```

### Gateway Request

```json
{
  "op": "search",
  "project_id": "P-000001",
  "agent": "review-agent",
  "task": "修改兴趣评分算法",
  "query": "interest score",
  "mode": "text",
  "limit": 10
}
```

细粒度读取：

```json
{
  "op": "read",
  "project_id": "P-000001",
  "agent": "review-agent",
  "id": "S-xxxxxxxxxxxx"
}
```

### Context

```powershell
python -m CORE.index.commands context P-000001 "修改兴趣评分算法"
```

### Dashboard

```powershell
python -m DASHBOARD.backend --port 8765
```

## 6. 测试与验收

执行：

```powershell
python scripts/run_tests.py          # 受限 Windows 沙箱下的完整入口（含临时目录兼容层）
python -m unittest discover -s tests -v
python -m compileall -q CORE DASHBOARD tests
git diff --check
```

当前全量验证结果：

```text
204 tests run, 203 passed, 1 skipped (Windows 符号链接权限限制)
```

测试文件：

- [`tests/test_index.py`](tests/test_index.py)：文件发现、ID、增量、删除、移动、Hash、事务回滚。
- [`tests/test_platform.py`](tests/test_platform.py)：Search、Symbol、Relation、Gateway、Context、Adapter、Dashboard、Audit、Maintenance。
- [`tests/test_contracts.py`](tests/test_contracts.py)：协议校验、schema version。
- [`tests/test_semantic_platform.py`](tests/test_semantic_platform.py)：标签、注释、组合查询与 ContextEngine 语义扩展。
- [`tests/test_console_api.py`](tests/test_console_api.py)：控制台 HTTP API 契约、错误路径与静态资源。
- [`tests/test_interest_tracker_acceptance.py`](tests/test_interest_tracker_acceptance.py)：真实示例项目语义链、幂等引导与七个中文任务验收。
- [`tests/test_experiments.py`](tests/test_experiments.py)：实验对象、Debug Cache、append-only 触发器、只读 TraceReader、Debugger 开关、工具权限与 Trace 事实。
- [`tests/test_experiment_runner.py`](tests/test_experiment_runner.py)：A/B 端到端、沙箱隔离、Debug OFF、复现校验、commit 钉住、子进程 Agent。
- [`tests/test_experiment_analyzer.py`](tests/test_experiment_analyzer.py)：配对 Bootstrap、结论判定、派生指标、机制指标、Trace 不可变。
- [`tests/test_experiment_api.py`](tests/test_experiment_api.py)：Experiments HTTP 契约、错误码、Debug Cache 与 Index 分离、实验页面静态资源。
- [`tests/test_workspace.py`](tests/test_workspace.py)：配置和目录边界。

注意：符号链接测试在当前 Windows 环境因权限限制跳过，不代表符号链接行为被完整验证。
受限 Windows 沙箱下 `tempfile.mkdtemp()` 的 0o700 DACL 会导致 `python -m unittest discover -s tests`
在 setUp 阶段失败（与项目代码无关）；`scripts/run_tests.py` 安装 `tests/__init__.py` 中的兼容层后运行同一套测试。

## 7. 复查重点

### P0：必须确认的架构边界

1. LLM / Agent 是否存在绕过 Gateway 的本地文件读取路径？
2. `ContextEngine` 是否只通过 Gateway 获取内容？
3. 是否存在任意绝对路径可以从 Request 进入文件读取？
4. `project_id` 是否在每一个对象读取和关系查询中被验证？
5. Budget 是否由程序强制执行，而不是只在 Prompt 中描述？
6. 敏感文件规则是否覆盖 `.env`、credentials、password、token、API key、private key 等变体？
7. 失败扫描是否会留下半成品 Index？
8. Audit 是否真的 append-only？当前数据库触发器与连接 authorizer 能阻止正常连接的 UPDATE/DELETE，但不构成对拥有数据库文件权限的恶意进程的防篡改保证。

### 本轮外部审查问题与修复状态

| 审查问题 | 当前状态 | 证据 / 剩余边界 |
|---|---|---|
| 跨项目 `history` | 已修复 | Index 与 Gateway 对象归属校验；回归测试覆盖跨项目访问。 |
| 敏感文件名变体 | 已加固 | 搜索、描述、读取、历史和关系入口过滤敏感路径；覆盖 credentials、API key、private key、password、secret、token 等测试。规则仍需后续模糊测试。 |
| 删除 Tombstone 仍可读 | 已修复 | 非 active 文件及其 Symbol 拒绝读取。 |
| 索引后物理文件被替换 | 已加固 | 读取时校验项目、相对路径、状态、符号链接组件、文件存在性、大小和 SHA-256；变化后要求重新索引。 |
| 新 Gateway / 更换 agent 名称重置预算 | 已修复（单受控进程会话） | SQLite 持久化，忽略调用方 `agent` 作为安全身份，不接受调用方 session ID；多租户身份仍需可信服务端会话管理。 |
| Audit 可直接 UPDATE/DELETE | 已加固（应用连接边界） | SQLite triggers 加 connection authorizer；不能防止可写数据库文件的高权限进程删触发器或替换数据库。 |
| Dashboard 泄露绝对项目路径 | 已修复 | `/api/projects` 不返回 `root_path`。 |
| Dashboard 允许非回环监听 | 已修复 | 仅接受 `127.0.0.1`、`localhost`、`::1`；API 仍无认证，不应视为同机进程间授权边界。 |
| 同进程恶意 Agent 直接访问文件 / SQLite | 未解决，部署阻断项 | Python 模块封装无法限制同进程、同 OS 用户的代码能力；需独立进程、OS 身份/ACL 或沙箱，并让 Agent 仅持有 Gateway 凭据。 |
| 崩溃恢复、WAL 与并发扫描 | 未充分验证 | 当前故障注入覆盖事务回滚，但未覆盖硬中断恢复、并发扫描和 WAL 恢复。 |

### P1：当前实现中建议重点审查的风险

1. 不可信 Agent 如果与 Gateway/Index 同进程运行，仍可通过 Python 能力直接访问文件或 SQLite；这是当前最高优先级的未解决风险，需要 OS/进程沙箱。
2. 敏感路径判断是保守规则集合匹配；现有测试覆盖若干常见变体，仍应做系统化 fuzzing，并关注平台路径语义和新凭据命名。
3. SQLite schema 当前为版本 6；版本 2/3/4 只做结构补齐和版本提升，尚无通用 migration 工具。
4. FTS5 依赖当前 Python SQLite 编译选项，跨环境部署需要检查 FTS5 可用性。
5. Relation 的 `calls` 是基础启发式分析，不能当作完整调用图。
6. `called_by` / `tested_by` 等反向关系需要确认是查询时反向推导，还是数据库中显式维护。
7. Context Engine 的关系扩展、读取次数和 `max_files` 计数需要检查是否符合预算语义。
8. 单 SQLite 文件、多线程 Dashboard 和并发扫描的写入策略需要压测。
9. Dashboard 已拒绝非回环绑定且不再返回绝对项目路径，但没有认证；同机进程可访问 API，不能依赖它形成安全身份边界。
10. Index 读取原始文件使用 UTF-8 replacement，二进制和超大文件策略需要明确。
11. 应用层 Gateway 修复不能替代不可信 Agent 的 OS 级隔离；需要独立进程、独立 OS 用户或沙箱才能形成真正能力边界。
12. SQLite 审计表触发器与连接 authorizer 主要防止应用内误操作/常规 SQL 修改，不是对数据库文件所有者的密码学防篡改日志。
13. Semantic Layer 当前是可追溯语义事实层，不是自动 Review 引擎；需审查 I1-I7 是否由数据库约束和契约测试真正覆盖。

### P2：后续质量提升

1. 增加多语言 AST 插件接口。
2. 增加 Git History、rename 和 changed-by 查询。
3. 增加真正的 Token 计数器，而不是字符估算。
4. 增加数据库迁移框架。
5. 增加 Dashboard 前端和可视化关系图。
6. 增加并发扫描、锁、崩溃恢复和长期运行测试。
7. 接入真实 Agent Provider 时，确保 Provider 只收到 Context Package，不收到项目根路径或 SQLite 路径。
8. 增加 Semantic Layer 的跨项目图查询、Human 确认提案流、语义关系签名和更强的 Drift 检测。

## 8. 复查输出格式

请审查者按以下顺序输出：

```text
1. Findings：按 P0 / P1 / P2 排序，必须给出文件和行号。
2. Security：是否存在绕过 Gateway、路径穿越、跨项目读取、敏感信息泄露。
3. Correctness：Index、Search、Symbol、Relation、Context 的逻辑错误。
4. Data integrity：事务、稳定 ID、删除/移动、schema migration。
5. Tests：缺失的测试和当前测试的误报风险。
6. Architecture：是否符合 Index / Gateway / Context / Adapter 分层。
7. Recommended next steps：只列最重要的 3 到 8 项。
8. Final verdict：Approved / Approved with conditions / Needs changes。
```

不要只总结功能；优先寻找会导致错误读取、越权读取、数据损坏或 Context 失控的问题。

## 9. 可直接粘给 GPT 的复查提示词

```text
你现在是一个严格的资深架构、安全和代码审查员。

请审查我提供的 AI Workspace 项目。项目目标是：让计算机负责定位，让 LLM 负责认知；LLM / Agent 不得直接读取本地文件系统或 SQLite，所有信息必须经过 Context Gateway、Index 和 Context Engine。

请重点审查：

1. Agent / LLM 是否可能绕过 Gateway 直接读文件、遍历目录或访问 SQLite。
2. Gateway 是否正确执行项目隔离、敏感路径保护、READ 粒度和 Context Budget。
3. 是否存在路径穿越、绝对路径注入、符号链接绕过、大小写绕过或敏感文件名变体绕过。
4. Index 的稳定 File ID、移动识别、删除 tombstone、重复 Hash、增量更新和 SQLite 事务是否正确。
5. schema version 是否可升级，旧数据库是否会被破坏或静默误用。
6. FTS5 Search、Python AST Symbol、Relation 和 Context Engine 是否有逻辑错误。
7. Context Engine 是否真的只通过 Gateway 获取内容，是否可能超出预算或读取无关文件。
8. Dashboard、Audit、Maintenance 是否违反职责分离，是否有日志篡改或敏感数据泄漏问题。
9. 测试是否覆盖真正的失败路径，是否存在只测 happy path 的假安全感。
10. 当前文档、AGENTS 规则和代码状态是否一致。

审查时请遵守：

- Findings 优先于总结。
- 按严重性排序：P0、P1、P2、P3。
- 每个 Finding 必须包含：严重性、文件、行号、问题、影响、修复建议。
- 没有问题时也要说明剩余测试缺口和残余风险。
- 不要因为测试通过就默认架构正确。
- 不要提出与当前目标无关的大规模重构。

项目复查基线：
- 基础 Git commit: 1225cc1
- 本次被审查对象: commit faf859e 之后的 Semantic Layer v0.1、控制台 API、简体中文前端、演示引导与验收测试（工作区未提交变更）
- Python: 3.11+
- Runtime dependencies: Python standard library
- Test command: python -m unittest discover -s tests -v
- Expected after this change set: 166 tests run, 56 passed, 1 symbolic-link test skipped on restricted Windows environments

请把以上修复状态视为待独立验证的实现主张，不要仅凭本说明或测试通过认定安全。尤其要判断审计保护是否被夸大，以及预算 session 和同进程威胁模型是否满足部署目标。

请最后给出：
1. Findings
2. Security verdict
3. Architecture verdict
4. Test gap list
5. Top 5 recommended fixes
6. Final verdict: Approved / Approved with conditions / Needs changes
```

