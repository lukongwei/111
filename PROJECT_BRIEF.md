# AI Workspace 项目 Briefing

> 一份文档看懂：**目标是什么、要达到什么、文件在哪、有什么工具、现在到哪一步了**。
> 配套文档：[PROJECT.md](PROJECT.md)（项目自述）、[REVIEW_PACKAGE.md](REVIEW_PACKAGE.md)（人工复查包）、
> [HANDOVER.md](HANDOVER.md)（实验交接）、[EXPERIMENTS.md](EXPERIMENTS.md)（实验系统设计）、
> [AGENTS.md](AGENTS.md)（Agent 行为规则）、[SEMANTIC_LAYER.md](SEMANTIC_LAYER.md)、[SECURITY_BOUNDARY.md](SECURITY_BOUNDARY.md)。

---

## 1. 目标（三层，别混）

### 1.1 产品目标（`PROJECT.md`）

> 建立本地 AI Workspace，让多个 LLM / Agent 通过**受控的 Context Gateway**
> 共享**确定性 Index** 和**最小充分 Context**。

翻译成大白话：**不要让每个 Agent 都去翻一遍文件系统**。建一个本地索引 + 语义层，
Agent 通过受控接口问"这个任务相关的是哪些文件、哪些模块、改了会波及什么"，
拿到最小够用的上下文，而不是把整个仓库塞进 prompt。

### 1.2 工程目标（硬约束，`AGENTS.md` + `_SYSTEM/`）

- **职责分离**：Index / Gateway / Context / Task / Log / Git 不许混在一起
- **不给 Agent 任意路径读权限**：必须走 Gateway（注意：这是**应用层**约定，不是 OS 沙箱）
- **语义层规则**：关系必须带 rationale + Trigger/Gap/Response；**语义历史不得静默删除**；
  Mathematical Problem 只能 Human 确认；不得把 Annotation/Provenance/Drift 写成自动裁决
- **实现、测试、文档三者一致**；没实现的能力必须标 TODO，不许用占位代码假装完成
- **每次改动后跑全量测试并如实报告失败**

### 1.3 实验目标（当前主线）

> **在控制其他变量的情况下，Workspace 是否降低 Agent 完成软件工程任务的成本？**

两阶段：**构建**（从零做项目，ON 臂边做边写语义层）+ **维护**（换 fresh Agent 加功能，ON 臂继承并同步语义层）。
详细设计见 [EXPERIMENTS.md](EXPERIMENTS.md) 与 [LOGS/EXPERIMENT_RESULTS/](LOGS/EXPERIMENT_RESULTS/README.md)。

---

## 2. 要达到什么（验收标准）

### 2.1 项目自身（`PROJECT.md` 明文）

| # | 标准 | 现状 |
|---|---|---|
| 1 | 全量测试通过 | **219 通过 / 1 跳过**（`python scripts/run_tests.py`） |
| 2 | Index/Search/Symbol/Relation/Gateway/Context/Adapter/Console/语义层/Audit/Maintenance 均有自动化覆盖 | ✅ 21 个测试文件 |
| 3 | `interest_tracker` 验收测试覆盖语义链 + 幂等引导 + 七个中文任务 | ✅ |
| 4 | Agent 只能通过 Gateway 取上下文，不能直连文件系统/SQLite | ✅ 应用层；**非 OS 强制**（见 `SECURITY_BOUNDARY.md`） |
| 5 | 超预算 / 跨项目 / 敏感路径 / 非法请求必须被拒并审计 | ✅ |
| 6 | 工作区 Git 可追踪且文档与实现一致 | ⚠️ **有偏差，见 §6** |
| 7 | Gateway 边界 ≠ OS 沙箱，不可信 Agent 必须隔离 | ✅ 已明写 |
| 8 | Mathematical Problem 定义权属于 Human | ✅ 已落实 |

### 2.2 实验自己的验收（我们额外定的）

