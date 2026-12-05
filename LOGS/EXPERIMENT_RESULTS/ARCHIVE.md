# 旧实验数据归档（2026-12-05）

> 本文件是**删除前的内容摘要**。2026-12-05 按要求清掉了派生数据（评分 JSON、结果文档、
> 评审物料）与演示 Debug Cache 行，只保留 `bundles/`（还原各臂代码的唯一手段）与
> `raw/`（不可再生的原始会话轨迹）。
>
> **以下所有数字都不应再被当作结论引用**。原因见「为什么作废」。

---

## 一、跑过三轮，累计 ¥4.85

| 轮次 | 夹具 | 任务 | 臂 | steps | 成本 | 质量 |
|---|---|---|---|---|---|---|
| 1 | MiniTaskFlow（1.5k 行、91 测试） | 加"暂时无法继续处理"状态 | OFF | 78 | ¥0.301 | 10/10 |
| | | | ON（维护 Workspace） | 110 | ¥0.470 | 10/10 |
| 2 | LibFlow（2.6k 行）构建 | 从零做借阅系统 | build-off | 80 | — | 通过 |
| | | | build-on | 194 | — | 通过 |
| 2 | LibFlow 维护（第一轮） | 加"续借" | fix-bare（同代码无 WS） | 77 | ¥0.422 | 14/14 |
| | | | fix-off（另一套代码无 WS） | 150 | ¥0.702 | 14/14 |
| | | | fix-on（有 WS） | 170 | ¥0.909 | 14/14 |
| 3 | LibFlow 维护（第二轮，真重复） | 同上 | bare-r2 | 96 | ¥0.453 | 14/14 |
| | | | on-r2 | 164 | ¥0.787 | 14/14 |

- 第一轮 ON/bare 比值：**2.21×**（步数）、**2.15×**（成本）
- 第二轮比值：**1.71×**、**1.74×**
- 同配置真重复的波动：步数 **+25%**（77 → 96）、成本 **+7%**（¥0.422 → ¥0.453）
- 质量四格全 14/14，**没有可测的质量收益**

## 二、当时的机制观察（可作为线索，不作结论）

- ON 臂读代码 35 次 vs 对照 34 次 → Workspace **没有替代读代码**，22 次 WS 调用是额外的。
- ON 臂 32 条写命令里，`change_ownership` 5 步、`delete_goal`/`delete_module` 各 1 步
  都是装置或自我试错造成的纯开销。
- T1–T6 成本优化生效过：逐文件登记 107 步 → 批量登记 1 步；全项目重扫 107 次 → 1 次增量。
- 工具耗时差从 +335 s 降到 +13.3 s。

## 三、为什么作废（这一节比数字重要）

1. **n=2 对**。两轮各 1 对配对，无法给区间；两轮比值本身差 30%（2.21 vs 1.71）。
2. **装置偏差 A**：ON 臂背着"写语义 + 自查"的额外义务，OFF 只有一句"别用"。
   这测的是"可用性 + 额外劳动"，不是"可用性"。
3. **装置偏差 B**：第二轮的语义层是脚本预建的（3 目标 + 11 模块 + 42 条派生边），
   不是 Agent 自己写的 → ON 臂拿到更干净的起点。
4. **装置偏差 C**：夹具文档是新建的新鲜 ground truth，OFF 臂直接读到影响面地图，
   Workspace 的检索价值被抽掉了。
5. **没有时序**。只记录了"第几轮"，没有 run_seq / started_at / 起点指纹，
   无法检验漂移、顺序效应，也无法复算同一对是否真的同起点。
6. `workspace_commands.created_at` 是 UTC，当时用本地时间过滤，一度误判"ON 臂没维护过"。

## 四、被删除的清单

```text
grade_build.json / grade_fix.json / grade_fix_round2.json / audit_impact.json
trace_report.json / trace_round2.json
LIBFLOW_RESULT.md / LIBFLOW_ROUND2_RESULT.md / MINITASKFLOW_RESULT.md
review_fix-bare.md / review_fix-off.md / review_fix-on.md
Debug Cache 里的 EXP-demo-pricing（1 实验 / 20 Run / 410 Trace）
```

## 五、保留的资产

```text
bundles/*.bundle            各臂完整 git 历史，git clone 即可还原
raw/sessions/*.zstd         多帧 zstd 原始轨迹（不可再生）
raw/projcache/*.json        用量汇总
TASKS/EXPERIMENT_PROMPTS/   全部提示词原件
TASKS/EXPERIMENT_TOOLKIT/   评分器、度量、轨迹解析、环境快照
```

## 六、替代关系

新实验的口径、样本量、分析计划见
[`TASKS/EXPERIMENT_DESIGN_TOKEN_TIME.md`](../../TASKS/EXPERIMENT_DESIGN_TOKEN_TIME.md)，
执行顺序见 [`TASKS/EXPERIMENT_TASKLIST.md`](../../TASKS/EXPERIMENT_TASKLIST.md)。
从 2026-12-05 起，实验数据以 `LOGS/EXPERIMENT_RESULTS/E1/runs.jsonl` 的时序台账为准。
