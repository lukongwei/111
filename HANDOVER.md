# 交接文档 —— Workspace 成本对照实验

> 写于 2026-10-04。前任 Agent 的完整上下文不可继承，这份文档是我能给的**全部**。
> 读完这份 + `LOGS/EXPERIMENT_RESULTS/` 两个结果文件，你就能接手。

---

## 0. 一句话现状

**第二轮 LibFlow 维护对照已跑完，两臂都已评分、都已提交、都已归档。** 没有 Agent 在跑。

```text
bare-r2（无 Workspace）96 步 / ¥0.453 / 14/14 / 提交 f73a21f
on-r2 （有 Workspace）164 步 / ¥0.787 / 14/14 / 提交 d980402 / 同步 18-18 全新鲜 → 该格有效
比值 1.71×（步数）  1.74×（成本）  质量持平
```

**第一轮并排**：ON/bare = 2.21×（步数）、2.15×（成本）。
**同配置真重复的噪声**：步数 +25%、成本 +7%（第一轮 `fix-bare` 77 → 本轮 `bare-r2` 96）。

完整分析见 `LOGS/EXPERIMENT_RESULTS/LIBFLOW_ROUND2_RESULT.md`。

**你要做的第一件事：决定下一步**（见 §9）。环境是干净的，没有进程在跑。

---

## 1. 要回答的问题

> **在控制其他变量的情况下，Workspace 是否降低 Agent 完成软件工程任务的成本？**

拆成两段：构建阶段（从零做项目，ON 臂边做边写语义层）+ 维护阶段（换 fresh Agent 加新功能，ON 臂继承语义层并同步）。

---

## 2. 别动的东西（动了就污染实验）

| 东西 | 现状 | 为什么不能动 |
|---|---|---|
| `PROJECTS/_experiment_sandbox/libflow-ab/on/libflow` | HEAD `d980402`，干净 | 第二轮 ON 臂的产物，已评分已归档 |
| `PROJECTS/_experiment_sandbox/libflow-ab/on-bare/libflow` | HEAD `f73a21f`，干净 | 第二轮对照臂产物 |
| Workspace API 端口 **8801** | 我起的后台任务 `pwsh-713`（可能随会话结束而死） | 下一轮 ON 臂要用；重启命令见 §6。**它死掉不影响任何已完成的实验**，只影响新的 ON 臂运行 |
| Workspace 项目 `P-000015` | 11 个模块 + 43 条派生依赖边，由 ON 臂自己维护过 | 是第二轮 ON 臂的产物。下一轮若从同一 commit 重跑，应先用 `envctl reset` 把 DB 也还原 |

---

## 3. 目录与关键路径

```text
PROJECTS/_experiment_sandbox/libflow-ab/
  spec/MAINTENANCE.md          维护需求卡（续借 R8），两臂共享同一份
  ADDENDUM_FIX_ON.md           ON 臂运行说明（要求使用并维护 Workspace）
  ADDENDUM_FIX_BARE.md         对照臂运行说明（要求不用 Workspace）
  on/libflow/                  ON 臂：分支 maintenance/workspace，起点 93dee52
  on-bare/libflow/             对照臂：分支 maintenance/bare，起点 93dee52
  rebuild_on_workspace.py      我用来重建 ON 臂语义层的脚本（3 目标 + 11 模块 + 派生边）
  grade_fix.py                 独立功能探针（放在这里相对路径才对）
  trace_round2.json            第二轮过程归因

TASKS/EXPERIMENT_PROMPTS/      全部提示词（第一轮逐字节保存）+ INDEX.md
TASKS/EXPERIMENT_TOOLKIT/      全部工具 + README.md（工具用法与坑）
LOGS/EXPERIMENT_RESULTS/       两轮结果文档 + 评分 JSON + git bundle + raw 归档
DASHBOARD/data/index.sqlite3   Workspace 全部状态（唯一数据库）
```

**两臂代码必须逐字节相同**：起点 commit `93dee52`，树哈希 `8A514E9820EF4AAC`，各 152 测试。启动前核验过。

---

## 4. 两轮结果（截至交接）

**第一轮**（会话：`2969a81a` build-off / `6819c3ff` build-on / `84c6d4cd` fix-off / `a75bc6f0` fix-bare / `1a2acc0c` fix-on）：