- 两臂**代码逐字节相同**（哈希核验）+ 任务卡同一份 + 运行说明除 Workspace 段外逐字节相同
- 唯一变量 = 有没有 Workspace
- 质量用**独立探针**评（不采信 Agent 自述）
- **Workspace 臂若未完成同步 → 该格作废**（不能把"没维护"算成"更便宜"）
- 每格至少 3 次重复才能谈分布

### 2.3 实验现状

| 轮 | 臂 | Workspace | 步数 | 成本 | 质量 | 有效 |
|---|---|---|---|---|---|---|
| 1 | fix-bare | 无 | 77 | ¥0.422 | 14/14 | ✅ |
| 1 | fix-off | 无 | 150 | ¥0.702 | 14/14 | ✅ |
| 1 | fix-on | 有 | 170 | ¥0.909 | 14/14 | ✅ |
| 2 | bare-r2 | 无 | 96 | ¥0.453 | 14/14 | ✅ |
| 2 | on-r2 | 有 | 164 | ¥0.787 | 14/14 | ✅（同步 18/18） |

**已结论**：ON/bare = 2.21×（第一轮）、1.71×（第二轮）；同配置噪声 ±25% 步数 / ±7% 成本
→ **方向可信（有 Workspace 明显更费），幅度不可信；这个夹具上没有可测的质量收益。**
累计花费 **约 ¥4.85**。

---

## 3. 文件地图

```text
default-workspace/
├── CORE/          53 文件  被测系统本体（8 个子系统，见下）
├── DASHBOARD/     20 文件  HTTP 服务 + 前端（218 MB 里主要是 data/index.sqlite3）
├── tests/         22 文件  21 个测试文件，219 用例
├── scripts/        6 文件  引导脚本 + 受限沙箱下的测试入口
├── TASKS/         37 文件  规则文档 + 实验提示词 + 实验工具包
├── PROJECTS/     137 文件  夹具项目（interest_tracker / experiment_target / _template）
├── LOGS/          65 文件  实验证据（结果、bundle、原始轨迹归档）
├── _SYSTEM/        4 文件  宪法 / 协议 / 文档规则 / 文件规则
├── config/         1 文件  config/system.toml
└── *.md                    PROJECT / REVIEW_PACKAGE / EXPERIMENTS / HANDOVER / README / AGENTS / SEMANTIC_LAYER / SECURITY_BOUNDARY
```

### 3.1 `CORE/` —— 八个子系统

| 子系统 | 关键文件 | 职责 |
|---|---|---|
| **index** | `service.py`(43 KB) `database.py`(24 KB) `relations.py` `symbols.py` `search.py` | 项目注册、SQLite schema、增量扫描、哈希、AST 符号、`imports/calls/tests/contains` 关系、FTS 搜索 |
| **gateway** | `service.py`(16 KB) | 受控读取：结构化请求、项目隔离、敏感文件保护、粒度与预算、用量审计 |
| **context** | `engine.py`(13 KB) `shaping.py`(8 KB) | 确定性候选检索、渐进式读取、关系扩展；**读内容整形**（只给结构+指纹+行号指针，正文按行取） |
| **semantic** | `service.py`(70 KB) | 语义层：Problem/Goal/Module/Implementation、带理由的关系、Provenance、标签、注释、历史、Drift、组合查询 |
| **kernel** | `dispatcher.py`(58 KB) `impact.py`(19 KB) `ownership.py` `command.py` `event.py` | Command / State / Event / Ownership / Impact 闭环；**所有写入必须走这里** |
| **experiments** | `runner.py` `analyzer.py`(36 KB) `cache.py` `debugger.py` `tools.py` `agents.py` `models.py` | A/B 对照实验运行器、Debug Cache、配对 Bootstrap 置信区间分析器 |
| **agent_bridge** | `service.py`(12 KB) `policy.py` `behavior.py` | 可插拔 Agent 接口层：`workspace_only` / `workspace_first` / `direct_allowed` 策略 + 行为日志 |
| **audit / maintenance / adapter / protocol / common** | 各 1–2 文件 | append-only 审计写入器；健康检查；模型无关适配器；协议模型；配置 |

