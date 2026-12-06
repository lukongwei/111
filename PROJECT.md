# AI Workspace Project

## 项目目标

建立本地 AI Workspace，让多个 LLM / Agent 通过受控的 Context Gateway 共享确定性 Index 和最小充分 Context。

## 当前状态

已完成一个可运行的全链路 MVP 基线，覆盖规范中的 Phase 0 到 Phase 10 核心骨架：

- Filesystem Index：项目注册、SQLite、文件元数据、Hash、稳定 ID、增量扫描、移动/删除历史。
- Search：Name、Path、Text、Metadata 四种确定性搜索。
- Symbol：Python AST 的 Class、Function、Import 基础结构。
- Relation：imports、calls、tests、contains 基础关系。
- Gateway：结构化请求、项目隔离、敏感文件保护、读取粒度、Context Budget 和操作审计。
- Context：确定性候选检索、渐进式读取、关系扩展和带语义元数据的 Context Package。
- Adapter：模型无关的 Agent 输入/输出适配器。
- Dashboard：中央 JSON HTTP API、`/api/console/*` 与 `/api/system/*` 控制台 API，以及简体中文原生前端。
- Audit：Operation、Decision、Change、Token Audit append-only 写入器。
- Maintenance：项目根目录、失败扫描、孤立 Symbol 等确定性健康检查。
- Semantic Layer v0.1：Problem、Goal、Module、Implementation、可追溯关系、Provenance、标签、注释、语义历史、组合查询（模块含义 / 目标模块 / 问题链 / 模块问题链）和 Drift Review 记录。
- Workspace Kernel Phase 1：新增 Command / State / Event / Ownership / Impact Candidate 最小闭环，以及 `/api/agent/command`、`/api/agent/events`、`/api/agent/impact`。
- 模块边界建议器：基于现有 Index 关系图、文件规模与目录亲和关系做确定性图割/聚类，受文件数 / 行数 / Token 上限约束；提供 `/api/console/projects/{pid}/module-proposals` 与 `/api/agent/module-proposals`，建议查询为只读；Agent 可调用 `POST /api/agent/module-proposals/apply` 自动创建 Goal、声明模块、绑定实现并派生依赖。
- 运行日志：新增 `CORE/common/logging.py`，输出 `LOGS/runtime/application.jsonl`，记录启动、HTTP 请求、Gateway、Kernel 命令、模块建议和错误；提供 `GET /api/system/logs` 与控制台「系统 → 运行日志」页面。
- 项目 UML 图谱：`CORE/kernel/project_uml.py` 从现有 Index / Semantic 事实生成三张中文只读视图（P→G→M→I 语义追溯、模块组件、文件依赖），每个节点带目的与真实路径；提供 `/api/console/projects/{pid}/uml`、`/api/agent/uml` 和控制台「UML 图谱」页面；节点可点击查看目的、路径、关系边，并可基于节点目的与路径直接生成 Agent ContextPackage；SVG 视图支持按钮、滚轮缩放和拖拽平移。
- 模块任务闭环：ModuleWorkflowService 提供显式模块上下文 → 任务 → 证据 → 自动 Semantic Drift → Checkpoint → 人工接受/打回；模块自动落库会跳过与已有模块共享实现文件的提案，保证旧模块不变。

- Agent Bridge：可插拔 Agent 接口层，支持 workspace_only / workspace_first / direct_allowed 策略，新增 `/api/agent/session`、`/api/agent/tool`、`/api/agent/behavior` 与行为日志。- Agent 接口：`/api/agent/capabilities`、`/api/agent/context`、`/api/agent/request`，只准备受控 Context，不调用 LLM、不绕过 Gateway。
- Experiment / Debug / Analyzer：`CORE/experiments/` 提供 A/B 对照实验运行器、Debugger、独立 Debug Cache、Bootstrap 置信区间分析器和 `/api/console/experiments/*` 接口；GUI 新增 `#/experiments` 页。
- 成本优化（步数 / token / 时间）：增量索引与批量登记（`refresh_paths`、`record_file_changes`）、读内容整形（只给结构 + 指纹 + 指针，正文按行取）、`declare_module` 复合命令与工程结构关系形状、会话工作集审计；设计见 [`EXPERIMENTS.md`](EXPERIMENTS.md) 第 12 节。
- 演示引导：`scripts/bootstrap_interest_tracker.py` 幂等注册、扫描、代码索引 `PROJECTS/interest_tracker` 并写入演示语义链。
- 实验演示引导：`scripts/bootstrap_experiment_demo.py` 在夹具项目 `PROJECTS/experiment_target` 上跑通「固定 Task Card → Workspace OFF/ON → Run/Trace → Analyzer → 对照结果」；`scripts/run_tests.py` 是受限 Windows 沙箱下的全量测试入口。

