# 对照实验结果存档

> 2026-12-05 重整：旧轮次的评分 JSON、结果文档、评审物料与演示 Debug Cache 已清除，
> 内容摘进 [`ARCHIVE.md`](ARCHIVE.md)。**旧结论不再作为结论引用**（n=2 对、装置有偏差、无时序）。
> 保留 `bundles/`（还原各臂代码的唯一手段）与 `raw/`（不可再生的原始轨迹）。

## 一、当前结构

| 路径 | 内容 |
|---|---|
| `E1_RESULT.md` | **E1 结果**：n=3 配对，Workspace 让 token 成本 +54%（95% CI 1.34–1.76），质量持平 |
| `E1/` | E1 台账（`runs.jsonl`、run_seq 1–6）、`analysis.json`、六份运行说明、六个臂的 git bundle |
| `ARCHIVE.md` | 旧三轮的数字与作废理由（删除前摘要） |
| `grade_semantics.json` | 语义层审计（`grade_semantics.py` 第一次跑通的结果，对象 P-000015） |
| `bundles/*.bundle` | 旧轮次各臂完整 git 历史 |
| `raw/sessions/*.zstd` | 旧轮次多帧 zstd 原始会话轨迹 |

## 二、新实验的口径

设计与样本量见 [`TASKS/EXPERIMENT_DESIGN_TOKEN_TIME.md`](../../TASKS/EXPERIMENT_DESIGN_TOKEN_TIME.md)，
执行顺序见 [`TASKS/EXPERIMENT_TASKLIST.md`](../../TASKS/EXPERIMENT_TASKLIST.md)。

三条不能破的：

1. **只允许 `arm` 变**。一对 Run 里除 arm 外的字段（prompt_hash、commit、tree_hash、
   db_fingerprint、model、temperature）任何一项不同 → 该对作废。
2. **只允许对内比较**。跨对、跨时段比较会重新引入漂移，这正是旧轮次 30% 比值差的来源之一。
3. **时序优先**。`run_seq` 与 `started_at` 同时记录，用来检验漂移与顺序效应（ABBA 平衡）。

## 三、数据都在哪

| 数据 | 位置 | 说明 |
|---|---|---|
| 完整逐步轨迹 | `~/.dsh/sessions/<工作区>/<会话id>/session.v4.jsonl.zstd` | 每一步、每次工具调用的参数与结果。多帧 zstd，必须逐帧解 |
| 用量与成本 | `~/.dsh/storages/session_projcache/sessions/<会话id>.json` | 步数、缓存命中/未命中、输出、模型耗时、工具耗时。只有汇总 |
| 取数 | `python TASKS/EXPERIMENT_TOOLKIT/measure.py <会话id> --json <out>` | 已修 GBK 崩溃，支持落盘 |
| 过程归因 | `python TASKS/EXPERIMENT_TOOLKIT/tools/trace_report.py --arm "<名字>=<会话id>"` | 每步在干什么、WS 读/写次数、工具失败数 |
| 语义层审计 | `python TASKS/EXPERIMENT_TOOLKIT/grade_semantics.py --arm <臂目录> --project-id <P-…>` | 已修 3 处写死路径 |

## 四、已知坑（别重犯）

1. `workspace_commands.created_at` 是 **UTC**；用本地时间过滤会得出"没维护过"的错误结论。
2. `impact` 的方向是"**谁依赖我**"（反向闭包），不是"我依赖谁"。
3. `trace_report.py` 的 `interrupted` 判定不可靠（进行中的会话也会被判中断）。
4. 重复实验前必须重置**代码 + DB 双指纹**，只 reset 代码不够（语义层是累积的）。
5. 夹具放在工作区内会向上读到仓库 `AGENTS.md`（"Workspace 优先"），污染两臂系统提示。
6. `measure.py` / `grade_semantics.py` 在本机 GBK 控制台下会崩或乱码——脚本内已加 UTF-8 重配置，
   但外部再包装时仍建议设 `PYTHONIOENCODING=utf-8`。