### 3.2 `DASHBOARD/`

| 文件 | 说明 |
|---|---|
| `backend/server.py`(30 KB) | HTTP 路由：`/api/agent/*`、`/api/console/*`、`/api/system/*` |
| `backend/console.py`(39 KB) | 控制台 API |
| `backend/experiments.py` | `/api/console/experiments/*` |
| `frontend/index.html`(52 KB) + `app.js`(171 KB) | 简体中文原生前端（无框架、无构建、无 CDN），含 `#/experiments` 页 |
| `backend/KERNEL_API.md` / `CONSOLE_API_CONTRACT.md` / `EXPERIMENTS_API.md` | 三份 HTTP 契约文档 |
| `data/index.sqlite3` | **全部 Workspace 状态就这一个文件**（218 MB） |

### 3.3 `tests/`（21 个文件 / 219 用例）

`test_workspace`（总入口）`test_platform` `test_contracts` `test_index` `test_index_incremental`
`test_read_shaping` `test_kernel` `test_kernel_api` `test_kernel_composite` `test_kernel_batch_semantics`
`test_kernel_semantics_hardening`（后三个是我加的 25 个新用例）`test_semantic_platform`
`test_agent_api` `test_agent_bridge` `test_console_api` `test_experiments` `test_experiment_runner`
`test_experiment_analyzer` `test_experiment_api` `test_interest_tracker_acceptance` `_experiment_fixtures`

### 3.4 `scripts/`

| 脚本 | 用途 |
|---|---|
| `run_tests.py` | **受限 Windows 沙箱下的唯一正确测试入口**（`unittest discover` 会因 CPython 3.13 临时目录 DACL 失败） |
| `bootstrap_ai_workspace_semantics.py` | 给 AI Workspace 自身灌语义层 |
| `bootstrap_interest_tracker.py` | 幂等注册/扫描/索引演示项目 + 演示语义链 |
| `bootstrap_experiment_demo.py` | 在 `experiment_target` 上跑通「Task Card → OFF/ON → Run/Trace → Analyzer → 对照」 |
| `register_local_projects.py` | 批量注册本地项目 |

### 3.5 `TASKS/` 与 `_SYSTEM/`

```text
TASKS/AGENT_BEHAVIOR_RULES.md       Agent 行为规则（Workspace 优先、何时可直读文件）
TASKS/CODEX_WORKSPACE_RULES.md      Codex 类 Agent 的 Workspace 使用规则
TASKS/CODEX_SEMANTIC_PROMPT.md      语义层写入提示词
TASKS/CODEX_SEMANTIC_WRITER.md      语义层写入者规范
TASKS/MVP-BASELINE.md  PHASE-0/1-*.md  Phase 计划
TASKS/EXPERIMENT_PROMPTS/           实验提示词存档（12 个，见 §4.5）
TASKS/EXPERIMENT_TOOLKIT/           实验工具包（17 个，见 §4.5）

_SYSTEM/CONSTITUTION.md             宪法（不可违背的原则）
_SYSTEM/AGENT_PROTOCOL.md           Agent 协议
_SYSTEM/DOCUMENTATION_RULES.md      文档规则
_SYSTEM/FILE_RULES.md               文件规则
```

### 3.6 `PROJECTS/` 与 `LOGS/`

```text
PROJECTS/interest_tracker/     演示项目（真实夹具，被验收测试使用）
PROJECTS/experiment_target/    实验目标夹具
PROJECTS/_template/            新项目脚手架
LOGS/EXPERIMENT_RESULTS/       13 文件 + 8 个 git bundle：两轮结果、评分 JSON、评审物料、原始轨迹归档（11 MB）
```

---

## 4. 工具清单

### 4.1 Agent HTTP API（9 个端点，`python -m DASHBOARD.backend --port 8801`）

