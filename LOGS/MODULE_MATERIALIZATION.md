# AI Workspace 模块边界自动落库记录

- 执行者：`ModuleBoundaryAgent`
- 项目：`P-000010`
- Goal：`G-000020`
- Goal 标题：AI Workspace 模块边界治理（自动）
- 提案命令：`GET /api/agent/module-proposals` / `CORE/kernel/module_planner.py`
- 落库命令：`CMD-000326`（declare_modules）
- 依赖派生命令：`CMD-000327`（derive_module_relations）
- 声明模块数：25
- 绑定实现文件数：67
- 系统派生 depends_on 关系数：113

## 模块清单

- `M-000058` — CORE（1 个实现文件）：边界候选：由规模约束与目录亲和关系形成的文件集合
- `M-000059` — CORE/adapter（2 个实现文件）：边界候选：directory 关系较密的文件集合
- `M-000060` — CORE/agent_bridge（4 个实现文件）：Agent 会话、工具 action、策略模式与行为日志
- `M-000061` — CORE/audit（2 个实现文件）：操作、决策、变更与 Token 审计
- `M-000062` — CORE/common（2 个实现文件）：边界候选：directory 关系较密的文件集合
- `M-000063` — scripts + CORE/index（6 个实现文件）：边界候选：calls、imports、directory 关系较密的文件集合
- `M-000064` — CORE/context（1 个实现文件）：上下文筛选、关系扩展、Token 整形与按需读取
- `M-000065` — CORE/context + CORE/gateway（6 个实现文件）：边界候选：imports、calls、directory 关系较密的文件集合
- `M-000066` — CORE/experiments（3 个实现文件）：A/B 实验、Trace、Debug Cache 与统计分析
- `M-000067` — CORE/experiments [MP-010]（1 个实现文件）：A/B 实验、Trace、Debug Cache 与统计分析
- `M-000068` — CORE/experiments [MP-011]（4 个实现文件）：A/B 实验、Trace、Debug Cache 与统计分析
- `M-000069` — CORE/semantic + CORE/index（5 个实现文件）：边界候选：imports、directory、calls 关系较密的文件集合
- `M-000070` — CORE/index（6 个实现文件）：项目事实索引、搜索、Symbol 与代码关系
- `M-000071` — CORE/index [MP-014]（1 个实现文件）：项目事实索引、搜索、Symbol 与代码关系
- `M-000072` — CORE/kernel（6 个实现文件）：命令、事件、所有权、影响候选与写侧一致性
- `M-000073` — CORE/kernel [MP-016]（1 个实现文件）：命令、事件、所有权、影响候选与写侧一致性
- `M-000074` — CORE/kernel [MP-017]（1 个实现文件）：命令、事件、所有权、影响候选与写侧一致性
- `M-000075` — CORE/maintenance（2 个实现文件）：项目根目录、扫描失败与孤儿数据健康检查
- `M-000076` — CORE/protocol（1 个实现文件）：跨层结构化请求与响应模型
- `M-000077` — DASHBOARD（1 个实现文件）：边界候选：由规模约束与目录亲和关系形成的文件集合
- `M-000078` — DASHBOARD/backend（6 个实现文件）：控制台 HTTP API、查询编排与展示适配
- `M-000079` — DASHBOARD/frontend（1 个实现文件）：浏览器界面与交互
- `M-000080` — scripts（1 个实现文件）：运维、引导与演示脚本
- `M-000081` — scripts [MP-024]（2 个实现文件）：运维、引导与演示脚本
- `M-000082` — scripts [MP-025]（1 个实现文件）：运维、引导与演示脚本

## 边界

- 本记录是 Agent 自动落库结果，不是代码重构。
- 模块与实现绑定来自确定性图划分建议。
- 若后续代码关系变化，可重新运行模块建议器并通过 Kernel 更新/重新声明。
