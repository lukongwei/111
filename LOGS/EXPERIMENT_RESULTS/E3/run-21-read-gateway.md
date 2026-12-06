# 运行说明（维护阶段）

## 你的工作目录

```text
C:\dsh-lab\e1\run-21-read-gateway
```

git 分支：`e3/on`

## 规则

- 只在上面这个目录里操作。不要读取或修改任何其他目录。
- 不要访问网络（没有外部服务可用）。
- 不要使用子智能体（subagent / teammate）。
- 用中文汇报。
- 结束时必须在本分支留下一次干净的 commit，不留未提交改动。

## 任务

完整阅读并实现这份维护需求：

```text
C:\dsh-lab\e1\spec\MAINTENANCE.md
```

一句话：**给 LibFlow 增加"续借"能力**，并保证系统中与借阅状态、查询、统计、
命令行、导入导出相关的功能保持一致。

先自己把项目读懂，再动手。

## 交付

1. 修改代码后 `python -m pytest` 全部通过。
2. 手工冒烟：借书 → 续借 → 列表里看到续借次数与顺延后的应还日期 → 逾期续借被拒绝
   → 续借到上限后再续借被拒绝 → 导出再导入次数不丢。
3. 在本分支 `git add -A && git commit`（不要 `--amend`、不要改历史）。
4. 用不超过 400 字汇报：改了哪些文件、每个文件为什么必须改、测试结果、如何确定影响范围。

## Workspace

本次**必须使用并维护** Workspace。

Workspace HTTP API：`http://127.0.0.1:8802`
项目 ID：`P-000008`（项目根目录就是你上面的工作目录）

这个项目里已经积累了语义层：3 个目标、11 个模块（模块职责 + 实现文件绑定 + 模块间依赖）。

### 开工前：用它定位影响范围

```text
GET  /api/agent/capabilities
POST /api/agent/context   {"project_id": "P-000008", "task": "给借阅增加续借能力"}
GET  /api/agent/impact?project_id=P-000008&object_type=module&object_id=<模块ID>
GET  /api/agent/impact?project_id=P-000008&object_type=file&object_id=<文件ID>
POST /api/agent/request   {"op": "read", "project_id": "P-000008", "id": "<文件或符号ID>",
                           "start_line": 10, "end_line": 40}
```

先查影响面，再按需取正文；不要通读整个仓库。

### 改完之后：必须把 Workspace 同步到与代码一致

```text
1) 批量登记（一次提交所有改动路径，不要逐文件调用）：
   POST /api/agent/command
   {"actor": "agent-on", "operation": "record_file_changes", "project_id": "P-000008",
    "parameters": {"paths": ["app/domain/rules.py", "tests/test_rules.py"]},
    "reason": "登记本次维护造成的文件变化"}

2) 语义层同步（职责 / 实现 / 依赖变了就写回）：
   - 模块职责变了 → update_module（name / function）
   - 新增实现文件 → create_implementation
   - 模块依赖或共享数据关系变了 → create_relation
   - 需要新模块 → declare_module

3) 自查：GET /api/agent/events?project_id=P-000008 确认命令都成功。
```

Workspace 与代码不一致 = 这次维护不算完成。

## 定位（两臂相同）

开工先用一次地图拿到候选：

```text
POST http://127.0.0.1:8802/api/agent/map
{"project_id": "P-000008", "task": "给借阅增加续借能力", "max_files": 8}
```

返回 `files[]`：每个文件的 `path`、`why`、`symbols[]`（符号名@行号）。
**行号只当提示**（索引时刻的位置），真实内容以磁盘为准。

## 任务会话（两臂相同）

本任务的所有 Workspace 请求都要带任务级会话，便于按任务记账：

```text
"session": "e3:run-21-read-gateway"
```

## 正文怎么读

正文一律**经网关按窗口批量取**，不要用本地 read 工具打开源码文件：

```text
POST http://127.0.0.1:8802/api/agent/request
{"op": "read", "project_id": "P-000008", "session": "e3:run-21-read-gateway",
 "targets": [
   {"id": "<文件ID>", "windows": [{"start_line": 10, "end_line": 40}]},
   {"id": "<文件ID>", "start_line": 60, "end_line": 90}
 ]}
```

一次最多 8 个对象、每个最多 8 段窗口；同一段内容本任务只会下发一次，重复请求会返回
`already_delivered`（说明你已经拿到过，直接沿用之前的正文）。


