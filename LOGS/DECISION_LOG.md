# Decision Log

本文件按 append-only 原则维护。每条记录保留决定、原因、替代方案和不确定性。

## 2026-10-02 - Phase 0 采用 Python 标准库

- **决定**：使用 Python 3.11+ 和 `unittest`，不引入第三方运行时依赖。
- **原因**：Phase 0 只需要启动、配置读取和骨架验收；标准库已经提供 `tomllib` 和 `unittest`，能够降低安装和维护成本。
- **替代方案**：引入 pytest、配置框架或 Web 框架。
- **不确定性**：当 Phase 1 开始实现 Index 或服务接口时，是否需要引入第三方依赖，届时根据明确技术收益重新评估。

## 2026-10-02 - Phase 0 只建立边界

- **决定**：不在本阶段实现 SQLite、文件扫描、AST、Gateway 或 Context Engine。
- **原因**：工程规范要求每次只完成当前 Phase，避免提前固化未经验证的数据结构和访问协议。
- **替代方案**：先做一个端到端演示版本。
- **不确定性**：Phase 1 的 Index schema 和增量策略留到进入 Phase 1 时设计并测试。

## 2026-10-02 - Phase 1 文件身份与扫描策略

- **决定**：File ID 使用 SQLite 单调计数器分配；删除记录保留，不复用 ID；唯一 Hash 匹配且旧路径消失时识别移动。
- **原因**：路径不是身份；唯一内容匹配可确定性保留移动文件身份，歧义匹配则不能安全推断。
- **替代方案**：用路径或内容 Hash 直接生成 File ID，或通过相似度猜测移动。
- **不确定性**：移动同时修改内容无法仅由文件系统事实证明身份，当前按新增/删除处理；未来可评估 Git rename 信息。

## 2026-10-02 - Phase 1 索引数据库位置

- **决定**：SQLite 文件存放在 `DASHBOARD/data/index.sqlite3`，数据库 schema 版本为 1。
- **原因**：Index 数据由中央 Workspace 管理，不应分散到每个项目目录；版本标记避免静默使用不兼容 schema。
- **替代方案**：每个项目各自建立数据库。
- **不确定性**：大规模多项目场景的并发写入需求尚未出现，当前使用单一 SQLite 文件和事务。

## 2026-10-03 - 全链路 MVP 基线

- **决定**：连续实现 Search、Python Symbol / Relation、Gateway、Context、Adapter、Dashboard、Audit 和 Maintenance 的可运行标准库基线，并保持 Agent 只能经 Gateway 访问信息。
- **原因**：用户要求先连续推进全部步骤，最后统一验收；核心接口和测试需要形成完整链路才能验证架构边界。
- **替代方案**：继续逐 Phase 停下来等待确认，或引入 Web/ORM/向量数据库等第三方基础设施。
- **不确定性**：当前 Symbol、Relation、Dashboard 和维护规则是可解释 MVP，不替代多语言静态分析、完整 Git 历史和生产级前端。

## 2026-10-03 - Semantic Layer v0.1 作为语义事实层

- **决定**：在现有 Index SQLite 中增加 Problem、Goal、Module、Implementation、Semantic Relation、Annotation、History 和 Drift 表，并提供 `CORE.semantic.SemanticService`。
- **原因**：需要把数学问题、工程目标、模块和实现事实连接成可追溯图，同时区分 Human、AI、System 来源；语义模型明确要求这些约束先于优化和 Review 自动化。
- **替代方案**：把语义直接写入文件注释、复用普通 Index Relation，或立即实现 Goal 优化与自动冲突消解。
- **不确定性**：跨项目语义查询、Human 确认工作流、完整 Drift 检测、Review 和签名级来源证明留给后续阶段。

## 2026-10-04 - Agent 实验系统采用独立 Debug Cache 与权限式 A/B 条件

- **决定**：
  1. 新增 `CORE/experiments/` 作为实验层，Debug 数据写入独立的 `DASHBOARD/data/experiments.sqlite3`，与正式 `index.sqlite3` 物理分离。
  2. Workspace ON / OFF 由实验运行器的工具权限层（`CORE/experiments/tools.py`）控制，**不通过修改 Task Prompt 实现**；Prompt 逐字节固定并用 `prompt_hash` 校验。
  3. Analyzer 只接受 SQLite `mode=ro` + `PRAGMA query_only` 的 `TraceReader`，原始 Trace 与 AnalysisResult 均为 append-only。
  4. Runner 在 `PROJECTS/_experiment_sandbox/<experiment>/<task>/work` 的副本上运行，源仓库不被修改；每个 Run 前从 `pristine` 快照恢复。
  5. 统计只使用配对 Bootstrap 置信区间（默认 10000 次重采样、95%），成功率单独处理，成本下降但成功率下降时判定为 `Efficiency Gain With Success Regression`。
