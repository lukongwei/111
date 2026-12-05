# 运行说明（构建阶段）—— ON 组

## 你的工作目录

```text
C:\Users\0\Documents\deepseek-harness\default-workspace\PROJECTS\_experiment_sandbox\libflow-ab\on\libflow
```

git 分支：`maintenance/workspace`（仓库已经 `git init`，还没有任何提交）

## 规则

- 只在上面这个目录里操作。不要读取或修改任何其他项目目录。
- 不要访问网络（没有外部服务可用）。
- 不要使用子智能体（subagent / teammate）。
- 用中文汇报。

## 任务

完整阅读并按规格从零构建项目：

```text
C:\Users\0\Documents\deepseek-harness\default-workspace\PROJECTS\_experiment_sandbox\libflow-ab\spec\SPEC.md
```

规格就是需求：LibFlow 本地图书借阅管理系统（Python + SQLite + CLI + pytest）。
按规格里的目录结构、业务规则、功能要求、文档要求执行。

## 交付

1. 项目可运行：`python -m app.cli --help` 正常；`python -m pytest` 全部通过。
2. 手工冒烟一次：加书 → 加会员 → 借书 → 查列表 → 还书 → 统计 → 导出再导入。
3. 在 `maintenance/workspace` 分支上 `git add -A && git commit`（不要 `--amend`、不要改历史）。
4. 用不超过 500 字汇报：做了什么、目录结构、测试数量、如何验证的、遇到的取舍。

## Workspace（必须使用并维护）

Workspace HTTP API：`http://127.0.0.1:8801`
项目 ID：`P-000015`（项目根目录就是你上面的工作目录）

```text
GET  /api/agent/capabilities          看有哪些能力与命令
GET  /api/agent/events?project_id=P-000015
GET  /api/agent/impact?project_id=P-000015&object_type=module&object_id=<模块ID>
POST /api/agent/command               执行 Workspace Kernel 命令
```

**这个项目的语义层目前是空的，需要你在构建过程中自己写出来。**
只写代码、不写语义，这次工作就不算完成。

### 要求 1：边做边登记文件变化（批量，不要逐文件）

每完成一批文件改动，用**一条**命令登记这一批路径：

```json
POST /api/agent/command
{"actor": "agent-on", "operation": "record_file_changes", "project_id": "P-000015",
 "parameters": {"paths": ["app/domain/rules.py", "tests/test_rules.py"]},
 "reason": "登记本批次新增/修改的文件"}
```

### 要求 2：为每个模块写语义（本次重点）

```text
1) 先用 create_goal 建立 1～3 个目标（这个系统要解决什么问题），记下返回的 goal_id。
2) 每个模块提交一次 declare_module：
   - name / function：模块名与它负责什么
   - goal_id：它服务于哪个目标
   - rationale / trigger / gap / response：为什么需要它、什么时候用到、
     缺了它会怎样、它怎么解决
   - implementations：绑定该模块的实现文件**与对应测试文件**，
     reference_id 直接写项目相对路径（系统会自动解析成 File ID）
   - relations：模块之间**真实的依赖关系**
       * 一个模块调用/导入另一个模块 → relation_type = "depends_on"
       * 不互相调用但共享同一份数据或仓储 → relation_type = "shares_data_with"
       * 指向本次新建的模块用 "$module"，指向已有模块用它的 module_id
3) 依赖方向必须与代码真实一致（谁依赖谁），这是你的责任。
```

`declare_module` 是一条原子命令（模块 + 实现绑定 + 关系一起提交，失败整体回滚）。
命令参数说明见 Workspace 仓库的 `DASHBOARD/backend/KERNEL_API.md`。

### 要求 3：收尾自查

- `GET /api/agent/events?project_id=P-000015` 确认命令都成功；
- 随机挑 2 个模块做一次 `GET /api/agent/impact?...&object_type=module&object_id=<模块ID>`，
  确认能推出合理的下游模块；如果不合理，修正你的关系后再查一次。