| 臂 | Workspace | 步数 | 成本 | 质量 |
|---|---|---|---|---|
| fix-bare | 无 | 77 | ¥0.422 | 14/14 |
| fix-off | 无 | 150 | ¥0.702 | 14/14 |
| fix-on | 有 | 170 | ¥0.909 | 14/14 |

**第二轮**（`569acb64` bare-r2 / `639dd9ff` on-r2）：

| 臂 | Workspace | 步数 | 成本 | 质量 | 工具失败 | WS 调用 | 代码读取 |
|---|---|---|---|---|---|---|---|
| bare-r2 | 无 | **96** | **¥0.453** | **14/14** | 5 | 0 | read 34 |
| on-r2 | 有 | **164** | **¥0.787** | **14/14** | 4 | **22**（读14/写8） | read 35 |
| **比值** | | **1.71×** | **1.74×** | 持平 | | | **1.03×** |

**`bare-r2` 是第一轮 `fix-bare` 的真重复**（同 commit、同分支、同提示词逐字节、不碰 Workspace，
所以 Workspace 侧的工具改动对它无影响）。**ON 臂同步完成（18/18 新鲜）→ 该格有效。**

**关键观察**：ON 臂读了 35 次代码 vs 对照臂 34 次——**Workspace 没有替代读代码**，
那 22 次 Workspace 调用是**额外**的。同步（登记 + 更新模块 + 补绑定 + 派生边）也是纯开销。

---

## 5. 目前唯一可信的定量结论

> **2026-12-06 更新**：本节已被 E1 复核。E1 用 3 对配对（干净装置、免过户、批量登记、
> 语义层预建但起点相同）测到 **1.54×（95% CI 1.34–1.76）**，质量 14/14 持平。
> 方向与下面的 1.7–2.2× 一致，幅度略小，差值可由"去过户 + 批量登记 + 说明更明确"解释。
> 详见 [`LOGS/EXPERIMENT_RESULTS/E1_RESULT.md`](LOGS/EXPERIMENT_RESULTS/E1_RESULT.md)。
> 下面这段保留为历史记录。

```text
同配置真重复的波动：步数 +25%（77 → 96），成本 +7%（¥0.422 → ¥0.453）
```

**这条纠正了我犯过的最大错误**：我曾拿 `fix-bare` 的 77 步和 `fix-off` 的 150 步比，
说"同样处理差 95%、结论完全不可识别"。但那两次**用的不是同一份代码**
（ON 臂建的代码 vs OFF 臂建的代码），那 95% 里大部分是**代码库差异**，不是运行波动。

**修正后的判断（两轮数据齐了）**：
- 真实噪声带宽约 **±25%**（步数）、**±7%**（成本）
- 第一轮 ON/bare = **2.21× / 2.15×**，第二轮 = **1.71× / 1.74×**
- 两轮比值都**远高于**噪声带宽 → **"有 Workspace 明显更费"这个方向已经站得住**
- 但两轮比值差 30%（2.21 vs 1.71）→ **幅度还不能给稳定系数**
- 质量四格全 14/14 → **这个夹具上 Workspace 没有可测的质量收益**

---

## 6. 常用命令

```bash
# 起 Workspace API（ON 臂必须依赖它）
python -m DASHBOARD.backend --port 8801

# 用量与成本（会话 id 前缀即可）
python TASKS/EXPERIMENT_TOOLKIT/measure.py <session-id> [<session-id> ...]

# 过程归因（解压 + 归因 + 固定指标集）
python TASKS/EXPERIMENT_TOOLKIT/tools/trace_report.py \
  --arm "bare-r2=569acb64-1821-4176-b915-324f992fb5e5" --out out.json

# 独立功能评分（必须放在 libflow-ab/ 下跑，它写死了相对布局）
python PROJECTS/_experiment_sandbox/libflow-ab/grade_fix.py bare

# 环境快照 / 校验 / 重置（做重复实验的前提）
python TASKS/EXPERIMENT_TOOLKIT/tools/envctl.py snapshot --arm <臂目录> --out <快照目录>
python TASKS/EXPERIMENT_TOOLKIT/tools/envctl.py verify  --arm <臂目录> --from <快照目录>
python TASKS/EXPERIMENT_TOOLKIT/tools/envctl.py reset   --arm <臂目录> --from <快照目录> --force

# 从 bundle 还原任意一臂的代码
git clone LOGS/EXPERIMENT_RESULTS/bundles/arm-on.bundle <目录>

# Workspace 全量测试（改完 Workspace 代码后必跑）
python scripts/run_tests.py
```