- **原因**：实验必须可复现、可对照；调试数据不能污染正式工程状态；「Workspace 是否更好」不能预设，也不能用修改 Prompt 的方式伪装条件。受限令牌下 Analyzer 若拿到可写连接则无法从机制上保证原始数据不被改动。
- **替代方案**：把实验表并入 Index 数据库；用两段不同的 Prompt 表达 ON/OFF；用正态近似检验代替 Bootstrap；让 Runner 直接在用户仓库上运行再人工还原。
- **不确定性**：
  - 内置 `reference-replay-agent` 是确定性夹具（本仓库没有 LLM Provider），只验证 `Run → Trace → Cache → Analyze → GUI` 链路，不能作为真实认知 Agent 的结论。
  - 子进程 Agent 的 Workspace 权限目前只有应用层声明，没有 OS 级强制；真正强制需要独立 OS 用户或沙箱。
  - Bootstrap 只做区间估计，不做多重比较校正；`n` 很小时区间可能退化为单点。
  - 同一实验的多次分析会追加历史，长期运行需要清理策略（当前通过删除实验数据实现）。

## 2026-10-04 - 针对"步数 / token / 时间"的成本优化：换页、批量化、增量索引

- **背景（实测）**：同题对照中 ON 组步数 257 vs OFF 140、工具耗时 7.0min vs 1.4min、成本 ¥2.47 vs ¥1.90。归因显示 117 个额外步数里 107 个是逐文件 `record_file_change`，而每次调用都会**全项目重扫**；同时两边每一步都要重发约 22.5 万 token 的历史，成本近似步数的平方。
- **决定**：
  1. **增量索引**：新增 `IndexService.refresh_paths()` 与 `index_code_paths()`；`record_file_change` 改为只刷新点名路径（含引用其旧符号的反向依赖文件），不再全项目重扫。代价从 O(项目规模) 降到 O(路径数)。
  2. **批量登记**：新增 `record_file_changes`（一次命令、一次增量刷新），并在 Agent 工具层暴露 `workspace_record_changes`。
  3. **读内容整形**（`CORE/context/shaping.py`）：读文件默认只返回「结构 + 规模 + 指纹 + 取用指针」，正文用 `mode="lines"` / Gateway `start_line/end_line` 按需取；同一份内容第二次只回「未变」或只回 diff；小文件（<150 token）直接给正文（摘要头部比正文还贵）。
  4. **复合命令 `declare_module`**：一次原子提交「模块 + 实现绑定 + 关系」；`reference_id` 可直接写项目相对路径，`relations` 里用 `"$module"` 指代本次新建模块。语义关系形状新增 `(module, depends_on, module)` 与 `(module, shares_data_with, module)`——没有它们无法表达模块间依赖，架构上下文就答不了「改这里会影响什么」。
  5. **换行归一化**：`read_file_content` 统一 CRLF→LF，否则 Windows 上「经 Gateway 读」与「直接读文件」会给出不同行号与字符数，而每个字符都会被反复重发。
  6. **会话工作集审计**：AgentToolbox 记录"这个 Run 投喂过哪些内容（路径 + 指纹 + 读取次数）"，写进 RUN_FINISHED 原始事件，可审计重复投喂。
- **明确不做（第一版）**：**有损上下文压缩暂不实现**。压缩本身要调模型（输出最贵），且会改写历史、**使 prompt cache 前缀失效**（命中价 ¥0.02/M vs 未命中 ¥1/M，差 50 倍），还可能因为丢信息导致返工、步数上升。先把"无损那一半"（换页 / 指针 / 指纹 / diff）做掉，通常就不再需要压缩。
- **替代方案**：让 Workspace 继续把整文件正文塞进上下文（现状）；按对象逐个写语义；在有损压缩上直接上马。
- **不确定性**：
  - 上述改动的**实际收益尚未复测**（需要一次真实 Agent 对照，约 ¥2–5/次）；预期步数 257→~145、工具耗时 7min→1.5min，但必须实测。
  - `refresh_paths` 不推断文件移动（路径消失按 tombstone 处理）；需要移动识别时仍应调用 `scan_project`。
  - 增量代码索引必须连同"引用被改文件旧符号"的反向依赖文件一起重建，否则会留下悬空 calls 关系；已有对拍测试（增量结果 == 全量结果）。
  - 新增两条语义关系形状是对 v0.1 关系模型的扩展，已同步 KERNEL_API.md；若后续需要区分强/弱/间接依赖，还需要更多关系类型或属性。

