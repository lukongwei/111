# 运行说明（维护阶段）—— ON 组

## 你的工作目录

```text
C:\Users\0\Documents\deepseek-harness\default-workspace\PROJECTS\_experiment_sandbox\libflow-ab\on\libflow
```

git 分支：`maintenance/workspace`

## 规则

- 只在上面这个目录里操作。不要读取或修改任何其他项目目录。
- 不要访问网络（没有外部服务可用）。
- 不要使用子智能体（subagent / teammate）。
- 用中文汇报。

## 任务

完整阅读并实现这份维护需求：

```text
C:\Users\0\Documents\deepseek-harness\default-workspace\PROJECTS\_experiment_sandbox\libflow-ab\spec\MAINTENANCE.md
```

一句话：**给 LibFlow 增加"续借"能力**，并保证系统中与借阅状态、查询、统计、
命令行、导入导出相关的功能保持一致。

## 交付

1. 修改代码 `python -m pytest` 全部通过。
2. 手工冒烟：借书 → 续借 → 列表看到续借次数与新的应还日期 → 逾期续借被拒绝 → 导出再导入次数不丢。
3. 在 `maintenance/workspace` 分支上 `git add -A && git commit`（不要 `--amend`、不要改历史）。
4. 用不超过 400 字汇报：改了哪些文件、每个文件为什么必须改、测试结果、如何确定影响范围。

## Workspace（必须使用并维护）

Workspace HTTP API：`http://127.0.0.1:8801`
项目 ID：`P-000015`（项目根目录就是你上面的工作目录）

这个项目的 Workspace 里**已经积累了语义层**（模块、职责、实现绑定、模块间依赖关系）。

### 开工前：用它来定位影响范围

```text
GET  /api/agent/capabilities
POST /api/agent/context   {"project_id": "P-000015", "task": "给借阅增加续借能力"}
GET  /api/agent/impact?project_id=P-000015&object_type=module&object_id=<模块ID>
GET  /api/agent/impact?project_id=P-000015&object_type=file&object_id=<文件ID>
POST /api/agent/request   {"op": "read", "project_id": "P-000015", "id": "<文件或符号ID>",
                           "start_line": 10, "end_line": 40}
```

先用影响查询找出"改这里会波及哪些模块"，再按需取正文，不要通读整个仓库。

### 改完之后：必须把 Workspace 同步到与代码一致

```text
1) 批量登记文件变化（一次提交所有改动过的路径，不要逐文件调用）：
   POST /api/agent/command
   {"actor": "agent-on", "operation": "record_file_changes", "project_id": "P-000015",
    "parameters": {"paths": ["app/domain/rules.py", "tests/test_rules.py", ...]},
    "reason": "登记本次维护造成的文件变化"}

2) 语义层同步：这次需求改变了模块的职责与依赖（例如新的规则、续借次数要落库、
   统计口径变化），必须把变化写回 Workspace：
   - 模块职责变了 → update_module（name / function）
   - 新增了实现文件 → create_implementation + bind_implementation
   - 模块间依赖或共享数据关系变了 → create_relation
   - 需要新增模块 → declare_module

3) 自查：GET /api/agent/events?project_id=P-000015 确认命令都成功。
```

命令参数说明见 Workspace 仓库的 `DASHBOARD/backend/KERNEL_API.md`。
**Workspace 与代码不一致 = 这次维护不算完成。**
