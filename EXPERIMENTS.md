# Agent 实验、调试与数据分析系统

本文件说明 `CORE/experiments/` 的目标、设计边界、数据流、统计方法和明确限制。

要回答的问题只有两个：

1. 在控制其他变量不变的情况下，**Workspace 是否降低 Agent 完成软件工程任务的成本**？
2. 如果降低了，**具体通过什么 Workspace 机制改变了 Agent 的工程行为**？

任何与这两个问题无关的功能都不在本系统范围内。

---

## 1. 数据流

```text
固定 Task Prompt
   ↓
Experiment Runner
   ↓
┌───────────────┬───────────────┐
│ Workspace OFF │ Workspace ON   │
│  Baseline     │  Treatment     │
└───────┬───────┴───────┬───────┘
        ↓               ↓
       Run             Run
        ↓               ↓
      Debugger        Debugger
        └───────┬───────┘
                ↓
           Debug Cache          （独立 SQLite：DASHBOARD/data/experiments.sqlite3）
                ↓
            Analyzer            （只读连接，禁止修改原始 Trace）
                ↓
               GUI              （#/experiments）
```

正式工程状态（Problem / Goal / Module / Implementation / Code / Relation / Event）仍然只存在于
`DASHBOARD/data/index.sqlite3`；实验与调试数据只存在于 Debug Cache。两者物理分离。

---

## 2. 模块

```text
CORE/experiments/
├── models.py       Experiment / TaskCard / AgentRun / TraceEvent / Metric / AnalysisResult
├── cache.py        Debug Cache schema、读写入口、只读 TraceReader
├── debugger.py     Debugger 与 Debug 开关（只记录事实）
├── tools.py        条件权限控制的 Agent 工具层（Workspace ON / OFF 在此生效）
├── agents.py       AgentExecutor 边界 + 内置确定性参考 Agent + 子进程 Agent
├── runner.py       Experiment Runner（受控变量、沙箱、Run 记录）
├── analyzer.py     Analyzer（第一层盲测 + Bootstrap CI；第二层机制分析）
└── service.py      应用层门面（GUI / HTTP 只调用这里）

DASHBOARD/backend/experiments.py     Console 应用服务（薄适配层）
DASHBOARD/backend/EXPERIMENTS_API.md HTTP 契约
DASHBOARD/frontend/                  实验页面（原生 HTML/CSS/JS，无框架、无 CDN）
PROJECTS/experiment_target/          端到端验收用的夹具目标项目
scripts/bootstrap_experiment_demo.py 一条命令跑通完整链路
```

---

## 3. 核心对象

| 对象 | 位置 | 说明 |
| --- | --- | --- |
| `Experiment` | models.py | experiment_id / name / description / created_at / model / model_parameters / repository / git_commit / task_set / workspace_conditions / repeat_count / status / seed |
| `TaskCard` | models.py | task_id / experiment_id / title / prompt / acceptance_criteria / repository / commit / category / difficulty / created_at（+ 夹具字段 `reference_plan`） |
| `AgentRun` | models.py | run_id / experiment_id / task_id / condition / model / attempt / seed / git_commit / prompt_hash / start_time / end_time / duration_ms / input_tokens / output_tokens / total_tokens / tool_calls / steps / success / failure_reason / changed_files / test_result / cost / model_parameters / environment / workspace_config / debug_config / trace_event_count |
| `TraceEvent` | models.py | event_id / run_id / sequence / timestamp / event_type / source / payload / duration_ms |
| `Metric` | models.py | name / value / unit / sample_size / condition / aggregation |
| `AnalysisResult` | models.py | analysis_id / experiment_id / created_at / analyzer_version / resamples / confidence_level / seed / status / verdict / verdict_label / notes / task_count / paired_task_count / pair_count / run_count / layer1 / layer2 / reproducibility / trace_fingerprint |

规格中的 `duration` 对应实现的 `duration_ms`（见 `models.RUN_FIELD_ALIASES`）。
`condition` 是结构化枚举 `baseline | workspace`，禁止用自然语言判断实验条件。

---

## 4. 实验原则与实现方式

### 4.1 Task Prompt 完全固定

- Task 保存为一张固定 Task Card，`prompt` 是实验真正发送给 Agent 的原文。
- Prompt 只描述：要完成什么、验收条件、必要约束。
- Prompt 不包含：如何使用 Workspace、该读哪些文件、采用什么实现方案。
- `TaskCard.prompt_hash`（SHA-256）在分析阶段被逐 Run 校验；Baseline 与 Workspace 的
  `prompt_hash` 不一致时 `reproducibility.prompt_identical` 判定失败。