当前全量测试：301 个用例，300 通过，1 跳过（Windows 符号链接权限限制）。

## Workspace 成本优化与语义层加固（本工作区增量）

- **写侧减步**：`record_file_changes`（批量登记，替代逐文件 `record_file_change`，实测把 107 次全量重扫压到 1 次增量）、
  `declare_modules`（一次声明多个模块）、`derive_module_relations`（**从代码导入图派生模块间依赖**，
  Agent 不必手写十几条关系）、`transfer_project_ownership`（一次性移交项目内全部语义对象所有权）。
- **重复模块拦截**：`declare_module(s)` 遇到同名模块默认**复用**并返回 `reused: true`
  （实测重复模块会让 `depends_on` 成对出现，并直接把 impact 召回从 100% 压到 75%）。
- **未绑定文件提示**：`record_file_changes` 返回值带 `unbound_files`——登记过但没有任何模块通过
  `realized_by` 绑定的路径（只提示，不自动归属）。
- **派生边可退休**：`semantic_relations` 是 append-only（触发器禁止 UPDATE/DELETE），
  退休 = 追加一条 `state='deprecated'` 且 `supersedes_relation_id` 指向旧行的替代记录；
  读取侧用 `SemanticService.live_relation_condition()` 过滤。**只自动退休 System 派生的边**，
  人和 Agent 手写的边只报告。
- **调用边按导入绑定解析**：`calls` 边不再做全局裸名匹配，改为按
  `from X import y` / `import X` 的绑定解析（不变量：跨文件但未导入的 `calls` 边 = 0）。
  已知限制：`Kind.A` 这类**属性/常量访问不是调用**，不产生 `calls` 边。

- Agent 端点返回整形（`DASHBOARD/backend/agent_view.py`）：`context` 默认不给正文、
  `impact` 只给候选摘要、`uml` 走字段白名单、`events` 默认更小、每个返回体带 `_budget`。
  实测五个端点合计 259,930 → 16,210 字符（-94%）；`include_content: true` 可恢复整包正文。
  依据见 [`LOGS/EXPERIMENT_RESULTS/E1_RESULT.md`](LOGS/EXPERIMENT_RESULTS/E1_RESULT.md)。
- **读窗口按经济模型定大小**（`CORE/gateway/window_policy.py`）：`read` 不显式给行号时，
  一次读取的 token 上限 = 275,000 ÷ 剩余步数（一步 ≈ ¥0.0055，缓存 ¥0.02/百万）。
  文件比窗口小则整读；更大则返回窗口正文并带 `next_start_line` 续读指针。
  剩余 60 步 ≈ 4,600 token（≈460 行），剩余 10 步可整读。请求可带可选 `remaining_steps`。
- **能力说明带命令形状与批量示例**：`GET /api/agent/capabilities` 返回
  `kernel_operations_detail`（17 条命令的 required/optional/example）、`command_envelope`、
  `recommended_flow`（map → read targets → commit）与 `request_examples`
  （`targets` 一次 ≤8 对象、每对象 ≤8 段窗口）。动机：E3 黑箱臂只看到 op 名字时
  一个文件一次 `read`，12 个文件 12 步；批量示例把它写成可发现的事实。
- **派生依赖修两个缺陷**：`derive_module_relations` 的 `existing` 查询原先把别的项目的边
  当陈旧边退休（每次派生误退休 42 条），现已按本项目模块过滤；重复退休不再抛
  `UNIQUE constraint failed`。配合 schema v9 的 `generation`，"退休→复活→再退休"
  可以完整循环。
- **schema v9：关系可退休→复活**（`semantic_relations.generation`）：append-only + 旧唯一键
  `UNIQUE(..., state)` 让同一条边最多一条 active / 一条 deprecated，"退休后代码回滚"无法再建边。
  v9 把 `generation` 加进唯一键，历史完整保留、循环闭合；v8 库在打开时自动重建该表
  （`IndexDatabase._ensure_relation_generation`）。
