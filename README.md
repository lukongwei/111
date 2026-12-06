# AI Workspace

AI Workspace 是本地 AI 信息基础设施：计算机负责定位，LLM 负责认知；Agent 只能通过 Context Gateway 获取受控 Context。

当前仓库已具备可运行的全链路 MVP 基线：Filesystem Index、确定性 Search、Python Symbol/Relation、Gateway、Context Engine、Agent Adapter、Semantic Layer v0.1、中央 Dashboard JSON API + 简体中文工作区控制台、Audit、Maintenance，以及 Agent 实验/调试/分析系统。

## 快速验证

要求 Python 3.11+，无第三方运行时依赖。

```powershell
python -m unittest discover -s tests -p "test_*.py" -v   # 常规环境
python scripts/run_tests.py                              # 受限 Windows 沙箱环境（见下）
python -m CORE.common.app
python -m CORE.index.commands --help
python -m DASHBOARD.backend --help
```

当前全量测试：301 个用例，300 通过，1 跳过（Windows 符号链接权限限制）。

> 受限 Windows 沙箱下的临时目录问题：CPython 3.13 让 `tempfile.mkdtemp()` 写入「仅所有者」
> DACL，沙箱进程以受限令牌运行时会连子目录都无法创建，与项目代码无关。
> `scripts/run_tests.py` 会先安装 `tests/__init__.py` 中的兼容层再运行同一套测试。

验收入口：`tests/test_interest_tracker_acceptance.py` 使用临时数据库对真实 `PROJECTS/interest_tracker` 做语义链、幂等引导和七个中文任务的 ContextEngine 验收，不会污染 `DASHBOARD/data/index.sqlite3`。

## 演示数据引导

仓库内置真实示例项目 `PROJECTS/interest_tracker`（38 个文件）。下面的命令会注册、扫描、建立 Python 代码索引，并幂等写入演示语义链；重复运行不会重复插入语义对象。

```powershell
python scripts/bootstrap_interest_tracker.py
# 需要干净重建演示数据库时（会删除现有 SQLite）
python scripts/bootstrap_interest_tracker.py --reset
```

引导内容：Problem `个性化内容推荐`（Human）-> Goal `Calculate user interest score` -> Module `Interest Scoring` -> Implementation `src/interest_tracker/scoring.py`（System），以及支撑推荐流程的 `Recommendation Pipeline` 模块；Module 上带 `核心`、`评分`、`推荐` 标签（Human / 人工）和注释 `核心业务评分逻辑`（Human）。脚本不会修改 `PROJECTS/interest_tracker` 内的文件。

### 注册本机常用项目

已提供一个可重复运行的脚本，将本机几个常用代码项目注册、扫描并建立 Python 代码索引：

```powershell
python scripts/register_local_projects.py
```

当前已注册的项目包括：

```text
P-000001 interest_tracker
P-000002 输入法优化 (Documents)
P-000003 整理电脑
P-000004 B站项目整理
P-000005 Study-Mate-1.0.0
P-000006 study-mate-gpt-host
P-000007 理论编写
P-000008 输入法优化 (D盘)
P-000009 AI视频洞察
```

`AI视频洞察` 原始体积约 1.5GB，包含大量安装包、音频和构建产物。索引默认跳过二进制、媒体、办公包和构建目录，只保留代码、文本和配置三类内容，因此实际进入索引的约 1522 个文件。

## 本地工作流

SQLite 默认位于 `DASHBOARD/data/index.sqlite3`。项目必须显式注册；扫描器不跟随符号链接，并默认排除 `.git`、虚拟环境、缓存、依赖和构建目录。

```powershell
python -m CORE.index.commands register <项目名> <项目绝对路径>
python -m CORE.index.commands scan <项目ID>
python -m CORE.index.commands code <项目ID>
python -m CORE.index.commands search <项目ID> "关键词" --mode text
python -m CORE.index.commands request '{"op":"status","project_id":"P-000001"}'
python -m CORE.index.commands context <项目ID> "修改兴趣评分算法"
python -m CORE.index.commands health
python scripts/propose_modules.py --project-id P-000010 --paths CORE,DASHBOARD,scripts --output LOGS/MODULE_PROPOSALS.md
python scripts/verify_hard_guarantees.py
python scripts/bootstrap_interest_tracker.py
python -m DASHBOARD.backend --port 8765
```