### 4.2 Workspace ON / OFF 由权限控制，不修改 Prompt

`CORE/experiments/tools.py` 是唯一的条件权限层：

```text
condition = baseline   → available_tools() = list_files, search_files, read_file,
                                              write_file, run_command, run_tests
condition = workspace  → 上述工具 + workspace_context, workspace_request
```

- Baseline 调用 Workspace 专属工具时，工具层返回拒绝并写入一条
  `WorkspaceAccessDenied`（`source = permission`）原始事件。
- 两个条件共享同一个 Prompt、同一个仓库副本、同一套直接文件系统与命令能力。
- 默认 Gateway 会话预算也是每个 Run 独立的（`experiment:<run_id>`），不会消耗控制台会话额度。

### 4.3 唯一自变量

`verify_controlled_variables()` 会校验同一实验内所有 Run：

```text
prompt_identical / model_identical / model_parameters_identical /
git_commit_identical / environment_identical / only_workspace_varies / seed_recorded
```

任何一项失败都会在 GUI 上以「受控变量校验未通过」提示，并建议先修正再解读成本差异。

### 4.4 运行隔离

Runner 不会直接修改用户的源仓库：

```text
PROJECTS/_experiment_sandbox/<experiment_id>/<task_id>/
├── pristine/   源仓库在钉住 commit 上的冻结快照
├── work/       每次 Run 前从 pristine 恢复的工作副本（Workspace 索引的就是它）
└── scratch/    子进程 Agent 的任务包与结果文件
```

- 目标目录是 Git 仓库根目录时使用 `git archive <commit>` 冻结；否则复制工作树。
- 目标目录是更大仓库的子目录时，`git_commit` 记录「包含它的仓库」的 commit，
  并在 `environment.commit_source` 中标注，不会把整个仓库当成实验对象。
- 每个 Run 之前重新扫描并索引 `work/`，保证 Workspace 读到的是当次代码状态。

---

## 5. Debug 开关与数据分离

```text
Debug ON ：Debugger 记录完整 TraceEvent 到 Debug Cache。
Debug OFF：Agent 照常运行；Debugger 只维护计数（tool_calls / steps 等），不写任何 Trace。
```

- 默认：实验模式 `Debug = ON`，正式运行 `Debug = OFF`。
- 关闭 Debug 后，Run 记录仍然完整（含工具调用数、步数、测试结果、修改文件），
  Workspace 功能与正式 Engineering History 完全不受影响。
- Debug Cache 的写入失败不会让 Agent 停止工作。

Debug Cache 的访问边界：

- `ExperimentCache` 提供写入（Runner / Debugger / Analyzer 存储结果）；
- `TraceReader` 以 SQLite `mode=ro` + `PRAGMA query_only = ON` 打开，且不提供任何写方法；
- Analyzer 只接受 `TraceReader`，因此**物理上无法修改原始 Trace**；
- `trace_events` 与 `analysis_results` 各有 append-only 触发器，UPDATE 一律 ABORT；
- 删除实验数据只能通过 `ExperimentCache.delete_experiment()`（HTTP：`POST /{id}/delete`）。
- `AnalysisResult.trace_fingerprint` 是分析时原始 Trace 的内容指纹，可以用来证明分析前后未改变。

---

## 6. Trace 事件

| 事件 | source 示例 | 说明 |
| --- | --- | --- |
| `RunStarted` / `RunFinished` | runner | Run 边界，含条件、seed、prompt_hash |
| `ContextRequested` / `ContextReturned` | workspace-context | Workspace Context API 调用与返回（条目、reason、token） |
| `ToolCallStarted` / `ToolCallFinished` | tool | 每次工具调用，含工具名、参数形状、耗时 |
| `FileRead` | filesystem / gateway | 直接读取或经 Gateway 读取，含 token 与原因 |
| `FileChanged` | filesystem | 修改前后 Hash 与字节数 |
| `CommandIssued` / `CommandFinished` | process | 命令、退出码、stdout/stderr 尾部 |
| `TestStarted` / `TestFinished` | process | 测试命令与通过/失败 |
| `Error` | tool / process / gateway / runner | 结构化失败事实 |
| `WorkspaceAccessDenied` | permission | 实验条件拒绝了 Workspace 专属工具 |

