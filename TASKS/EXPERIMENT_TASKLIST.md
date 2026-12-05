# 任务清单：把 token / 耗时效应的实验做成可跑

> 设计依据：[`EXPERIMENT_DESIGN_TOKEN_TIME.md`](EXPERIMENT_DESIGN_TOKEN_TIME.md)（预注册，待批准）。
> 本清单只列**要动手做的事**，不重复设计理由。
> 标记：`[ ]` 未做 / `[B]` 被决策阻塞 / `¥` 花钱（被测 Agent），`0` 不花钱。

---

## 进度（2026-12-05 更新）

**阶段 1 已完成**（提交 `740a7bf`、`fd7544d`）：

- 1.1 提交：235 个文件、+66944 行；`.gitignore` 已排除本地索引库（218 MB）、
  `PROJECTS/course_ir`（379 MB）、评审物料、UML、根目录截图；`_experiment_sandbox/libflow-ab` 原样保留。
- 1.2 `measure.py`：GBK 崩溃已修，新增 `--json` 落盘（含价格表与 `started_at`）。
  实测：探针会话 ¥0.003 / 1 步；主会话 ¥0.525 / 82 步。
- 1.3 `grade_semantics.py`：三处写死路径改为向上搜根 + 参数化，**首次跑通**并产出
  `LOGS/EXPERIMENT_RESULTS/grade_semantics.json`（18 个改动文件全部新鲜、11 模块、
  43 条 depends_on、实测导入图缺边 0 / 多边 5）。
- 1.4 数据清理：演示 Debug Cache（1 实验 / 20 Run / 410 Trace）已删；
  旧评分 JSON、结果文档、评审物料已删，摘要存入 `LOGS/EXPERIMENT_RESULTS/ARCHIVE.md`；
  `bundles/` 与 `raw/` 保留。
  项目登记：`P-000016` 物理清除索引数据（files 5 / symbols 15 / relations 35 / directories 4 /
  fts 5 / index_runs 20 / file_paths 5 / gateway_file_usage 30 / projects 1，`integrity_check` ok）；
  `P-000015` 只能**软注销**——它的 24 个语义实现、38 个项目对象、46 条工作区命令/事件
  受 append-only 触发器保护，物理删除会留悬空引用（你已否掉摘触发器这条路）。
  3 条"孤儿"链接已补（`P-000001` 的 implementation 行 0 → 3，`integrity_check` ok）。
- 1.5 文档：`PROJECT.md`、`README.md`、`PROJECT_BRIEF.md` 统一到 244 个用例；
  `_SYSTEM/FILE_RULES.md` 的 schema 版本 4 → 7。
- 测试：改动后重跑 **244 个用例 / 243 通过 / 1 跳过**。

**阶段 2 装置已完成**（提交 `73fc3cf` 及后续）：

