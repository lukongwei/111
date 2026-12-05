# 严格控制变量实验报告：Workspace ON vs OFF

## 1. 实验假设

- H0：Workspace 可用不会降低 Agent 的总 Token、工具调用和步骤数。
- H1：在 Prompt、模型、模型参数、提交和运行环境相同的条件下，Workspace 可用会降低 Agent 的总 Token、工具调用和步骤数，同时保持成功率不下降。

## 2. 实验设计

- 实验 ID：`EXP-demo-pricing`
- Task：`T001`，修复批量折扣不生效。
- 条件：`baseline`（Workspace OFF）与 `workspace`（Workspace ON）。
- 重复次数：每个条件 10 次。
- 配对方式：同一 Task 的第 i 次 Baseline 对第 i 次 Workspace。
- Bootstrap：10,000 次重采样，95% 置信区间，固定 seed。
- Agent：`reference-replay-agent`，作为确定性受控子智能体。
- 工作目录：每次 Run 从 pristine 快照恢复独立 sandbox。

## 3. 控制变量校验

实验分析器验证通过：

- Task Prompt Hash 相同
- Model 相同
- Model Parameters 相同
- Git Commit 相同
- Python/Platform 环境相同
- 唯一变化是 Workspace 是否可用
- Seed 已记录

## 4. 结果

| 指标 | Baseline | Workspace | 变化 | 95% CI |
|---|---:|---:|---:|---:|
| 成功率 | 1.000 | 1.000 | 0.00% | 0.00% ~ 0.00% |
| 总 Token | 1299.0 | 1046.0 | -19.48% | -19.48% ~ -19.48% |
| 输入 Token | 675.0 | 464.0 | -31.26% | -31.26% ~ -31.26% |
| 输出 Token | 624.0 | 582.0 | -6.73% | -6.73% ~ -6.73% |
| 工具调用 | 8.0 | 3.0 | -62.50% | -62.50% ~ -62.50% |
| 步骤数 | 8.0 | 3.0 | -62.50% | -62.50% ~ -62.50% |
| 耗时 ms | 85.46 | 166.52 | +94.85% | +91.86% ~ +98.01% |
| 成本 | 0.00 | 0.00 | n/a | n/a |

结论 verdict：`cost_reduction`（成本下降且成功率未退化）。

## 5. 关键判断

优点：总 Token 降低 19.48%，工具调用和步骤数降低 62.50%，成功率保持 100%。

代价：端到端耗时增加 94.85%。

这说明当前 Workspace 的上下文构建/查询开销，已经超过减少工具调用所节省的时间。Token 成本和延迟是两条不同的优化目标，不能只看 Token。

## 6. 实验局限

1. `reference-replay-agent` 是确定性夹具，不是真实 LLM；结果只能证明实验机制和工具差异，不能证明真实模型智能效果。
2. 只有一个 Task，外部有效性不足。
3. Runner 当前按条件整批执行：先 Baseline 后 Workspace；条件顺序未随机化，可能受缓存/顺序影响。
4. 确定性 Agent 的计划在 Baseline 与 Workspace 下不同；这是工具可用性影响行为的机制，但也是固定夹具。
5. 确定性运行方差为 0，Bootstrap 置信区间退化为一个点，不能说明真实 LLM 的统计稳定性。

## 7. 下一轮更严格的实验思路

1. 使用 3 到 5 个不同难度的 Task，每个条件至少 20 次。
2. 按 attempt 交错执行 Baseline / Workspace，或随机化条件顺序，并丢弃一次 warm-up。
3. 接入真实子进程 Agent：`--agent-command`，固定模型、温度、Prompt 和 Commit。
4. 预注册主指标：成功率、总 Token、工具调用和耗时。
5. 分开报告 Token 节省和延迟代价，不能用一个综合分掩盖。
6. 为 ContextGateway / Index 做性能剖析，定位 Workspace 延迟来源，再决定是否缓存或预计算。
