# AI Agent 行为规则

适用范围：Codex、GPT Agent、Claude、其他接入 AI Workspace 的自动化 Agent。

目标：Workspace 优先，但不让 Agent 变成死板机器；不能因为方便而绕过 WorkWorkspace。

---

## 一、默认行为

1. 开始任务前先读：
   - `AGENTS.md`
   - `TASKS/AGENT_BEHAVIOR_RULES.md`
   - `TASKS/CODEX_WORKSPACE_RULES.md`
2. 项目信息默认先通过 Workspace 获取：
   - `GET /api/agent/capabilities`
   - `POST /api/agent/context`
   - `POST /api/agent/request`
3. 先看 ContextPackage，再决定是否需要补充信息。
4. 任何结论尽量能对应到：
   - File ID
   - Symbol ID
   - Context Item
   - score / reason
   - Semantic object

---

## 二、Workspace 优先

1. Workspace 可用时，优先使用它读取项目和构建上下文。
2. 不允许因为直接打开文件更快而跳过 Workspace。
3. 不允许因为直接 SQLite 更方便而绕过 Gateway。
4. Workspace 返回内容不足时，才允许直接读文件补充。

---

## 三、允许的直接读文件例外

允许在以下情况直接读文件：

- Workspace 服务不可用
- API 无法提供所需细节
- 需要校验 Workspace 返回结果
- 需要确认语义绑定到真实文件 / Symbol
- 需要排查索引与真实文件不一致

但必须：

1. 在任务记录中说明原因。
2. 只读，不修改源码。
3. 不读取敏感文件。
4. 不访问其他项目。
5. 不把直接读取作为默认路径。

禁止的直接读取理由：

```text
直接打开更快
SQLite 更顺手
不想先启动 Workspace
不想多调一次接口
```

---

## 四、必须走 Workspace 的硬性操作

以下操作无论是否方便，都必须通过 Workspace：

- 项目注册
- 项目扫描
- 代码索引
- 跨项目查询
- 敏感文件访问
- 语义写入
- Goal / Module / Tag / Annotation / Relation 创建和更新
- Problem 变更
- 语义历史查询
- 审计查询

语义写入只能使用：

```text
POST /api/console/projects/{project_id}/semantic/goals
POST /api/console/projects/{project_id}/semantic/modules
POST /api/console/projects/{project_id}/semantic/tags
POST /api/console/projects/{project_id}/semantic/annotations
POST /api/console/projects/{project_id}/semantic/relations
PUT  /api/console/projects/{project_id}/semantic/tags/{tag_id}
PUT  /api/console/projects/{project_id}/semantic/annotations/{annotation_id}
```

---

## 五、安全与敏感数据

Agent 不得读取、输出、摘要或发送：

```text
.env
credential
credentials
password
passwords
secret
secrets
token
tokens
private key
api key
```

即使拥有完整文件权限，也不允许。

---

## 六、语义写入规则

1. 语义必须存进 Workspace Semantic Layer，不能写进项目源码。
2. 每条 Tag / Annotation 必须包含：
   - tag / annotation text
   - rationale
   - provenance
   - actor
   - timestamp
3. Implementation 只能引用真实存在的 File / Symbol ID。
4. Problem 只能由 Human 最终确认。
5. 不删除、不覆盖 Semantic History。
6. 不自动修改 Problem。
7. 不自动裁决 Goal 冲突。
8. 不自动重构代码。

---

## 七、任务记录要求

每次任务结束，至少记录：

```text
调用了哪些 Workspace API
拿到的 Context Item
每条 Item 的 score / reason / token
写入了哪些语义 ID
是否有直接读文件例外
例外原因
未完成事项
```

如果没有任何 Workspace 调用记录，任务不能算通过 Workspace 完成。

---

## 八、发现绕过时怎么处理

如果 Agent 为了方便绕过 Workspace：

1. 任务结果不接受。
2. 要求重新通过 Workspace 执行。
3. 语义写入需要回滚或重做。
4. 记录为 Agent 行为问题。
5. 如果反复发生，后续只给它 Workspace API 权限。

---

## 九、当前边界

这不是 OS 级沙箱。

Agent 仍然拥有完整文件权限，所以它能绕过，只是不应该绕过。  
要实现真正强制，需要后续接入 MCP / Tool 限制或独立进程沙箱。

## 直接创建/修改文件规则

Agent 可以直接创建、修改、删除文件，不需要先经过 Workspace。

但完成后必须调用：

```text
POST /api/agent/command
operation = record_file_change
parameters = {"path": "项目内相对路径"}
```

Workspace 会记录 FileRecorded Event，并更新 File / Hash / FTS / Symbol / Relation。

如果 Agent 直接改了文件却不调用 `record_file_change`，Workspace 状态会过期，任务不算完整完成。

### 批量登记（强烈推荐）

一次改多个文件时，不要逐个调用 `record_file_change`，改用：

```text
POST /api/agent/command
operation = record_file_changes
parameters = {"paths": ["src/a.py", "src/b.py", "tests/test_a.py"]}
```

原因不是"省事"，是**成本**：Agent 的每一步都会把整段历史重新发给模型，所以
"多调用一次"的代价是平方级的。逐个登记会把「维护 Workspace 状态」本身变成主要开销。

同一个模块的语义也应该一次提交，而不是按对象逐个调用：

```text
POST /api/agent/command
operation = declare_module
parameters = {name, function, goal_id, rationale, trigger, gap, response,
              implementations: [{reference_type: "file", reference_id: "src/a.py"}],
              relations: [{source_type: "module", source_id: "$module",
                           relation_type: "depends_on", target_type: "module",
                           target_id: "M-000002", rationale: "..."}]}
```

`declare_module` 是原子的：模块 + 实现绑定 + 关系要么全部成立，要么整条命令被拒绝。
`implementations[].reference_id` 可以直接写项目相对路径；`relations` 里可以用
`"$module"` 指代本次新建的模块，不需要先拿到 module_id。

### 一次声明多个模块 + 依赖方向交给 Workspace 派生

```text
POST /api/agent/command
operation = declare_modules
parameters = {"goal_id": "G-000001", "modules": [ {name, function, rationale, trigger,
              gap, response, implementations: [{reference_type: "file", reference_id: "src/a.py"}]}, ... ]}

POST /api/agent/command
operation = derive_module_relations
parameters = {}
```

**分工**：Agent 写只有它才知道的语义（名称、职责、目标、理由、实现绑定）；
**模块之间的依赖方向是代码事实**，用 `derive_module_relations` 从导入图一次派生，
不要逐条手写 `depends_on`——手写十几条关系就是十几次调用，而每一次调用都要重发整段历史。
派生的边带 `provenance = System`，与人写的关系可区分；它只新增、不删除，
对不上的地方会在事件的 `stale` 字段里报出来。