- 隔离根 `C:\dsh-lab\e1\`，6 份副本同 commit `93dee52` / 树哈希 `df679e438b9e` / 干净。
- 隔离 backend 跑在 `127.0.0.1:8802`，用独立库 `C:\dsh-lab\e1\ws\index.sqlite3`，不碰正式库。
- 3 个 ON 项目（P-000001/2/3）已注册索引：各 35 文件 / 322 符号 / 815 关系；
  语义层各 3 目标 / 11 模块 / 22 实现 / 42 依赖边，**用同一脚本建三次**（内容相同、ID 不同）。
- 运行说明 6 份 + 校验器：公共部分逐字节一致，差异只在工作目录 / 分支 / Workspace 段。
- 质量探针：`grade_fix.py` 三处修好（路径参数化、`--database`、GBK 解码与输出），
  在原始副本上实测 pytest 152 用例通过、续借检查 1/7（未实现，符合预期）。
  装置命令（`E1-SETUP`）不再被误算成 Agent 的同步完成度。
- 时序台账 `e1_ledger.py`（append / gate / status）+ `validate_pairs.py`（单一变量校验）。
- 决策过程记录 `e1_trace.py`：每步 reasoning / 工具 / Workspace 端点 / 是否先查后改，
  并在 OFF 臂出现 Workspace 调用时判 `leaked` 作废。

**阶段 3–4 未开始**（还没花钱）。

---

## 阶段 0：决策（阻塞项，2 分钟）

- `[B]` **D1 处理口径**：产品口径（可用+必须同步）／可用性口径／两者都做。
- `[B]` **D2 夹具**：复用 LibFlow／AI_WORKSPACE 自身／先 LibFlow 再换。
- `[B]` **D3 预算上限**：已定 **¥3/臂（合计 ¥6）** → `n=3`，见设计文档 §11。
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

- `[ ]` 建**隔离的 Workspace 运行根** `C:\dsh-lab\e1\ws\`：`config/system.toml` 指向本地
  `index.sqlite3`，用第二个 backend 实例（独立端口），**不碰 `DASHBOARD/data/index.sqlite3`**。
  原因：重置共享库会连带清掉 AI Workspace 自己的索引与 append-only 审计表。
- `[ ]` ON 臂三个副本各注册一个独立项目（`P-0000xx`），扫描 + 代码索引。
- `[ ]` 语义层由**中立 owner** 建，三次用**同一脚本**：
  3 goals + 11 modules + `derive_module_relations` 派生边 → 起点语义内容相同、ID 不同。
- `[ ]` **不写 reset 脚本**：每 Run 一份独立副本，起点天然一致；改用校验器
  断言 6 份副本的 commit / 树哈希 / 语义层结构一致（`validate_env.py`）。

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

## 阶段 3：门禁并入第 1 对（不单独花钱）

预算只允许每臂 3 次，所以**不设独立的试跑对**（那会多花 ¥1.2，等于砍掉 1/3 样本）。
改为把门禁检查挂在第 1 对跑完之后，只查装置、不查差值：

- `[ ]` 测量链：会话 id 拿到没有？`measure.py --json` 数字齐不齐？`trace_report.py` 能解帧吗？
- `[ ]` 装置：6 份副本的 commit/树哈希是否都等于 `93dee52`；ON 三个项目的语义层结构是否一致。
- `[ ]` 质量：探针脚本能在两臂副本上各跑通一次（14 项）。
- `[ ]` 泄漏：扫第 1 对 OFF 会话日志有没有访问 Workspace 端口（有则先修装置，第 1 对作废重跑）。
- 门禁不过：停下来修装置，**第 1 对作废并记账**（预算内可能只剩 2 对，按 §11.4 处理）。

---

## 阶段 4：正式跑 3 对（¥3.6，预算 ¥3/臂）

- `[ ]` 顺序：`OFF→ON / ON→OFF / OFF→ON`（3 对，部分平衡；`pair_position` 记进台账）。
- `[ ]` **不做 DB 重置**：每 Run 一份独立副本（`C:\dsh-lab\e1\run-0X-{off,on}`），
  天然同起点；ON 的 Workspace 用独立数据库与独立 backend 实例。见设计文档 §11.1。
- `[ ]` 每次 Run 后立刻：`measure.py --json` → `runs.jsonl`；`trace_report.py` → trace JSON。
- `[ ]` 每次 Run 后跑质量探针（14 项），结果写同一行。
- `[ ]` 失败照实记（崩溃/超时/未提交都算失败 Run），**不补跑失败项**。
- `[ ]` 预算闸门（预注册，只看支出不看差值）：前 2 次 ON ≤¥1.80 → 跑第 3 对；
  否则停在第 2 对，只报方向；任一次 ON >¥1.20 → 立即停，记为装置成本问题。
- `[ ]` 不看中间结果决定是否继续（3 对写死）。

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
- `[ ]` 若结论与历史 1.7–2.2× 区间一致，在 `HANDOVER.md` §5 标注"已由 n=3 配对复核"；
  若不一致，写清差异来源。
- `[ ]` 所有改动走 `record_file_changes` 批量登记。

---

## 依赖图与关键路径

```text
D1–D4 决策
   └→ 阶段1（提交/修脚本/清数据）  ← 1.3 依赖 1.1 的 git 状态可追溯
        └→ 阶段2（隔离/夹具/提示词/重置/探针/冻结）
             └→ 阶段3 试跑（门禁）
                  └→ 阶段4 正式跑 3 对（¥3.6，预算 ¥3/臂）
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
| 阶段 1 前置修复 | 0（已完成，提交 `740a7bf` / `fd7544d`） | ≈15 分钟 |
| 阶段 2 装置 | 0 | ≈40 分钟 |
| 阶段 3 门禁 | 0（并入第 1 对） | ≈10 分钟 |
| 阶段 4 正式跑 3 对 | ¥3.6（预算 ¥3/臂，合计 ¥6） | ≈50–70 分钟 |
| 阶段 5–6 分析与回写 | 0 | ≈45 分钟 |
| **合计** | **≈¥3.6（预算内留 ¥2.4 缓冲）** | **≈2.5 小时** |
