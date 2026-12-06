# Agent Protocol

## 当前状态

当前提供结构化 Gateway 请求和模型无关 Agent Adapter。Agent 仍不得直接读取文件系统或 SQLite；所有信息访问必须由 Gateway 执行预算、权限和项目隔离。

## 未来标准操作

Gateway 计划支持以下结构化操作：

- `SEARCH`
- `DESCRIBE`
- `READ`
- `RELATE`
- `HISTORY`
- `STATUS`

这些操作必须由 Gateway 验证后交给 Index / Context Engine 处理。请求内容不等于访问权限，权限和 Context Budget 由程序执行。

## 渐进式 Context

默认流程是从项目摘要开始，逐步获取候选文件、Symbol、关系和必要代码。系统不允许因为 Agent 请求不明确而一次性读取整个项目。

## READ 的经济窗口
`read` 不显式给 `start_line` / `end_line` / `windows` 时，Gateway 按
`CORE/gateway/window_policy.py` 计算"一次最多值得给多少 token"：

```text
token* = 一步的边际成本 / (缓存价 × 剩余步数) = 275,000 / 剩余步数
```

依据（E1 实测）：一步的边际成本约 ¥0.0055；多读 1 token 只在此后每一步各付一次
缓存价 ¥0.02/百万。因此剩余 60 步时一次最多读约 4,600 token（≈460 行）；
剩余 10 步时可以整读。

- 文件比经济窗口小 → 整读；
- 文件更大 → 返回窗口内正文，并带 `window: "auto"`、`truncated: true`、
  `next_start_line`；按这个行号续读，不要猜范围或整读；
- 请求可以带 `remaining_steps`（1–10000，可选）显式声明剩余步数；不带按 60 估算。

这是**上限**，不是目标：定位已经给出精确行号时，读那一小段加少量上下文仍然更便宜。

## 推荐流程（最少步数）

`GET /api/agent/capabilities` 现在直接给出 `recommended_flow` 与 `request_examples`：

```text
1. GET  /api/agent/capabilities
2. POST /api/agent/map            一次拿到"改哪些文件、符号在第几行"
3. POST /api/agent/request        op=read + targets（一次 ≤8 个对象，每对象 ≤8 段窗口）
4. 改代码 → git commit；同步由 post-commit 钩子完成（0 步）
```

**为什么要写进能力说明**：E3 黑箱实测，只列 op 名字时 Agent 一个文件一次 `read`，
12 个文件 12 步；`targets` 本可压成 2 步。能力存在 ≠ 可发现，黑箱 Agent 不会
自己发明没见过的参数。

> token 预算（`capabilities` 上限 10,000 字符）是为了让这 17 条命令形状与示例
> 一次就能取全；单次 2–3k token 的固定开销，换掉的是 17 次参数试探。