原则：**Debugger 记录 Agent 的可观测行为，不解释行为。** 它记录「Agent 调用了 grep」，
不记录「这一步是错误的」。判断留给 Analyzer 和 Human。

---

## 7. Analyzer 第一层：盲测

对每个 Task 做 Baseline ↔ Workspace 配对：

```text
同一 Task 内按 attempt 顺序配对：第 i 次 Baseline ↔ 第 i 次 Workspace
配对数量 n = min(Baseline 次数, Workspace 次数)
```

指标：

```text
Success Rate / Input Tokens / Output Tokens / Total Tokens /
Tool Calls / Steps / Wall Time(duration_ms) / Cost
```

派生指标（按「每个成功任务」归一化，取值总和 / 成功数）：

```text
Cost per Successful Task / Tokens per Successful Task /
Steps per Successful Task / Tool Calls per Successful Task
```

每个指标输出：

```text
baseline / workspace 的 n, mean, median, stdev, variance, min, max, q1, q3, distribution
delta            = Workspace - Baseline
relative_change  = delta / Baseline
effect           = relative_change（Baseline 为 0 时退化为 delta）
lower_ci / upper_ci             配对差值的 Bootstrap 置信区间
relative_lower_ci / relative_upper_ci   相对变化的 Bootstrap 置信区间
```

- 默认 `resamples = 10000`，`confidence = 95%`，可在 GUI / API / Analyzer 配置中修改。
- 统计量可选 `mean`（默认）或 `median`。
- 使用 percentile 方法，随机源为 `random.Random(seed)`，同 seed 结果可复现。
- 不使用正态近似的配对 t 检验，也不做多重比较校正（见「限制」）。

### 7.1 成功率单独处理

分析顺序固定：**先成功率，再成本，最后每次成功成本**。

判定规则（95% CI 是否排除 0）：

| 情况 | verdict |
| --- | --- |
| 成本显著下降 + 成功率显著下降 | `efficiency_gain_with_success_regression`（标签为 `Efficiency Gain With Success Regression`，**不得称为优化**） |
| 成本显著下降 + 成功率未显著退化 | `cost_reduction` |
| 成功率显著上升 + 成本未显著上升 | `success_improvement` |
| 成本显著上升 + 成功率显著下降 | `regression` |
| 成本显著上升 | `cost_regression` |
| 置信区间均跨过 0 | `no_significant_change` |
| 没有配对样本 | `insufficient_data` |

---

## 8. Analyzer 第二层：Workspace 机制

只有在第一层发现差异之后才进行，且**不得与第一层盲测混淆**：

```text
Context Requests / Context Tokens / Context Items / Workspace Objects Retrieved /
Files Read / File Read Events / Direct vs Gateway Reads / Repeated Reads /
Search Calls / Files Changed / Tool Calls / Steps / Errors / Recovery Attempts /
Tests / Test Failures / Test Retries
```

输出：按条件聚合的均值、逐 Run 明细，以及一条「行为差异链」：

```text
context_requests → context_tokens → workspace_objects_retrieved →
files_read → search_calls → repeated_reads → tool_calls → steps →
total_tokens → duration_ms
```

机制分析只报告差值，不主张因果关系。

---

## 9. 复现

每个 Run 记录（`AgentRun` + `environment` / `workspace_config` / `debug_config`）：

```text
Experiment ID / Task ID / Condition / Model / Model Parameters / Prompt(哈希) /
Git Commit / Seed / Attempt / Executor 名称 /
Environment（platform、python 版本、workspace_root、source_repository、sandbox 路径、
             pristine 内容指纹 snapshot_hash、index 数据库路径、commit 来源） /
Workspace Configuration（workspace_enabled、project_id、Gateway 会话、可用工具列表） /
Debug Configuration（enabled、Debug Cache 路径、模式）
```

同一实验内 Baseline 与 Workspace 必须使用同一 Git Commit、同一 Task Prompt、
同一 Model、同一 Model Parameters、同一环境；Runner 在运行前校验钉住的 commit
（不一致直接拒绝运行），Analyzer 在分析后再次校验并输出 `reproducibility` 报告。

---

## 10. GUI

`#/experiments` 提供六个子页：

1. **实验列表**：Experiment / Task 数量 / Run 数量 / Trace 数量 / Status / Created / 最近结论；
   可创建实验、设为当前、删除实验数据；同时显示 Debug Cache 位置与 TODO 列表。
