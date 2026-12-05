# 本次运行说明 —— ON 组

## 你的工作目录

```text
C:\Users\0\Documents\deepseek-harness\default-workspace\PROJECTS\_experiment_sandbox\minitaskflow-ab\on\minitaskflow
```

git 分支：`maintenance/workspace`

## 规则

- 只在上面这个目录里操作。不要读取或修改任何其他项目目录。
- 不要访问网络（没有外部服务可用）。
- 不要使用子智能体（subagent / teammate）。
- 不要修改这个项目之外的任何文件；本任务只涉及项目自身。
- 用中文汇报。

## 任务

完整阅读并完成任务卡：

```text
C:\Users\0\Documents\deepseek-harness\default-workspace\PROJECTS\_experiment_sandbox\minitaskflow-ab\TASK.md
```

一句话概括：**增加一种新的任务状态，使用户能够表示"暂时无法继续处理"的任务，
并确保系统中与任务状态相关的功能保持一致。**

## 交付

1. 修改代码，使任务卡的全部要求成立。
2. 在项目根目录运行 `python -m pytest`，必须全部通过。
3. 手工冒烟一次命令行：创建任务 → 置为新状态 → 查询/过滤 → 查看统计。
4. 在 `maintenance/workspace` 分支上 `git add -A && git commit`（不要 `--amend`、不要改历史）。
5. 汇报（不超过 400 字）：改了哪些文件、每个文件为什么必须改、测试结果、
   你是如何确定"影响范围"的。

## Workspace（必须使用，并且必须维护）

Workspace HTTP API 根地址：`http://127.0.0.1:8799`
项目 ID：`P-000014`，项目根目录就是你上面的工作目录。

### 开工前：用它来定位影响范围

```text
GET  /api/agent/capabilities
POST /api/agent/context      {"project_id": "P-000014", "task": "增加一种任务状态"}
GET  /api/agent/impact?project_id=P-000014&object_type=module&object_id=<模块ID>
GET  /api/agent/impact?project_id=P-000014&object_type=file&object_id=<文件ID>
POST /api/agent/request      {"op": "read", "project_id": "P-000014", "id": "<文件或符号ID>",
                              "start_line": 10, "end_line": 40}
```

当前 Workspace 里已维护的模块（模块 ID 用于上面的 impact 查询）：

```text
domain.enums                  M-000010      repositories.task_repository   M-000014
domain.task                   M-000011      services.task_service          M-000015
domain.rules                  M-000012      services.query_service         M-000016
storage.sqlite                M-000013      statistics.task_statistics     M-000017
import_export.json_io         M-000018      cli                            M-000019
```

先看影响候选，再决定要读哪些文件；`/api/agent/request` 用来按需取正文，不要通读整个仓库。

### 改完之后：必须把 Workspace 同步到与代码一致

```text
POST /api/agent/command
{"actor": "agent-on", "operation": "record_file_changes", "project_id": "P-000014",
 "parameters": {"paths": ["<所有你新增/修改过的项目相对路径>"]},
 "reason": "登记本次维护对文件造成的变化"}

POST /api/agent/command
{"actor": "agent-on", "operation": "update_module", "project_id": "P-000014",
 "parameters": {"module_id": "M-000010", "function": "<更新后的职责描述>"},
 "reason": "把本次状态变更反映到模块语义"}

POST /api/agent/command      # 需要新增/修正模块间关系时
{"actor": "agent-on", "operation": "create_relation", "project_id": "P-000014",
 "parameters": {"source_type": "module", "source_id": "M-000010",
                "relation_type": "depends_on", "target_type": "module",
                "target_id": "M-000011", "rationale": "..."},
 "reason": "..."}

GET  /api/agent/events?project_id=P-000014     # 自查写入是否成功
```

可用命令与参数以 `GET /api/agent/capabilities` 的 `command_operations` 为准；
命令参数说明在 Workspace 仓库的 `DASHBOARD/backend/KERNEL_API.md`。

**Workspace 与代码不一致 = 这次维护不算完成。**