---

## 7. 我踩过的坑（**最高价值的一节，别重犯**）

### 7.1 数据与度量

1. **读错数据源**：`~/.dsh/storages/session_projcache/*.json` 只有 30 KB，是**投影缓存**，
   没有工具调用明细。完整轨迹在 `~/.dsh/sessions/<工作区>/<会话id>/session.v4.jsonl.zstd`（几百 KB ~ 5 MB）。
   因为读错地方，我一度断言"拿不到工具调用明细"。
2. **那个 zstd 是逐条追加写的多帧**，一次解不开，必须逐帧解；一帧里可能有多条记录。
3. **`workspace_commands.created_at` 是 UTC**。用本地时间过滤会得出"维护阶段 0 条命令"，
   我据此**误判 ON 臂没有维护 Workspace**（它其实完整同步了）。
4. **`impact` 的方向**：它回答"**谁依赖我**"（反向依赖闭包）。拿"我依赖谁"（正向导入）
   当 ground truth 会把 90% 精度算成"噪声"。正确口径下召回 98%、精度 90%。
5. **n=1 + 把代码库差异当噪声**（见 §5，最严重的错误）。
6. **`trace_report.py` 的 `interrupted` 判定不可靠**：进行中的会话（没有 `turn/end`）也会被判"中断"。
   只有已结束的会话才有意义。`reasoning_coverage`（各臂 0.44–0.55）是系统性缺口，测得到、修不了。
7. **工具失败数与步数强相关**：`fix-bare` 0 次失败/77 步，`fix-off` 11 次/150 步，
   `bare-r2` 5 次/96 步。效率差异里有一部分是"一次做对 vs 反复试错"。

### 7.2 评分器

8. **别把命名/格式差异当实现失败**：日期字段可能是 `date` 也可能是带时间的 ISO 串；
   实现者起的字段名也可能不同。评分器要么只依赖规格规定死的接口，要么先探测。
9. **造数据别污染后续检查**：我为造"逾期"把 `due_at` 改到 2000 年，结果后面的
   "导出导入往返"因记录自相矛盾而正确失败，我误判成实现 bug。

### 7.3 实验设计

10. **提示词义务必须对齐**：ON 臂被要求 3 目标 + 逐模块语义 + 强制同步 + 自查，
    OFF 只有一句"别用 Workspace"，那测的是"可用性 + 额外劳动"，不是"可用性"。
11. **重复实验前必须 `envctl reset`**：只把代码 reset 回同一 commit 不够，
    Workspace 的语义层/事件表会继续累积，第二次的起点已经不同。
12. **ON 臂语义层不能由我预建**（我这次恰恰这么做了，见 §8）。

### 7.4 工程实现

13. **工具拷到别的目录后相对路径会失效**：`envctl.py` 原来写 `parents[4]`，
    拷到 `TASKS/EXPERIMENT_TOOLKIT/tools/` 后根目录越过了工作区，**快照静默失败**
    （我还用 Select-String 把错误过滤掉了）。现已改成**向上搜索工作区根**。
14. **`envctl` 的数据库指纹不能比字节**：SQLite 的 backup 副本与 WAL 活动文件页布局天然不同。
    已改成 `iterdump()` 逻辑指纹。另外：两边都是 `None` 时会**假通过**，已修成必须非空。
15. **Workspace 把整个历史/审计层做成了 append-only**（24 个触发器，连 UPDATE 都 ABORT）。
    要删数据必须**临时摘掉触发器**，删完装回。我用同一份 saved 列表做自查，
    结果 **4 个触发器漏装、自查还通过了**，语义层保护静默失效。
    **教训：还原必须对权威 schema（`CORE/index/database.py` 的 `SCHEMA`）核对，不能拿自己的 saved 列表核对。**
16. **空表上的保护探针会误报**：`DELETE ... WHERE id=(SELECT ... LIMIT 1)` 在空表上匹配 0 行、
    不触发触发器，看起来像"保护失效"。验法是先插一行再试、然后回滚。
17. **删数据的外键顺序**：`symbols.file_id → files.file_id`，symbols 必须先删；
    同理 modules 先于 goals、change_log 先于 decision_log。事务会回滚，但你会白跑一次。

---

## 8. 未完成 / 已知问题

