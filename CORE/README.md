# CORE 模块职责

| 模块 | 当前职责 | 后续增强 |
| --- | --- | --- |
| `index` | 文件发现、SQLite、Search、Python Symbol、基础 Relation | 多语言 AST、完整 Git 分析 |
| `context` | 候选筛选、预算过滤和 Context Assembly | 更强相关性和关系扩展 |
| `gateway` | 请求校验、权限、项目隔离、Context Budget、敏感信息保护 | 多租户和更细粒度权限 |
| `protocol` | SEARCH、DESCRIBE、READ、RELATE、HISTORY、STATUS schema | 版本化网络协议 |
| `common` | 提供配置和启动入口 | 跨模块基础设施 |
| `adapter` | 模型无关的 Context 输入适配 | 各 LLM 厂商流式协议 |
| `audit` | Operation、Decision、Change、Token Audit 写入 | Dashboard 聚合和异常检测 |
| `maintenance` | 确定性健康检查 | 文档冲突和 Token 异常解释 |
| `semantic` | Problem、Goal、Module、Implementation、关系、注解和语义历史 | Review、冲突裁决和完整 Drift 检测 |
| `agent_bridge` | Agent 会话、工具 action、策略模式与行为日志 | MCP / CLI 多传输适配 |
| `kernel` | Command / Event / Ownership / Impact / 模块边界建议 | 更完整的模块演化与架构决策记录 |
| `experiments` | A/B 实验、Runner、Trace、Debug Cache、Analyzer | 更多真实 LLM Provider 与统计方法 |

依赖方向保持单向：`protocol` 定义数据，`gateway` 控制访问，`index` 定位信息，`context` 组装允许的信息，`semantic` 记录工程意义和可追溯性。LLM 不直接依赖 `index` 或文件系统。

Semantic Layer 的 v0.1 约束见 [`../SEMANTIC_LAYER.md`](../SEMANTIC_LAYER.md)。

Filesystem Index API 和数据库说明见 [`index/README.md`](index/README.md)。