浏览器打开 <http://127.0.0.1:8765/>。前端页面全部为简体中文，只通过 `/api/console/*` 与 `/api/system/*` 访问后端，不直接读取 SQLite 或项目文件。

## 工作区控制台

- **项目**：项目列表、注册、扫描、代码索引、状态与计数，设置当前项目。
- **代码浏览**：Text / Name / Path / Metadata 搜索、活动文件列表、符号搜索、对象关系与文件详情。
- **语义**：Problem / Goal / Module / Tag / Annotation 五个子页；模块语义详情包含主要目标、目标、问题链、标签、注释、语义关系、语义历史与实现，可新增或编辑标签和注释；语义漂移统一显示「需要审查」。
- **PGMI 协作**：人机共同查看同一份 Problem → Goal → Module → Implementation。每条语义带
  归属（人类确认 / AI 提出 / 系统派生）、所有者、代码证据（路径 + 文件状态 + 内容 hash 前 12 位）、
  标签与注释、模块依赖、未绑定实现与待审漂移。数据来自 `GET /api/console/projects/{pid}/pgmi`。
- **上下文构建**：输入任务与最大条目数，展示每条目的路径、得分、选取原因、语义标签与含义，并可展开复制原始 ContextPackage JSON。
- **系统**：概览、健康、审计日志、状态。

深链接：`#/projects`、`#/code/search`、`#/semantic/module`、`#/context`、`#/system/overview` 等，详见 `DASHBOARD/frontend/README.md`。

## 控制台 API

```text
GET  /api/console/projects
POST /api/console/projects
POST /api/console/projects/{pid}/scan
POST /api/console/projects/{pid}/code
GET  /api/console/projects/{pid}/search?query=&mode=text|name|path|metadata
GET  /api/console/projects/{pid}/semantic/search?query=
GET  /api/console/projects/{pid}/semantic/objects?type=problem|goal|module|implementation
GET  /api/console/projects/{pid}/module-proposals?paths=CORE,DASHBOARD
GET  /api/console/projects/{pid}/pgmi
GET  /api/console/projects/{pid}/uml?max_nodes=18
POST /api/console/projects/{pid}/modules/{mid}/tasks
POST /api/console/module-tasks/{task_id}/evidence
POST /api/console/module-tasks/{task_id}/complete
GET  /api/console/projects/{pid}/module-checkpoints
POST /api/console/module-checkpoints/{checkpoint_id}/decision
GET  /api/console/projects/{pid}/semantic/modules/{mid}/meaning
GET  /api/console/projects/{pid}/semantic/goals/{gid}/modules
GET  /api/console/projects/{pid}/semantic/problems/{problem_id}/chain
POST /api/console/projects/{pid}/context
GET  /api/system/overview
GET  /api/system/health
GET  /api/system/audit
GET  /api/system/logs?limit=100&level=INFO&component=http
GET  /api/system/status
```

完整契约见 `DASHBOARD/backend/CONSOLE_API_CONTRACT.md`。旧版 `/api/overview`、`/api/projects`、`/api/alerts` 仍保留为原始聚合 JSON。

## 运行日志

系统区分两类日志：

- 业务审计事实：SQLite 中的 `operation_log`、`token_audit`、`decision_log`、`change_log`、`workspace_events` 和实验 `trace_events`。
- 进程运行日志：`LOGS/runtime/application.jsonl`，一行一个 JSON，记录启动、HTTP 请求、Gateway 接收/拒绝、Kernel 命令、模块建议与错误。

查看最近日志：

```text
GET /api/system/logs?limit=100&level=ERROR&component=http
```

浏览器控制台进入「系统 → 运行日志」也可以查看。日志默认按 5 MB 轮转，保留 5 份；配置位于 `config/system.toml` 的 `[logging]`。

## 阶段状态

Phase 0 到 Phase 10 的核心 MVP 能力已建立，但部分能力仍是标准库基础版本。当前限制和后续增强见 [`PROJECT.md`](PROJECT.md)。

需要人工或其他 GPT 复查时，直接使用 [`REVIEW_PACKAGE.md`](REVIEW_PACKAGE.md)。其中包含架构图、主要 API、验收结果、已知风险和可复制的审查提示词。

## Agent 接口

Workspace Console 同时提供本地 Agent 可用的 HTTP JSON 接口。它不是 LLM 模型接口，而是受控 Context 准备接口：外部 Agent/LLM 通过它拿到最小必要上下文，再自行完成认知与推理。