| 问题 | 影响 | 建议 |
|---|---|---|
| **on-r2 尚未评分** | 这一格还没定性 | 等它结束 → `grade_fix.py on`；**同步完成度决定该格是否有效** |
| **on-r2 的语义层是我用脚本装的**（3 目标 + 11 模块 + 42 条机器派生边），不是 Agent 亲手写的 | 它拿到的起点比第一轮更干净 → 若表现更好，不能全归功于机制 | 要么在结论里明写，要么花钱让 Agent 自己写（构建轮 ~¥0.9） |
| `grade_semantics.py` **从未成功运行过**，其 JSON 不存在 | 语义层审计只有 `audit_impact.json` 一份 | 要用先修它的路径 |
| 数据库里有 **3 个孤儿 `semantic_implementations`**（不在任何项目下） | 清理残留，无功能影响 | 用 `purge_experiment_projects.py` 的思路清掉 |
| toolkit 里的 `grade_*` / `review_pack` / `measure_impact_*` **相对路径写死在旧沙盒布局** | 直接跑会找不到臂 | 用之前拷回 `libflow-ab/` 下跑，或改造为向上搜索根 |
| `trace_report.py` 的 `DEFAULT_ARMS` 仍指向已删除的会话 id | 不带 `--arm` 会报错 | 每次显式传 `--arm` |

---

## 9. 下一步（按性价比排序）

| 序 | 做什么 | 成本 | 为什么 |
|---|---|---|---|
| 1 | **每格再补 1 次真重复**（`envctl reset` 后原样重跑 bare 与 on 各 1 次） | 各 ~¥0.45 | 现在每格 2 个点（77/96、170/164）；3 个点才能给稳定系数 |
| 2 | **让 Agent 自己写语义层**（先跑构建轮），再跑维护轮 | ~¥0.9 + ¥0.45 | 消除 §8 那个偏差，才能说"这是长期维护的真实起点" |
| 3 | 故意写错语义层跑一臂（sabotage） | ~¥0.45 | 判断语义层承不承重：质量崩=保真度是硬约束 |
| 4 | 换更大夹具 / 连续多轮维护 | 待估 | 已测出：单轮 + 2.6k 行下 Workspace 无质量收益、成本 1.7–2.2× |

**已经可以下的结论**（不必再等）：在这个夹具、这个任务、单轮条件下，
**Workspace 让维护成本涨到 1.7–2.2 倍，且没有带来可测的质量提升**。
要问"它到底在什么条件下划算"，只能往"更大 / 更多轮"走，而不是在这个夹具上继续加次数。

---

## 10. 花钱纪律（前任反复踩的）

- **没有用户明确下令，不许起付费 Agent**。跑之前把"几次、多少钱、测什么"说清楚。
- 一次运行只改一个变量。要把"是否有 Workspace"和"要不要写语义"分开测，不要捆一起。
- 评分用独立探针，**不采信 Agent 自述**；质量没提高时，成本差异就是唯一可比项。
- 累计花费（**仅实验 Agent 会话**）：第一轮 ¥3.614 + 第二轮 ¥1.240（bare ¥0.453 + on ¥0.787）= **约 ¥4.85**。
  （`measure.py` 不带参数会把当前主会话与用户自己的工作会话也算进去，那个数字不是实验花费。）

---

## 11. Workspace 侧代码状态（与实验区分开）

我在交接前修完了 5 个代码级缺陷 + 补了基础设施，**219 项测试全绿**：

```text
#9  同名模块默认复用（重复模块曾让 impact 召回 100%→75%）
#10 record_file_changes 回报 unbound_files（未绑定到任何模块的文件）
#11 派生边可退休（append-only 表用 supersedes_relation_id 追加替代行）
#12 transfer_project_ownership（一条命令移交全部所有权，实测 ON 臂这次就用了它）
#13 calls 边按导入绑定解析（不变量已验证：跨文件但未导入的 calls 边 = 0）

新增工具：envctl.py（快照/重置）、trace_report.py（一键过程报告）、
         purge_experiment_projects.py（清项目登记）、review_pack.py + REVIEW_RUBRIC.md
```

**注意**：`#11` 的严重度我后来下调了——`depends_on` 全仓库只有 1 处读取，
`impact` 根本不读它，所以陈旧边从未污染过 impact（污染的是给人看的模块图）。

还没做的（用户明确说"先改全，不要复测"）：`measure_impact_truth.py` 的复测、
`#10`/`#12` 之外新命令的用户文档同步。