- **提交后一步同步**（`sync_after_commit` + `.githooks/post-commit`）：一条命令完成
  「登记改动文件 + 增量刷新索引 + 派生模块依赖」，替代 E1 里 4–10 步的手工记账。
  钩子是本机进程，**零模型步数、零 token**，失败 fail-open（`scripts/git_sync_hook.py`）。
  安装：`git config core.hooksPath .githooks`，并设 `git config workspace.project P-xxxxxx`。
- **会话内 AI 接管语义对象**（`CORE/kernel/ownership.py`）：命令带 `session` 时，AI 可以改
  另一个 AI 拥有的对象；Human / System 拥有的对象仍受保护。**HTTP 端点自动补 session**
  （`auto:<actor>`），所以 Agent 不需要知道上一次是谁建的、也不用传参数。依据：E3 复测里
  7 次 `update_module` 全因 actor 与创建者不同被 403（7 步 ≈ ¥0.04），而 actor 是自报的，
  agent 之间的名字差异不是安全边界。
- 定位与取数减步：`POST /api/agent/map` 一次给出"改哪些文件 + 符号行号"（实测 8 文件 / 2,171 字符）；
  `op=read` 支持 `windows`（一次多段）与 `targets`（一次多对象，1–8 个）。动机见 E2 结果：
  一段一段取会让步数 +32%，而步数直接等于上下文成本。
- **PGMI 协作页**（`#/pgmi` + `GET /api/console/projects/{pid}/pgmi`）：人机共同查看 P→G→M→I，
  每条带归属（Human/AI/System）、所有者、代码证据（路径/状态/hash）、标签注释、依赖、未绑定实现与待审漂移。

## 当前明确限制

- Index 默认只索引文本/代码/配置；二进制、媒体、Office 包和构建产物（如 `.exe`、`.mp4`、`.png`、`.pdf`、`.zip`、`.dll`）会被跳过。

- 目前只对 Python 提供 AST Symbol 和基础 Relation；其他语言仍只有文件级 Index。
- 调用关系是确定性启发式的基础版本，不等价于完整静态类型分析。
- SQLite FTS5 对中文按连续 CJK 串分词，中文任务串直接 Text Search 基本不会命中；中文语义定位依赖 Semantic Layer 与 ContextEngine 语义扩展。
- 控制台是标准库 JSON HTTP API 加原生 HTML/CSS/JS，无框架、无构建步骤、无外部 CDN，仅允许回环地址且无认证。
- Git History、复杂 Git rename、文档过期检测、Token 异常检测和多进程写入协调仍属于增强项。
- Index schema 已升级到版本 9；版本 2/3/4/5/6/7/8 数据库只做结构补齐和版本提升，不提供通用历史迁移工具（v8→v9 例外：`semantic_relations` 重建并加 `generation`）；其他旧版本需要重新建立。
- Semantic Layer 当前为 v0.1 持久化事实层；Problem 创建入口是受信任管理 API，不代表已经具备 Human 身份认证或确认工作流。
- Semantic Layer 不自动裁决 Goal 冲突、模块必要性、最优性、合并拆分或 Mathematical Problem 修改。
- 没有 LLM Provider、Embedding、向量数据库、WebSocket 或 IDE 集成。

## 实验系统明确限制

- **E3 结论（2026-12-06，n=1 对，黑箱）**：把记账改成提交后自动同步（0 步）后，
  成本比仍是 **1.57×**（OFF 64 步 / ¥0.381，ON 91 步 / ¥0.599），质量 14/14 持平。
  多出来的钱主要在**调用次数**（ON 30 次 Workspace API），不在记账；3 次 `update_module`
  因所有权被拒（actor 自报问题）；`capabilities` 参数形状生效（参数试探 17 → 0）。
  **复测**（`capabilities` 增加 `recommended_flow` + 批量 `targets` 示例后）：
  调用 **30 → 14**、步数 **91 → 50**、成本 **1.57× → 1.18×**，质量仍 14/14；
  剩余差距的约 60% 来自 7 次所有权 403。详见
  [`LOGS/EXPERIMENT_RESULTS/E3_BLACKBOX_RESULT.md`](LOGS/EXPERIMENT_RESULTS/E3_BLACKBOX_RESULT.md) 与
  [`LOGS/EXPERIMENT_RESULTS/E3C_RESULT.md`](LOGS/EXPERIMENT_RESULTS/E3C_RESULT.md)。
  同一夹具还有一份"正文读取路径对照"（窗口读 vs 本地整文件），见
  [`LOGS/EXPERIMENT_RESULTS/E3_RESULT.md`](LOGS/EXPERIMENT_RESULTS/E3_RESULT.md)。

