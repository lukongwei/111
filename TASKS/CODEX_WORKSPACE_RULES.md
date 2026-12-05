# Agent Workspace 协作规则（温和但明确）

目标：让 AI 优先通过 AI Workspace 获取项目信息、组织上下文和写入语义；不因为直接读文件更方便而绕过 Workspace，但也不把 Agent 限制成完全不能判断的机器。

## 一、Workspace 优先原则

1. 只要 Workspace 可用，项目信息读取默认先走：
   - `/api/agent/capabilities`
   - `/api/agent/context`
   - `/api/agent/request`
2. 先让 ContextEngine 选择上下文，再决定是否需要补充信息。
3. 不能因为直接打开文件更快直接 SQLite 更顺手而跳过 Workspace。

## 二、允许的例外

以下情况允许直接读取项目文件作为补充：

- Workspace 服务无法启动或不可用
- Workspace API 无法提供所需细节
- 需要校验 Workspace 返回结果是否正确
- 需要确认某条语义是否绑定到真实文件 / Symbol

但必须：

1. 在任务记录里说明为什么 Workspace 不够。
2. 优先只读，禁止修改源码。
3. 不读取敏感文件（`.env`、key、password、token、credential 等）。
4. 不跳过 Gateway 访问其他项目。
5. 不把直接读取作为默认路径。

## 三、必须硬性遵守的部分

以下内容无论是否方便，都必须走 Workspace：

- 语义写入
- Goal / Module / Tag / Annotation / Relation 创建和更新
- Problem 变更
- 项目扫描
- 代码索引
- 跨项目查询
- 敏感文件访问

语义写入只能通过：

```text
POST /api/console/projects/{project_id}/semantic/goals
POST /api/console/projects/{project_id}/semantic/modules
POST /api/console/projects/{project_id}/semantic/tags
POST /api/console/projects/{project_id}/semantic/annotations
POST /api/console/projects/{project_id}/semantic/relations
PUT  /api/console/projects/{project_id}/semantic/tags/{tag_id}
PUT  /api/console/projects/{project_id}/semantic/annotations/{annotation_id}
```

禁止：

- 直接写 SQLite 语义表
- 直接修改项目源码
- 伪造 File / Symbol / Relation ID
- 删除语义历史

## 四、Agent 需要留下的记录

每次任务结束时，至少要能说明：

```text
调用了哪些 Workspace API
拿到的 Context Item 有哪些
每条 Item 的 score / reason / token
写入了哪些语义对象
是否有例外直接读文件，原因是什么
```

如果没有任何 Workspace 调用记录，任务不能视为通过 Workspace 完成。

## 五、启动 Workspace

优先：

```text
C:\Users\0\Desktop\启动 AI Workspace.bat
```

手动：

```powershell
cd C:\Users\0\Documents\deepseek-harness\default-workspace
python -m DASHBOARD.backend --port 8765
```

如果端口被占用，启动文件会自动选择空闲端口。

## 六、处罚方式

如果 Agent 为了方便绕过 Workspace：

1. 任务结果不接受。
2. 要求重新通过 Workspace 执行。
3. 语义写入需要回滚或重做。
4. 如果反复绕过，后续只给它 Workspace API 权限。

## 七、当前边界

这不是 OS 级沙箱。

Agent 仍然拥有完整文件权限，所以它能绕过，只是不应该绕过。  
要实现真正强制，需要后续接入 MCP / Tool 限制或独立进程沙箱。

---

完整行为规则见：`TASKS/AGENT_BEHAVIOR_RULES.md`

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
