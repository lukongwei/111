# 工作区控制台前端

这是 AI Workspace 的本地可视化控制台，位于 `http://127.0.0.1:8765/`，由 `python -m DASHBOARD.backend --port 8765` 提供服务。

- 纯原生 HTML / CSS / JavaScript，无框架、无外部 CDN、无构建步骤。
- 页面语言默认为简体中文；文件路径、对象 ID（`F-` / `P-` / `G-` / `M-` / `MP-` / `I-`）、语言名与 `SQLite`、`FTS5`、`Python AST` 等术语保留原文。
- 浏览器只通过 `fetch` 调用 `/api/console/*` 与 `/api/system/*`。界面不会直接读取 SQLite、项目文件或本地路径。
- 所有读取都经过后端 `ContextGateway`；语义操作委托给 `SemanticService`。

## 文件

| 文件 | 作用 |
| --- | --- |
| `index.html` | 页面结构、导航、各页面与弹窗容器 |
| `styles.css` | 布局、主题、表格、弹窗、响应式与无障碍样式 |
| `app.js` | 路由、API 客户端、状态管理、各页面渲染与交互 |
| `README.md` | 本说明 |

静态资源由后端只读提供：

- `GET /` 或 `GET /index.html`  `index.html`
- `GET /styles.css`  `text/css; charset=utf-8`
- `GET /app.js`  `application/javascript; charset=utf-8`

## 页面

1. **项目**：项目接入向导按顺序完成注册、文件扫描、代码索引并设为当前项目；已有项目可一键扫描并更新索引，也可打开文件浏览。项目根路径必须是运行 Workspace 的本机可访问目录。
2. **代码浏览**：
   - 搜索：`query`、模式 `text/name/path/metadata`、`limit`，结果展示得分 / 路径 / 类型 / 对象 ID / 摘要。
   - 文件：活动文件列表与本地过滤，点击查看详情。
   - 符号：按名称 / 限定名搜索与列表，点击查看详情。
   - 关系：输入对象 ID，查看导入、调用、被调用、测试、被测试、包含等关系。
   - 文件详情包含：工程信息、符号（类 / 函数 / 方法及位置）、关系、内容、语义信息。
3. **语义**：问题 / 目标 / 模块 / 标签 / 注释五个子页，支持语义搜索与漂移审查。
   - 模块语义详情包含：模块、主要目标、目标、问题、标签、注释、语义关系、语义历史、实现；可在详情内新增 / 编辑标签与注释，并建立模块目标等语义关系。
   - 语义漂移的 `review_required` 统一渲染为「需要审查」。
4. **上下文构建**：选择项目、填写任务描述与最大文件数；结果展示文件数量、Token 估算、每条条目的路径 / 得分 / 选取原因 / 语义标签与含义，并提供可展开、可复制的原始 JSON 上下文包。
5. **系统**：概览、系统健康、审计日志、状态，均来自 `/api/system/*`。
6. **实验**：调用 `/api/console/experiments/*`，六个子页：
   - 实验列表：实验表格（Task / Run / Trace 数量、状态、最近结论）、新建实验、删除实验数据、Debug Cache 位置与 TODO。
   - 运行实验：实验条件控制器（Workspace `OFF` / `ON` / `BOTH`、Debug `ON` / `OFF`）、Repeat Count、Seed、Max Steps、真实 Agent 命令；固定 Task Card 列表与新建 Task Card 表单。
   - 对照概览：第一层盲测结论、Baseline / Workspace 对照条（均值 / 中位数 / 标准差 / 方差 / 分布 / 相对变化 / 95% CI）、派生指标、受控变量校验、分析参数、导出与删除。
   - 任务对照：每个 Task 的成功率与 Token / Tool / Time 差值，点击进入 Task 详情与各 Run 的 `prompt_hash` 一致性。
   - Run 轨迹：Run 列表与完整 Timeline，每个事件可展开查看原始 payload。
   - 机制分析：第二层机制指标、逐 Run 明细与行为差异链。

   UI 不决定实验条件是否生效：Workspace ON / OFF 由后端实验运行器的工具权限控制，界面只提交结构化枚举并展示结果。

## 深链接

页面与子页支持哈希深链接，便于直接分享或排查：

- `#/projects`
- `#/code/search`、`#/code/files`、`#/code/symbols`、`#/code/relations`
- `#/semantic/problem`、`#/semantic/goal`、`#/semantic/module`、`#/semantic/tag`、`#/semantic/annotation`
- `#/context`
- `#/system/overview`、`#/system/health`、`#/system/audit`、`#/system/status`
- `#/experiments/list`、`#/experiments/run`、`#/experiments/overview`、`#/experiments/tasks`、`#/experiments/run-detail`、`#/experiments/analysis`

## 状态与错误

- 加载中、空数据、错误与成功提示全部为简体中文。
- 后端返回的技术性错误会直接显示在错误区域；网络或解析失败时使用中文兜底文案。
- 切换当前项目会清空跨项目缓存，避免不同项目的数据互相混淆。

## 模块边界建议

「语义」页新增只读的模块边界建议卡片。点击「生成模块建议」会调用：

```text
GET /api/console/projects/{pid}/module-proposals
```

界面展示文件节点、关系边、建议模块数、模块度、平均内聚/耦合，以及每个候选模块的文件、行数、Token、边界理由和相邻模块。结果不会自动写入语义层，也不会修改代码。

## 运行日志

「系统」页新增「运行日志」子页，调用 `GET /api/system/logs`。界面显示时间、级别、组件、事件和字段 JSON，支持按级别与组件过滤。运行日志写入 `LOGS/runtime/application.jsonl`，与 SQLite 中的业务审计日志分开。

## 项目 UML 图谱

侧边栏新增「UML 图谱」页，调用 `GET /api/console/projects/{pid}/uml`，为当前项目显示三张中文图：

- P→G→M→I 语义追溯图
- 模块组件图
- 文件依赖图

每个图下方都有节点表，逐项列出节点目的、类型、真实路径和 degree（度数）。页面支持调节每张图的节点上限，并用集合/图论语言解释读图方式。

### UML 节点交互

UML 图中的节点可点击。节点弹窗展示目的、真实路径、入边/出边与相邻节点；模块节点可以继续打开完整语义链，文件节点可以打开对象详情。带路径的节点还可以直接生成 Agent ContextPackage，用于后续把受控上下文交给 Agent。

UML 视图支持缩放与平移：`+ 放大`、`− 缩小`、`重置`、鼠标滚轮缩放和拖拽平移。缩放通过修改 SVG `viewBox` 实现，不会改变后端数据。

### 模块任务闭环

UML 模块节点弹窗提供「开始受控模块任务」。任务会以该模块的实现文件为显式种子生成 ContextPackage；执行完成后可点击「完成并检查漂移」，系统会生成 Module Checkpoint。若代码变化而语义未同步，会显示 Semantic Drift，并提供确认通过 / 打回操作。

