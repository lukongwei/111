# AI ↔ Workspace 当前流程图

> 生成于 2026-12-06。图片由 `scripts/render_flow_svg.py` 确定性生成（无第三方依赖、无 CDN）：
> [`AI_WORKSPACE_FLOW.svg`](AI_WORKSPACE_FLOW.svg) / [`AI_WORKSPACE_FLOW.png`](AI_WORKSPACE_FLOW.png)

![AI 与 Workspace 当前流程](AI_WORKSPACE_FLOW.png)

图例：**蓝框 ★ = 本轮新增或改动**；**琥珀虚线框 ◇ = 尚未实现**。
任何一条跨列连线都意味着一次模型往返——一步就要重发整段前缀，所以"连线数"就是成本结构。

---

## 一、Agent 侧的六步

| 步 | 动作 | 状态 | 实测代价 |
|---|---|---|---|
| 1 | 读运行说明 | 已有 | 1 步 |
| 2 | `POST /api/agent/map` 一次定位 | ★ 新增 | 1 步，输出约 2.1k 字符（8 文件 × 6 符号） |
| 3 | 读正文：本地整文件读 / `op=read` 的 `windows`、`targets` | ★ 方向 + 新增 | 本地读 1 步/文件；`targets` 可一次 1–8 个对象 |
| 4 | 编辑 + 跑测试 | 已有 | 循环，取决于任务 |
| 5 | 同步：批量登记 + 语义写回 + `derive_module_relations` | 已有（批量命令本轮已在用） | E1 里 9–16 次 `update_module` |
| 6 | `events` 自查 + 提交 | 已有 | 1 步 |

## 二、Workspace 侧的五层

### 2.1 一次请求怎么穿过这五层

```text
读取（map）：HTTP → ConsoleService.agent_map → ContextEngine.assemble
            → Gateway(search/read) → Index + Semantic → shape_map → 返回
读取（read）：HTTP → Gateway.handle(op=read) → Index 取文件 → select_lines 切片
             → 预算记账 + 审计 → 返回（单文件 / windows / targets）
写入（command）：HTTP → Kernel.execute → 形状与所有权校验 → 写库 + Event + 审计
             →（可选）Index 增量刷新
```

### 2.2 逐层职责、接口与实测

| 层 | 关键接口 | 实测 / 现状 |
|---|---|---|
| **端点整形层**<br>`DASHBOARD/backend/agent_view.py` | `context` 8KB、`impact` 4KB、`uml` 4KB、`events` 3.5KB、`capabilities` 3.5KB、`map` 3KB | 六端点合计 259,930 → 16,210 字符（**-94%**）；每响应带 `_budget{chars, cap, truncated, within_cap}`；默认不含正文，`include_content: true` 可要回 |
| **Gateway**<br>`CORE/gateway` + `CORE/protocol` | 6 个 op：`search / describe / read / relate / history / status`；`read` 支持 `windows`（1–8 段）与 `targets`（1–8 对象） | 预算五项：总 token / 文件数 / 读次数 / 单文件 token / 请求数；敏感路径屏蔽、项目隔离、每次读写审计与用量；**缺口：Agent 请求共用永久会话 `workspace-console`（100 万 token / 5000 读），预算实际不生效，也不知道"本任务给过什么"** |
| **Index**<br>`CORE/index` | 注册 / 扫描 / 代码索引 / `refresh_paths` / 搜索四模式 / `list_symbols` | schema v8；主库现状 2,397 活跃文件、3,878 符号、11,859 关系；Python AST 给符号行号与 `imports/calls/tests/contains`；**限制：非 Python 只有文件级、FTS5 中文分词差** |
| **Semantic**<br>`CORE/semantic` | P / G / M / I + 受控形状关系（`implements`、`realized_by`、`depends_on`、`shares_data_with`） | append-only，24 个触发器连 UPDATE 都 ABORT；漂移只报不裁决；归属在 `workspace_ownership`（`owner`/`previous_owner`），跨 owner 修改被拒；主库现状 2 问题 / 11 目标 / 45 模块 / 117 实现 |
| **Kernel**<br>`CORE/kernel` | 16 个命令：goal 增删改、module 增删改、implementation 建绑、`create_relation`、`declare_module(s)`、`derive_module_relations`、`change/transfer_ownership`、`record_file_change(s)` | 命令成功才发 Event；`impact` 是**反向依赖闭包**（谁依赖我）；模块边界建议用约束图划分，输出 `modularity / cohesion / coupling / boundary_score`——LibFlow 实测 7 模块、modularity **0.134**、平均内聚 **0.391**、平均耦合 **0.559**（其中 4 个是单文件碎片） |

### 2.3 这一层的三条边界（别当成能力）

1. **不是 OS 沙箱**：Gateway 只做应用层校验；拥有文件权限的进程理论上仍能绕过，真正强制要独立进程 / OS 用户 / 沙箱。
2. **预算是记账，不是强制**：Agent 端点共用一条永久会话，所以"每任务限额"目前不存在；要真正限流得引入任务级 session。
3. **行号来自建索引时刻**：Python 有符号行号，其他语言没有；索引未刷新时行号会偏，所以行号只能当提示，正文以磁盘为准。


## 三、人的位置

| 位置 | 状态 |
|---|---|
| `#/pgmi` PGMI 协作页：归属 / 证据 / 待审漂移 | ★ 本轮实现 |
| 页面上"人类确认 / 打回"按钮 | ◇ 待做（后端 checkpoint 决策接口已有） |

## 四、实验闭环

```text
运行（独立副本）→ measure.py（用量）→ e1_trace.py（决策过程 + 读取量）
→ grade_fix.py（14 项功能探针）→ runs.jsonl 台账（run_seq 单调 + 单一变量校验）
→ stats_e1.py（配对 Bootstrap）
```

★ 表示本轮新增：`e1_trace.py`、`runs.jsonl`、`validate_pairs.py`、`stats_e1.py`。

## 五、这份图和上一版的关键差别

1. **定位从"查 4–5 次"压成"1 次"**（`map` 端点），且返回的是路径 + 符号行号，不是模块级候选。
2. **取正文有两条路**：本地整文件读（保完整性、无往返）或网关按窗口/批量取（精确、但每次一步）。
3. **接口返回体积降了 94%**，所以单步前缀从 11.1 万降到 8.2 万 token（E2 实测）。
4. **人从"事后审计"前移到"并排核对"**：PGMI 页把归属、证据、漂移放在同一屏。

## 六、还没解决的三条

1. 运行说明仍指向"经网关取正文"，所以 E2 里 35 次网关读是装置造成的（改一段文字即可验证）。
2. 没有任务级工作集：所有请求共享一条永久会话，同一文件可反复取。
3. 语义同步仍是 Agent 手工记账（`update_module` 9–16 次/轮），没有自动化。

## 重新生成

```powershell
python scripts/render_flow_svg.py --out LOGS/AI_WORKSPACE_FLOW.svg --png LOGS/AI_WORKSPACE_FLOW.png
```

改流程时只改脚本里的 `NODES` / `EDGES` 两张表即可，坐标会自动排。