```text
GET  /api/agent/capabilities   能力说明，不读取项目内容
POST /api/agent/context        准备 ContextPackage
POST /api/agent/request        执行一条受控 Gateway 请求
GET  /api/agent/module-proposals  只读模块边界建议
GET  /api/agent/uml  中文 UML 视图模型
POST /api/agent/module-proposals/apply  Agent 自动创建 Goal、声明模块、绑定实现并派生依赖
```

示例：

```powershell
# 能力说明
Invoke-RestMethod http://127.0.0.1:8765/api/agent/capabilities

# 为 Agent 准备上下文
$body = @{
  project_id = "P-000001"
  task = "如果修改兴趣评分公式，哪些文件最可能需要修改？"
  agent = "my-agent"
  max_items = 8
} | ConvertTo-Json

Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8765/api/agent/context `
  -ContentType "application/json; charset=utf-8" `
  -Body ([Text.Encoding]::UTF8.GetBytes($body))

# 执行受控 Gateway 请求
$request = @{
  op = "search"
  project_id = "P-000001"
  agent = "my-agent"
  query = "interest score"
  mode = "text"
  limit = 5
} | ConvertTo-Json

Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8765/api/agent/request `
  -ContentType "application/json; charset=utf-8" `
  -Body ([Text.Encoding]::UTF8.GetBytes($request))
```

限制：

- 仅绑定回环地址，不提供远程认证。
- `agent` 名称只是请求标签，不是安全身份。
- 所有读取仍经过 Gateway，预算、项目归属、敏感路径检查不绕过。
- 不调用 LLM，不自动修改项目源码。

### Agent 端点的返回整形（2026-12-06）

实测（[`E1_RESULT.md`](LOGS/EXPERIMENT_RESULTS/E1_RESULT.md)）：`impact` 一次返回 5 万字符、
`context` 每条带正文、`uml` 每次 4–5 万字符。这些内容进入上下文后会一直留在那里，
后面每一步都要重发一次。

现在 `/api/agent/*` 在边界处统一整形（`DASHBOARD/backend/agent_view.py`）：

| 端点 | 默认行为 | 上限 |
|---|---|---|
| `context` | 去掉 `content`，`outline` 只留「符号名@行号」；`max_items` 夹在 1–12 | 8 KB |
| `impact` | 只留候选摘要（对象/分数/理由/证据），列表截断 | 4 KB |
| `uml` | 字段白名单 + 最多 3 张图 × 6 节点 | 4 KB |
| `events` | 默认 `limit=20`，长字段截断 | 3.5 KB |
| `capabilities` | 只压长描述；操作清单是契约，不截断 | 3.5 KB |

实测五个端点合计 **259,930 → 16,210 字符（-94%）**。每个返回体带 `_budget`
（`chars` / `cap` / `truncated` / `within_cap`），便于调用方判断拿的是指针还是全文。
需要正文时用 `POST /api/agent/request` 的 `op=read` 按行取；
确实要整包正文时，`POST /api/agent/context` 传 `include_content: true`。

`op=read` 支持**一次取多段窗口**（1–8 段，一次读文件、一次计费、一次请求）：

```json
{"op": "read", "project_id": "P-000001", "agent": "a", "id": "F-000008",
 "windows": [{"start_line": 10, "end_line": 40}, {"start_line": 120, "end_line": 160}]}
```

返回 `{"kind": "lines", "windows": [{"start_line", "end_line", "lines", "content"}], "tokens": ...}`。
`windows` 不能与 `start_line`/`end_line` 同时使用；越界或空数组会明确报错。
动机：E2 实测「只读窗口」生效后 Agent 变成一段一段地取，步数 +32%——合并成一次请求把取数次数降回去。

更进一步，`read` 还支持**一次读多个对象**（1–8 个，每个可带自己的窗口或行范围）：

```json
{"op": "read", "project_id": "P-000001", "agent": "a",
 "targets": [{"id": "F-000008", "start_line": 10, "end_line": 40},
             {"id": "F-000009"},
             {"id": "F-000010", "windows": [{"start_line": 1, "end_line": 20}]}]}
```

返回 `{"kind": "batch", "items": [...], "tokens": ...}`，预算按总量记一次。

### `POST /api/agent/map`：一次调用拿到文件地图