| 端点 | 说明 |
|---|---|
| `GET /api/agent/capabilities` | 能力说明（不读项目内容） |
| `POST /api/agent/context` | 给任务，返回 ContextPackage（`{project_id, task, agent?, max_items?}`） |
| `POST /api/agent/request` | 执行一条受控 Gateway 请求（取文件/符号，支持行范围） |
| `GET /api/agent/impact` | 只读影响候选（`{project_id, object_type, object_id}`）——**答的是"谁依赖我"** |
| `GET /api/agent/events` | Kernel 事件日志 |
| `POST /api/agent/command` | **执行 Workspace 写入命令**（见 §4.2） |
| `POST /api/agent/session` | 建 Agent Bridge 会话（策略：`workspace_only`/`workspace_first`/`direct_allowed`） |
| `POST /api/agent/tool` | 跑一次桥接工具动作 |
| `GET /api/agent/behavior` | 查询 append-only 行为日志 |

### 4.2 Kernel 命令（16 个，写入的唯一入口）

```text
目标    create_goal  update_goal  delete_goal
模块    create_module  update_module  delete_module
        declare_module  declare_modules（批量，推荐）
实现    create_implementation  bind_implementation
关系    create_relation  derive_module_relations（从导入图派生，推荐）
登记    record_file_change  record_file_changes（批量，推荐）
权属    change_ownership  transfer_project_ownership（一次性移交全部）
```

**分工原则**（写进 `KERNEL_API.md`）：Agent 写只有它才知道的语义（名称、职责、目标、理由、绑定）；
**模块之间的依赖方向是代码事实，交给 `derive_module_relations` 派生。**

### 4.3 控制台 / 系统 API

```text
/api/console/*               控制台读写（含 /api/console/experiments/*）
/api/system/overview        系统总览
/api/system/health          健康检查
/api/system/audit           审计
/api/system/status          状态
```

### 4.4 运行入口

```bash
python scripts/run_tests.py                  # 全量测试（唯一正确入口）
python -m DASHBOARD.backend --port 8801      # 起服务 + 前端 http://127.0.0.1:8801/
python scripts/bootstrap_interest_tracker.py # 演示项目引导
python scripts/bootstrap_experiment_demo.py  # 实验链路演示
python -m CORE.index.commands --help         # 索引 CLI
```

### 4.5 实验工具包（`TASKS/EXPERIMENT_TOOLKIT/`）

| 工具 | 干什么 |
|---|---|
| `measure.py` | 用量与成本：步数、缓存命中/未命中、输出、前缀/步、模型与工具耗时、¥ |
| `tools/zstd_extract.js` | 逐帧解压 DSH 会话轨迹（**那个文件是多帧 zstd，一次解不开**） |
| `tools/analyze_trace.py` | 轨迹归因：按工具、shell 分类、Workspace 读/写、探索/写文件、失败数、reasoning 覆盖率 |
| `tools/trace_report.py` | **一条命令出全部过程指标** |
| `tools/envctl.py` | 环境快照 / 校验 / 一键重置（**做重复实验的前提**） |
| `grade_build.py` / `grade_fix.py` | 独立功能探针（构建可比性 / 维护正确性 14 项） |
| `grade_semantics.py` | 语义层与代码对拍（⚠️ 从未成功运行过） |
| `measure_impact_truth.py` | impact 精度/召回对拍 |
| `review_pack.py` + `REVIEW_RUBRIC.md` | 独立评审物料 + 10 项评分卡 |
| `purge_experiment_projects.py` | 清掉实验项目在 Workspace 里的登记（带白名单断言 + dry-run） |
| `warmup_workspace.py` | ⚠️ 反面参考：预建语义层会污染实验，**别再用** |
| `prepare_next_round.py` / `register_on_project.py` | 造下一轮夹具 / 注册 ON 臂项目 |

提示词存档 `TASKS/EXPERIMENT_PROMPTS/`：LibFlow 规格 + 维护需求卡 + 6 份两臂运行说明 +
MiniTaskFlow 任务卡与两份说明 + 评审评分卡 + 索引（含使用纪律）。

---

## 5. 现状数字（2026-12-05 复核）

