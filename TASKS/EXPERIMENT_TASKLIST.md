# 任务清单：把 token / 耗时效应的实验做成可跑

> 设计依据：[`EXPERIMENT_DESIGN_TOKEN_TIME.md`](EXPERIMENT_DESIGN_TOKEN_TIME.md)（预注册，待批准）。
> 本清单只列**要动手做的事**，不重复设计理由。
> 标记：`[ ]` 未做 / `[B]` 被决策阻塞 / `¥` 花钱（被测 Agent），`0` 不花钱。

---

## 阶段 0：决策（阻塞项，2 分钟）

- `[B]` **D1 处理口径**：产品口径（可用+必须同步）／可用性口径／两者都做。
- `[B]` **D2 夹具**：复用 LibFlow／AI_WORKSPACE 自身／先 LibFlow 再换。
- `[B]` **D3 预算上限**：¥5 探路／¥11 只做 E1／¥25 含 E3。
- `[B]` **D4 是否先做阶段 1**：不做的后果是数据不可复算、实验与代码版本对不上。

阶段 1、2 里除标注 `[B]` 的项，其余与 D1–D3 无关，可以先做。

---

## 阶段 1：前置修复（0，约 15 分钟）

### 1.1 提交代码（不提交垃圾）

- `[ ]` 在 `.gitignore` 追加：`DASHBOARD/data/index.sqlite3`、`PROJECTS/course_ir/`、
  `pentagon_review/`、`UML/`、根目录 `*.png`。
  当前 658 MB untracked 里，`course_ir` 379 MB 是一整个 Python 发行环境（.dll/.pyd/.onnx），
  `index.sqlite3` 218 MB 是本地状态。
- `[ ]` 只 `git add` 代码/文档/测试：`CORE/kernel`、`CORE/experiments`、`CORE/semantic`、
  `CORE/agent_bridge`、`CORE/context/shaping.py`、`CORE/common/logging.py`、`DASHBOARD/backend/*.py`、
  `DASHBOARD/frontend/*`（3 个文件）、`scripts/`、`tests/` 新增 19 个、根目录 md、
  `TASKS/`（除 `TASKS/*.json`，已被 ignore）。
- `[ ]` 单独决定 `LOGS/EXPERIMENT_RESULTS/`：`raw/` 是 12 MB 多帧 zstd 会话轨迹（不可再生），
  建议保留；`bundles/` 必须保留（还原各臂代码的唯一手段）。
- `[ ]` 提交前核验：`git status` 里不再出现 >5 MB 的新文件；`PROJECTS/_experiment_sandbox/` 仍被 ignore。
- 验收：`git ls-files | wc -l` 增加约 60–80；`git status --short` 只剩被有意 ignore 的项；
  **不删除、不移动 `PROJECTS/_experiment_sandbox/libflow-ab/`**（HANDOVER 明令别动）。

### 1.2 修测量脚本

- `[ ]` `TASKS/EXPERIMENT_TOOLKIT/measure.py`：脚本入口 `sys.stdout.reconfigure(encoding="utf-8")`。
  现状：本机 GBK 控制台下 `¥` 字符直接 `UnicodeEncodeError`。
- `[ ]` `measure.py` 增加 `--json <out>`：把单次 Run 的全套指标写成一条 JSON
  （steps / cache_read / cache_write / uncached / output / prefix_per_step / llm_ms / tool_ms /
  ttft_ms / cost_cny / 会话 id / 起止时间）。原因：会话回收后无法复算。
- `[ ]` 校验：拿今天探针会话 `9b58e7ae` 与主会话 `414137a9` 各跑一次，数值与已知一致
  （探针 1 步 / ¥0.003；主会话 65 步 / ¥0.344）。

### 1.3 修语义层审计脚本

- `[ ]` `TASKS/EXPERIMENT_TOOLKIT/grade_semantics.py` 三处写死：
  `ROOT = BASE.parents[2]`（越级到 `deepseek-harness`，应为 `parents[1]`）；
  `ARM = BASE/"on"/"libflow"`；`PROJECT_ID = "P-000015"`。
  改成向上搜索工作区根（`envctl.py` 已有实现可抄）+ `--arm` / `--project-id` 参数。
- `[ ]` 让它第一次跑出结果：`LOGS/EXPERIMENT_RESULTS/grade_semantics.json`。
- 验收：进程退出码 0，JSON 四个检查段（登记新鲜度 / 模块覆盖 / 描述一致性 / 关系一致性）齐全。

### 1.4 清数据残留（不影响实验，但会污染项目列表）