- **E1 结论（2026-12-06，n=3 配对，LibFlow 续借任务）**：产品口径下（Workspace 可用 + 必须同步语义层）
  token 计费成本为对照组的 **1.54 倍**（95% CI 1.34–1.76），模型时间 1.33×、工具时间 1.20×，
  质量持平（两臂独立探针均 14/14）。三次 ON 运行都"先查影响面再改"，三次 OFF 无泄漏。
  详见 [`LOGS/EXPERIMENT_RESULTS/E1_RESULT.md`](LOGS/EXPERIMENT_RESULTS/E1_RESULT.md)。
  限制：n=3、夹具 2.6k 行且文档新鲜、产品口径把"检索"与"记账"捆在一起、应用层操作化而非工具级强制。

- 没有 LLM Provider：内置 `reference-replay-agent` 是确定性参考夹具，重放 Task Card 上的
  `reference_plan`（实验配置，不属于 Prompt，也永远不会发送给 Agent）。它的数字只能验证
  `Run → Trace → Cache → Analyze → GUI` 全链路，不能作为真实 LLM 实验结论。
- 子进程 Agent 的 Workspace 权限只有应用层声明（环境变量 + 任务包），没有 OS 级强制；
  真正强制需要独立 OS 用户 / 沙箱 / MCP 工具限制。
- `Run Experiment` 是同步 HTTP 调用，没有后台任务与进度推送；没有 Docker、集群或分布式调度。
- Analyzer 只做配对 Bootstrap 置信区间，不做多重比较校正或功效分析；`n` 很小时区间可能退化。
- 没有 LLM 时 Token 由长度启发式估算，Cost 只在配置单价后非零，都只能按相对变化解释。
- Analyzer 只输出结构化指标与固定规则 verdict，不自动生成研究结论、不判断 Workspace 是否正确。
- 设计、数据流、统计方法与 TODO 见 [`EXPERIMENTS.md`](EXPERIMENTS.md)，HTTP 契约见
  [`DASHBOARD/backend/EXPERIMENTS_API.md`](DASHBOARD/backend/EXPERIMENTS_API.md)。

## 测试环境注意

`python -m unittest discover -s tests` 在受限 Windows 沙箱下会因 CPython 3.13 的
`tempfile.mkdtemp()`（0o700 DACL 在受限令牌下不可写）失败，与项目代码无关。请使用：

```powershell
python scripts/run_tests.py
```

该入口先导入 `tests` 包安装临时目录兼容层，再运行同一套测试。

## 验收标准

- `python -m unittest discover -s tests -p "test_*.py" -v` 全部通过。
- Index、Search、Symbol、Relation、Gateway、Context、Adapter、Console API、语义层、Audit、Maintenance 均有自动化覆盖。
- `tests/test_interest_tracker_acceptance.py` 在临时数据库上覆盖真实 `PROJECTS/interest_tracker` 的语义链、幂等引导和七个中文任务的 ContextEngine 语义扩展。
- Agent 只能通过 Gateway 获取项目上下文，不能直接使用本地文件系统或 SQLite。
- 超过预算、跨项目、敏感路径和非法请求必须被拒绝并记录审计。
- 工作区保持 Git 可追踪且文档与实现一致。
- 应用层 Gateway 边界不等同于 OS 沙箱；若 Agent 不可信，必须使用独立进程、独立 OS 用户或沙箱隔离。
- Mathematical Problem 的语义定义权属于 Human；AI 只能提出修改建议，不能静默修改。

## 复查入口

完整的人工/GPT 复查资料见 [`REVIEW_PACKAGE.md`](REVIEW_PACKAGE.md)，包括架构、数据流、模块职责、主要 API、验收结果、风险和复查提示词。

## 运行方式

```powershell
python -m unittest discover -s tests -p "test_*.py" -v
python scripts/run_tests.py
python scripts/bootstrap_interest_tracker.py
python scripts/bootstrap_experiment_demo.py
python -m CORE.common.app
python -m CORE.index.commands --help
python -m DASHBOARD.backend --help
python -m DASHBOARD.backend --port 8765
```

浏览器打开 <http://127.0.0.1:8765/> 使用简体中文工作区控制台，`#/experiments` 查看实验对照。