2. **运行实验**：实验条件控制器（Workspace `OFF` / `ON` / `BOTH`、Debug `ON` / `OFF`）、
   Repeat Count、Seed、Max Steps、真实 Agent 命令；固定 Task Card 列表（含 `prompt_hash`）
   与新建 Task Card 表单。
3. **对照概览**：结论徽章与说明、Baseline / Workspace 对照条形图（含均值、中位数、
   标准差、方差、分布、相对变化、95% CI）、派生指标、受控变量校验、分析参数与导出/删除。
4. **任务对照**：每个 Task 的 Baseline / Workspace 成功率和 Token / Tool / Time 差值；
   点击进入 Task 详情，列出该 Task 的所有 Run 与 `prompt_hash` 是否一致。
5. **Run 轨迹**：Run 列表 + 完整 Timeline，每个事件可展开查看原始 payload。
6. **机制分析**：第二层机制指标对照、逐 Run 明细与行为差异链。

---

## 11. 运行方式

```powershell
# 1. 一条命令跑通：创建实验 → 固定 Task Card → OFF/ON 各运行 N 次 → 自动分析 → 打印对照表
python scripts/bootstrap_experiment_demo.py
python scripts/bootstrap_experiment_demo.py --repeat 5 --workspace both --debug on

# 2. 打开 GUI
python -m DASHBOARD.backend --port 8765
#    浏览器：http://127.0.0.1:8765/#/experiments

# 3. 全量测试（本仓库受限 Windows 沙箱下的入口，见第 13 节）
python scripts/run_tests.py
```

接入真实 Agent（本仓库不含 LLM Provider）：

```powershell
python scripts/bootstrap_experiment_demo.py --agent-command python my_agent.py
# 或在 GUI「运行实验」中填写「真实 Agent 命令」
```

子进程 Agent 协议见 `CORE/experiments/agents.py::SubprocessAgent` 与
`DASHBOARD/backend/EXPERIMENTS_API.md`。

---

## 12. 成本优化机制（步数 / token / 时间）

实测结论：Agent 每一步都要把整段历史重新发给模型，因此

```text
总输入 ≈ 步数 × 每步平均上下文   ≈ O(步数²)
```

一次真实同题对照里，ON 组比 OFF 组多走 117 步（其中 107 步是逐文件登记），
多出的成本里 89% 来自"多背历史"的缓存读取。据此实现的机制：

| 机制 | 位置 | 解决什么 |
| --- | --- | --- |
| **增量刷新** `refresh_paths` | `CORE/index/service.py` | 登记一个文件不再全项目重扫；代价 O(路径数) |
| **批量登记** `record_file_changes` | `CORE/kernel/dispatcher.py` + `workspace_record_changes` 工具 | 一次命令登记一批文件，只做一次增量刷新 |
| **增量代码索引** `index_code_paths` | `CORE/index/service.py` | 只重建被改文件 + 反向依赖它的文件；与全量结果对拍一致 |
| **读内容整形** | `CORE/context/shaping.py` | 默认只给「结构 + 规模 + 指纹 + 指针」，正文按行取 |
| **会话工作集** | `CORE/experiments/tools.py` | 同一份内容只投喂一次；变了只回行级 diff |
| **复合命令** `declare_module` | `CORE/kernel/dispatcher.py` | 一次原子提交「模块 + 实现绑定 + 关系」 |
| **工程结构关系形状** | `CORE/semantic/service.py` | 新增 `(module, depends_on, module)`、`(module, shares_data_with, module)` |
| **换行归一化** | `CORE/index/service.py` | Gateway 读与直接读给出相同的行号与字符数 |

配套的实验口径（用于验收这些优化）：

```text
步数 / 每步平均上下文 / 缓存读取 token / 未命中输入 / 输出 token /
工具耗时 vs 模型耗时 / 每成功任务归一化
```

红线：**成功率不能降**。任何优化都要跑 `BOTH × N` 复测，质量一掉就回退。

### 12.1 明确不做：有损上下文压缩（第一版）

压缩不一定省钱，原因有三：

1. 压缩本身要调模型（输出 token 最贵）；
2. 压缩改写了历史 → **prompt cache 前缀失效**（命中 ¥0.02/M vs 未命中 ¥1/M，差 50 倍）；
3. 丢信息会导致返工，步数上升，平方效应又回来。

所以先做"无损那一半"——**内容根本不进上下文，只给指针**（需要时按行取回）。
这从源头避免了"需要压缩"，也顺带不破坏缓存。