- `[ ]` 3 个"孤儿" implementation（`I-000001/2/3`）：**不是孤儿**——`project_id` 都是 `P-000001`，
  文件 `F-000014/16/17` 均 active，`M-000001/M-000002` 有 active `realized_by` 边。
  缺的只是 `semantic_project_objects` 三行（旧代码写入遗漏，当前代码会写）。
  用途：补 3 行链接，并把 `PROJECT_BRIEF.md` / `HANDOVER.md` 里"3 个孤儿"改成"写入遗漏，已补"。
- `[ ]` `P-000016`（今天演示的 `experiment:EXP-demo-pricing:T001`）注销。`P-000015` 保留
  （指向第二轮 ON 臂产物）。
- 验收：`/api/console/projects` 只剩 11 项（10 个真实 + P-000015）。

### 1.5 文档数字对齐

- `[ ]` `PROJECT.md:34` 写"219 个用例，218 通过"→ 实测 **244 / 243 通过 / 1 跳过**。
- `[ ]` `README.md:19` 写"204 个用例"→ 同上。
- `[ ]` `PROJECT_BRIEF.md` §5 的现状数字（测试数、项目数、触发器数）同步。

---

## 阶段 2：实验装置（0，约 30 分钟）

### 2.1 隔离环境（新，针对已发现的偏差源）

