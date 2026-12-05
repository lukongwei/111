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

| 层 | 职责 | 本轮改动 |
|---|---|---|
| 端点整形层 | 给指针不给正文；每响应带 `_budget` | ★ 五个端点合计 259,930 → 16,210 字符（-94%） |
| Gateway | 预算 / 审计 / 敏感路径 / 项目隔离 | — |
| Index | 文件 / 符号 / 关系 / 增量刷新 | — |
| Semantic | P→G→M→I，append-only | — |
| Kernel | 命令 / 所有权 / 事件 / impact | — |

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