```text
测试            244 个用例 / 243 通过 / 1 跳过
Workspace 项目  12 个（P-000001~P-000010 真实 + P-000015/P-000016 实验残留）
append-only 触发器 24 个（对权威 schema 核验无缺失）
代码索引        AI Workspace 自身 210 个活跃文件
累计实验花费    ¥4.85（第一轮 ¥3.614 + 第二轮 ¥1.240）
运行中进程      Workspace API :8765
```

**我完成过的代码级修复（5 条缺陷 + 基础设施）**：

```text
#9  同名模块默认复用（重复模块曾让 impact 召回 100%→75%）
#10 record_file_changes 回报 unbound_files（没挂到任何模块的文件）
#11 派生边可退休（append-only 表用 supersedes_relation_id 追加替代行；严重度已下调）
#12 transfer_project_ownership（一条命令移交全部所有权，ON 臂实测用上了）
#13 calls 边按导入绑定解析（不变量已验证：跨文件但未导入的 calls 边 = 0）
新增：envctl（快照/重置）、trace_report（一键过程报告）、purge_experiment_projects、review_pack + 评分卡
```

---

## 6. 已知缺口与不一致（诚实清单）

| # | 问题 | 影响 | 建议 |
|---|---|---|---|
| 1 | **`PROJECT.md` 第 30 行写"204 个用例"，`REVIEW_PACKAGE.md` 也写 204/203**；实际已是 **219** | 违反"文档与实现一致"这条验收标准 | 更新这两份文档的测试数字与基线 commit |
| 2 | `PROJECT.md` 未记录我修的 5 个缺陷与新命令（`transfer_project_ownership` 等） | 同上 | 补进"当前状态" |
| 3 | `grade_semantics.py` 从未成功运行，其 JSON 不存在 | 语义层审计只有 `audit_impact.json` | 修路径后跑一次 |
| 4 | DB 里有 **3 个孤儿 `semantic_implementations`**（不在任何项目下） | 清理残留，无功能影响 | 用 purge 工具的思路清掉 |
| 5 | toolkit 里 `grade_*`/`review_pack`/`measure_impact_*` 相对路径写死在旧沙盒布局 | 直接跑找不到臂 | 用前拷回 `libflow-ab/` 下，或改成向上搜根 |
| 6 | `trace_report.py` 的 `DEFAULT_ARMS` 指向已删除的会话 id | 不带 `--arm` 会报错 | 显式传 `--arm` |
| 7 | `trace_report.py` 的 `interrupted` 判定不可靠（进行中的会话也被判"中断"） | 只有已结束会话有意义 | 已知，勿依赖 |
| 8 | reasoning 覆盖率各臂只有 0.44–0.55 | 系统性问题，测得到修不了 | 记为观测项 |
| 9 | **PowerShell `Get-Content` 会把 UTF-8 中文显示成乱码** | 会误判"文档损坏" | 用 `read` 工具或 `-Encoding UTF8` |
| 10 | ON 臂第二轮语义层由脚本预建（非 Agent 亲写） | 起点比第一轮干净 → 结论保守方向不受影响，但要如实标注 | 花 ~¥0.9 让 Agent 自己写 |

---

## 7. 新 Agent 上手顺序（建议）

```text
1. 读本文（PROJECT_BRIEF.md）        → 知道目标、文件、工具、验收
2. 读 AGENTS.md + _SYSTEM/*.md       → 知道不可违背的规则
3. 读 TASKS/AGENT_BEHAVIOR_RULES.md  → 知道 Workspace 优先规则与例外
4. 读 HANDOVER.md                    → 知道实验现状、17 个坑、下一步
5. 读 LOGS/EXPERIMENT_RESULTS/README.md → 知道数据在哪、怎么再跑一轮
6. 跑 python scripts/run_tests.py    → 确认基线是绿的（219 通过）
7. 再动手改任何东西
```

**两条最容易犯的错**：
- 改完不跑全量测试、不更新文档（仓库规则明确要求）；
- 起付费 Agent 之前没说清"几次、多少钱、测什么"（用户明确要求过）。
