# Agent Instructions

本仓库遵循 `_SYSTEM/` 下的工程规范。当前基线是 Phase 0 到 Phase 10 的全链路 MVP；后续修改必须先读取 `PROJECT.md` 和 `REVIEW_PACKAGE.md`，并保持实现、测试和文档一致。

Agent 必须：

- 先读取相关规范和项目文档，再修改代码。
- 保持 Index、Gateway、Context、Task、Log 和 Git 的职责分离。
- 不允许让 LLM 或 Agent 直接读取任意本地路径。
- 每次阶段修改后运行全部测试，并如实报告失败。
- 更新相关文档、`PROJECT.md` 和重要设计决策。
- 对未实现的能力明确标记 TODO，不通过占位代码假装完成。
- 应用层 Gateway 不是 OS 沙箱；不可信 Agent 必须运行在独立进程、独立 OS 用户或受控沙箱中，不能与 Index 共享无限本地权限。
- Semantic Layer 的 Mathematical Problem 只能由 Human 明确确认；关系必须带 rationale 和 Trigger/Gap/Response，语义历史不得静默删除。
- 不得把 Semantic Layer 的 Annotation、Provenance 或 Drift 记录写成自动 Review、冲突裁决或最优性判断；未实现能力必须标记 TODO。


## Workspace 优先规则

文件创建/修改规则：

- 可以直接创建、修改、删除文件，不强制先经过 Workspace。
- 但完成后必须调用 `record_file_change`，把变化记录进 Workspace。
- 未记录的文件变化会让 Workspace 状态过期，任务不算完整完成。

Agent 默认必须优先通过 Workspace 获取项目信息：

```text
GET  /api/agent/capabilities
POST /api/agent/context
POST /api/agent/request
```

不允许因为直接读文件更方便而跳过 Workspace。

允许在以下情况直接读文件作为补充：

- Workspace 不可用
- API 无法提供所需细节
- 需要校验 Workspace 结果
- 需要确认语义绑定到真实文件 / Symbol

但必须说明原因，并且不能读取敏感文件。

以下操作必须走 Workspace，不允许绕过：

- 语义写入
- Goal / Module / Tag / Annotation / Relation 创建和更新
- 项目扫描
- 代码索引
- 跨项目查询
- 敏感文件访问

完整规则见：

```text
TASKS/AGENT_BEHAVIOR_RULES.md
```

另有：

```text
TASKS/CODEX_WORKSPACE_RULES.md
```

注意：这是行为协作规则，不是 OS 沙箱。拥有完整文件系统权限的 Agent 理论上仍可绕过；需要 MCP / sandbox 才能强制。