真正的有损压缩（把老对话压成摘要）留给后续；届时必须满足：

- 有损压缩要**留痕**（压掉了什么、保留了什么可审计）；
- 压缩前后都要跑同一套验收，质量一掉就调小强度；
- 压缩强度作为实验参数测量净收益，而不是无脑启用。

## 13. 明确限制与 TODO

以下内容**没有实现**，不得当成已完成：

- **没有 LLM Provider。** 内置 `reference-replay-agent` 是确定性参考夹具：它重放 Task Card
  上的 `reference_plan`（实验夹具字段，不属于 Prompt，也永远不会发送给 Agent）。
  它产生的任何数字**不能**作为「Workspace 降低真实 LLM 成本」的结论，只能用于验证
  `Run → Trace → Cache → Analyze → GUI` 全链路。GUI 对此有明确提示。
- **子进程 Agent 的工具权限没有 OS 级强制。** 目前只通过环境变量
  `WORKSPACE_ENABLED` 与任务包声明条件；拥有本机文件/网络权限的进程理论上仍可绕过。
  与 `SECURITY_BOUNDARY.md` 一致：应用层 Gateway 不是 OS 沙箱，真正强制需要独立
  OS 用户 / 沙箱 / MCP 工具限制。
- **没有后台任务与进度推送。** `Run Experiment` 是同步 HTTP 调用，长时实验会占用请求。
- **单机、单进程。** 没有 Docker、集群、分布式实验调度。
- **统计只做 Bootstrap 置信区间。** 不做多重比较校正、不做功效分析；`n` 很小时
  置信区间会退化为单点（例如所有配对差值相同），此时区间宽度为 0 是正确但无信息量的结果。
- **确定性夹具会让重复次数失去方差意义。** 同条件下 `reference-replay-agent` 每次运行
  结果完全相同，因此 `repeat_count > 1` 不会增加方差，Bootstrap CI 必然退化为单点。
  这不是统计实现问题，而是「参考 Agent 是重放器」的直接后果；要得到有信息量的区间，
  必须接入真实 Agent（`agent_command`）。
- **Token 与 Cost 是确定性代理。** 没有 LLM Provider 时，Token 由与 ContextEngine
  相同的长度启发式估算；Cost 只在 `model_parameters` 配置了
  `input_price_per_mtok` / `output_price_per_mtok` 时才非零。两者都应只按「相对变化」解释。
- **没有自动结论生成。** Analyzer 只输出结构化指标、区间与固定规则的 verdict，
  不生成自然语言研究结论，也不判断 Workspace「是否正确」。

---

## 14. 测试环境注意

`python -m unittest discover -s tests` 在受限 Windows 沙箱下会失败，原因与项目代码无关：
CPython 3.13 在 Windows 上让 `os.mkdir(path, 0o700)` / `tempfile.mkdtemp()` 写入「仅所有者」
的 DACL，而沙箱进程以受限令牌运行，导致新建的临时目录连子目录都不能创建。

- `tests/__init__.py` 提供兼容层：在 Windows 上把 `tempfile.mkdtemp` 换成不传 0o700 的实现。
- `scripts/run_tests.py` 先导入 `tests` 包安装兼容层，再以 `top_level_dir=仓库根` 发现测试。
  `unittest discover -s tests` 不会导入 `tests` 包，所以包内兼容层对它无效。
- 兼容层只影响测试进程，不进入任何生产代码路径。

---

## 15. 测试覆盖

```text
tests/test_experiments.py         对象校验、Debug Cache CRUD、append-only 触发器、
                                  只读 TraceReader、Debugger ON/OFF、工具权限与 Trace 事实、
                                  读文件三种模式、会话工作集、Workspace 写工具
tests/test_experiment_runner.py    A/B 端到端、沙箱隔离、Debug OFF、复现校验、
                                  commit 钉住、子进程 Agent、参考 Agent 失败语义
tests/test_experiment_analyzer.py 分位数、描述统计、配对 Bootstrap、结论判定、
                                  派生指标、机制指标、Trace 不可变、受控变量校验
tests/test_experiment_api.py      HTTP 契约、错误码、Debug Cache 与 Index 分离、
                                  静态资源中的实验页面
tests/test_index_incremental.py   增量刷新、增量代码索引与全量对拍、批量登记
tests/test_kernel_composite.py    declare_module 复合命令的原子性与参数校验
tests/test_read_shaping.py        摘要整形、Gateway 行范围读取、按需取回原文
```