- `[ ]` 建**工作区之外**的实验根：`C:\dsh-lab\e1\`。
  原因：过去夹具放在 `PROJECTS/_experiment_sandbox/` 下，向上会读到仓库 `AGENTS.md`
  （含"Workspace 优先"），两臂系统提示被污染。**存疑**（未验证上一轮是否中招），E1 直接隔离。
- `[ ]` 验证隔离：在夹具目录跑一次"我向上能读到哪些 AGENTS.md"，确认只剩 `~/.dsh/AGENTS.md`。

### 2.2 夹具与代码起点

- `[ ]` `git clone LOGS/EXPERIMENT_RESULTS/bundles/arm-on.bundle C:\dsh-lab\e1\base`
  （内含起点 commit `93dee52`）。
- `[ ]` 从 `93dee52` 建两条分支：`e1/off`、`e1/on`；两臂工作副本各一份。
- `[ ]` 核验逐字节相同：commit + 树哈希（历史值 `8A514E9820EF4AAC`）+ `pytest` 用例数。
  不一致就停，不跑。

### 2.3 提示词与运行说明

- `[ ]` 从 `TASKS/EXPERIMENT_PROMPTS/LIBFLOW_MAINTENANCE.md` 取任务卡（唯一一份，两臂共享）。
- `[ ]` 由**生成脚本**产出两份运行说明（不是手抄）：
  `LIBFLOW_E1_OFF.md` / `LIBFLOW_E1_ON.md`。
  强制约束：除「工作目录 / 分支名 / Workspace 段」三处外**逐字节相同**。
  脚本自检：`diff` 只允许出现那三处差异，且 hash 记录进结果文件。
- `[ ]` 对齐义务：OFF 臂不得有"额外劳动"，ON 臂也不得加"自查/汇报"之类没有成本对应物的要求
  （历史坑 #10：把"可用性 + 额外劳动"当成了一个处理）。
- `[ ]` 明确写进运行说明：禁子代理、禁联网、禁读夹具外的文件；交付与验收标准两臂一致。

### 2.4 Workspace 侧装置（只在 D1=产品口径时需要）

- `[ ]` 在 `C:\dsh-lab\e1\on` 上注册项目、扫描、代码索引。
- `[ ]` 语义层由**中立 owner** 建立（避免上一轮 5 步 `change_ownership` 的装置偏差）：
  3 goals + 11 modules + `derive_module_relations` 派生边。
- `[ ]` `envctl.py snapshot` 冻结「代码 + DB」双指纹，作为每对之间的重置基线。
- `[ ]` 写 `reset_e1.py`：代码 `git reset --hard 93dee52` + 清工作区未跟踪物 +
  `envctl reset`（DB 还原）；每对 Run 前跑一次，跑完打印指纹核验结果。

### 2.5 质量探针

- `[ ]` 修 `grade_fix.py` 的相对路径写死（历史坑 #13：拷到别的目录就静默失败）。
- `[ ]` 在 `C:\dsh-lab\e1\` 下跑通两臂各一次探针，确认 14 项功能检查可用。
- `[ ]` 探针只依赖规格钉死的接口；字段名先探测再断言（历史坑 #8）。

### 2.6 结果落盘与预注册冻结

- `[ ]` 建 `LOGS/EXPERIMENT_RESULTS/E1/`：`runs.jsonl`（每次 Run 一行）、`design.sha256`、
  `addenda/`（两份运行说明原件）、`env.json`（commit、树哈希、DB 指纹、价格口径）。
- `[ ]` 冻结预注册：把 `EXPERIMENT_DESIGN_TOKEN_TIME.md` 的 sha256 写进 `design.sha256`。
  跑完后用它证明口径没被事后改过。

---

## 阶段 3：试跑 1 对（¥1.2，约 20 分钟）

- `[ ]` 跑 OFF → ON 各 1 次（不入主数据）。
- `[ ]` 检查测量链：会话 id 拿到没有？`measure.py --json` 数字齐不齐？`trace_report.py` 能解帧吗？
- `[ ]` 检查装置：重置脚本有效吗（第二对起点是否真的回到 `93dee52`）？探针能判质量吗？
- `[ ]` 检查泄漏：扫 OFF 臂会话日志有没有访问 `127.0.0.1:8765`（若有，先修装置再正式跑）。
- 门禁：以上 4 项全过才进阶段 4；不过就改装置，不动预注册（只改装置细节）。

---

## 阶段 4：正式跑 6 对（¥7.2 + 30% 预留 ≈ ¥9.4）

- `[ ]` 顺序按 ABBA 随机化：`OFF→ON / ON→OFF / OFF→ON / ON→OFF / OFF→ON / ON→OFF`。
- `[ ]` 每对之间：`reset_e1.py` 重置 + 指纹核验 + 记录。
- `[ ]` 每次 Run 后立刻：`measure.py --json` → `runs.jsonl`；`trace_report.py` → trace JSON。
- `[ ]` 每次 Run 后跑质量探针，结果写同一行。
- `[ ]` 失败照实记（崩溃/超时/未提交都算失败 Run），**不补跑失败项**。
- `[ ]` 不看中间结果决定是否继续（n=6 写死，避免可选停止偏倚）。

---

## 阶段 5：分析与归档（¥0，约 30 分钟）

- `[ ]` 写 `TASKS/EXPERIMENT_TOOLKIT/stats_e1.py`，严格按预注册实现：
  对数配对差 → 百分位 Bootstrap（10000 次，seed 20260101）→ 主指标 `T_billed`；
  次级 `T_llm` / `T_tool` 用 Holm 校正；其余只描述不推断。
- `[ ]` 先判质量红线：ON 探针通过数不得低于 OFF；低于则成本结论作废。
- `[ ]` 按 §5 决策规则出结论：降低 / 增加 / 不可识别 / 红线告警。
- `[ ]` 写 `LOGS/EXPERIMENT_RESULTS/E1_RESULT.md`：效应 + 区间 + 每对原始数 + 机制分解
  （Workspace 调用数、重复读、失败重试）+ 已知限制 + `design.sha256` 校验。
- `[ ]` 归档两臂 `git bundle` 到 `LOGS/EXPERIMENT_RESULTS/bundles/`。

---

## 阶段 6：回写（¥0）

- `[ ]` 更新 `PROJECT.md` 的"当前明确限制"与"实验目标"段：写进新结论与它的区间。
- `[ ]` 更新 `LOGS/EXPERIMENT_RESULTS/README.md` 的轮次表（夹具、成本、结果文件）。
- `[ ]` 若结论与历史 1.7–2.2× 区间一致，在 `HANDOVER.md` §5 标注"已由 n=6 配对确认"；
  若不一致，写清差异来源。
- `[ ]` 所有改动走 `record_file_changes` 批量登记。

---

## 依赖图与关键路径

```text
D1–D4 决策
   └→ 阶段1（提交/修脚本/清数据）  ← 1.3 依赖 1.1 的 git 状态可追溯
        └→ 阶段2（隔离/夹具/提示词/重置/探针/冻结）
             └→ 阶段3 试跑（门禁）
                  └→ 阶段4 正式跑 6 对
                       └→ 阶段5 分析归档
                            └→ 阶段6 回写
```

**关键路径上的两个硬依赖**：阶段 1.1（不提交，实验与代码版本对不上）与阶段 2.1（不隔离，
两臂系统提示可能相同地被污染，或不同地被污染）。

**可并行**：1.2 / 1.3 / 1.4 / 1.5 互不依赖，可一起做。

---

## 合计

| 项 | 成本 | 时间 |
|---|---|---|
| 阶段 1 前置修复 | 0 | ≈15 分钟 |
| 阶段 2 装置 | 0 | ≈30 分钟 |
| 阶段 3 试跑 | ¥1.2 | ≈20 分钟 |
| 阶段 4 正式跑 | ¥9.4（含预留） | ≈60–90 分钟 |
| 阶段 5–6 分析与回写 | 0 | ≈45 分钟 |
| **合计** | **≈¥10.6** | **≈3 小时** |