定位原本要 `capabilities → context → impact×N → read×N` 四五步；这个端点把定位压成一步：

```json
{"project_id": "P-000001", "task": "给借阅增加续借能力", "max_files": 8}
```

返回 `{task, project_id, files: [{id, path, score, why, symbols: ["name@起-止"]}], note, _budget}`，
上限 3 KB。`note` 明确写了"地图不保证完整；缺文件用 `op=search` 定位，正文按本地路径自己读"。
实测 LibFlow（35 文件）：

```text
8 个候选文件、每文件最多 6 个符号行号，整包 2,171 字符
```

设计意图是「服务端只负责定位，Agent 用本地路径读正文」——保留文件完整性，避免把正文搬进上下文。
**地图里的行号是建索引时刻的位置，只当提示**：要正文要么整文件读，要么按符号名取；
索引没刷新时行号会偏，内容以磁盘为准。

### 任务级会话与工作集（请求里的 `session` 字段）

默认所有 Agent 请求共用一条永久会话（100 万 token / 5000 次读），后果是预算形同虚设、
用量无法按任务归属、同一段内容会被反复下发。带上 `session` 就切到任务级会话：

```json
{"op": "read", "project_id": "P-000001", "session": "exp:E2:run-12",
 "targets": [{"id": "F-000008", "start_line": 10, "end_line": 40}]}
```

- **独立预算**：200k token / 24 文件 / 60 次读 / 单文件 20k / 200 请求（`TASK_BUDGET`）。
- **独立用量**：按 `task:<session>` 记账，能直接查出"这一次任务花掉多少读/多少 token"。
- **工作集**：同一任务里同一段内容（对象 + 范围 + 内容 hash 相同）只下发一次；
  重复请求返回 `{"kind": "already_delivered", "range": "10-40", "delivered_at_seq": 3}`，
  不再重发正文；内容变了（hash 不同）正常再下发。
- 控制台 UI 不带 `session`，行为完全不变。

控制台 UI 不受影响：它读 `/api/console/*`，仍是完整数据。

## Workspace Kernel Phase 1

本版本新增了最小 Kernel：

```text
Command
State
Event
Ownership
Impact Candidate
```

核心接口：

```text
POST /api/agent/command      提交 Command
GET  /api/agent/events       查看 Event
GET  /api/agent/impact       查看 Impact Candidate
```

支持的命令：

```text
create_goal / update_goal / delete_goal
create_module / update_module / delete_module
create_implementation / bind_implementation
create_relation
change_ownership
record_file_change
```

新增表：

```text
workspace_actors
workspace_commands
workspace_events
workspace_ownership
```

约束：

- Command 成功才产生 Event。
文件可以直接创建/修改，但必须通过 `record_file_change` 把变化记录进 Workspace。
- Command 失败只留下 rejected 记录，不产生 Event。
- Goal / Module / Implementation 的创建者成为 owner。
- 跨 owner 修改会被拒绝。
- Impact Candidate 只是派生结果，不写入权威状态。
- Workspace 不自动创造 Goal / Module，不自动裁决冲突。

## Agent 实验与调试系统

`CORE/experiments/` 回答两个问题：在控制其他变量不变的情况下，Workspace 是否降低 Agent 完成软件工程任务的成本；如果降低，是通过什么 Workspace 机制改变了 Agent 行为。

```text
固定 Task Prompt → Experiment Runner
   ├── Workspace OFF (Baseline) ─┐
   └── Workspace ON  (Treatment)─┴→ Run → Debugger → Debug Cache → Analyzer → GUI
```

关键约束：

- Task Prompt 完全固定：Baseline 与 Workspace 使用逐字节相同的 Prompt，`prompt_hash` 在分析时校验。
- Workspace ON / OFF 由运行器的工具权限层控制（`workspace_context` / `workspace_request` 只在 ON 时存在），**不修改 Prompt**。
- Debug 数据与正式工程状态分离：Debug Cache 是独立的 `DASHBOARD/data/experiments.sqlite3`；Analyzer 只拿得到只读连接，无法修改原始 Trace。
- Debug OFF 时 Agent 照常运行，只是不保存详细 Trace，Workspace 功能不受影响。
- 运行隔离：Runner 在 `PROJECTS/_experiment_sandbox/<experiment>/<task>/work` 的副本上运行，源仓库不会被修改。
- 第一层盲测：配对比较 + 差值 + 相对变化 + Bootstrap 95% CI；成功率单独处理，「成本下降但成功率下降」标记为 `Efficiency Gain With Success Regression`。
- 第二层机制分析：从 Trace 统计 Context 使用、文件读取、搜索、工具调用、重复读取、错误恢复与测试重试。

```powershell
python scripts/bootstrap_experiment_demo.py
python -m DASHBOARD.backend --port 8765   # 浏览器打开 http://127.0.0.1:8765/#/experiments
```

HTTP 契约见 [`DASHBOARD/backend/EXPERIMENTS_API.md`](DASHBOARD/backend/EXPERIMENTS_API.md)，设计与 TODO 见 [`EXPERIMENTS.md`](EXPERIMENTS.md)。

> 本仓库没有 LLM Provider：内置 `reference-replay-agent` 是确定性参考夹具，用于验证实验基础设施，其数字不是真实 LLM 实验结论。

## Agent Bridge 与行为记录

新增可插拔 Agent 接口层：

```text
CORE/agent_bridge/
```

策略模式：

```text
workspace_only
workspace_first
direct_allowed
```

HTTP 接口：

```text
POST /api/agent/session   创建 Agent 会话
POST /api/agent/tool      执行 Agent 工具调用
GET  /api/agent/behavior  查询 AI 行为记录
```

支持工具：

```text
capabilities
context
request
command
events
impact
```

行为记录写入 `agent_behavior_log`，包含：

```text
session_id
agent
project_id
policy_mode
interface
action
arguments
result_summary
status
error
duration_ms
workspace_command_id
created_at
```

敏感字段会被脱敏；不记录完整文件内容。

### 实验系统

仓库同时已有对照实验系统：

```text
CORE/experiments/
DASHBOARD/backend/experiments.py
EXPERIMENTS.md
```

它支持：

```text
baseline 条件：直接文件工具，不开放 Workspace 工具
workspace 条件：直接文件工具 + Workspace Context / Request
```

并记录：

```text
Run
Trace
Tool calls
WorkspaceAccessDenied
ContextRequested / ContextReturned
写文件 / 命令 / 测试事件
```

实验数据独立存放：

```text
DASHBOARD/data/experiments.sqlite3
```

正式工程状态仍只存在于：

```text
DASHBOARD/data/index.sqlite3
```

## 当前明确限制

- Index 默认只索引文本/代码/配置；二进制、媒体、Office 包和构建产物（如 `.exe`、`.mp4`、`.png`、`.pdf`、`.zip`、`.dll`）会被跳过。

- SQLite FTS5 对中文按连续 CJK 串分词，中文任务串直接 Text Search 基本不会命中；中文语义定位依赖 Semantic Layer 的标签、注释、关系与 ContextEngine 语义扩展。
- 只对 Python 做 AST Symbol / Relation；Relation 是基础确定性启发式，不是完整静态类型分析。
- 控制台无认证，只允许回环地址；同机进程仍可访问，不能当作安全身份边界。
- 没有 LLM Provider、Embedding、向量数据库、WebSocket 或 IDE 集成。
- Semantic Layer 不自动 Review、不裁决 Goal 冲突、不做必要性、最优性、合并拆分判断。
- Git History、复杂 Git rename、文档过期检测、Token 异常检测和多进程写入协调仍未实现。

## 目录职责

```text
_SYSTEM/           系统规则与协议
CORE/index/        文件事实层、Search、Symbol、Relation
CORE/gateway/      唯一 Agent 访问入口
CORE/context/      渐进式 Context 组装（可选 Semantic 扩展）
CORE/semantic/     Problem / Goal / Module / Implementation 语义事实层
CORE/adapter/      模型无关 Agent Adapter
CORE/audit/        Append-only 审计
CORE/maintenance/  健康检查
CORE/experiments/  实验运行器、Debugger、Debug Cache、Analyzer（A/B 对照）
DASHBOARD/backend/ Console / System / Experiments JSON API
DASHBOARD/frontend/ 简体中文原生前端
DASHBOARD/data/    中央 SQLite 数据库（index.sqlite3）与独立 Debug Cache（experiments.sqlite3）
scripts/           引导与运维脚本（含 run_tests.py 与 bootstrap_experiment_demo.py）
PROJECTS/          项目模板、项目目录与实验夹具项目
LOGS/              决策与运行日志
TASKS/             Task 记录
tests/             自动化测试
```
