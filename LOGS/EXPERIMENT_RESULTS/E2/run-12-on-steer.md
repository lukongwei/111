# 运行说明（维护阶段）

## 你的工作目录

```text
C:\dsh-lab\e1\run-12-on-steer
```

git 分支：`e2/on`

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
项目 ID：`P-000005`（项目根目录就是你上面的工作目录）

这个项目里已经积累了语义层：3 个目标、11 个模块（模块职责 + 实现文件绑定 + 模块间依赖）。

### 开工前：用它定位影响范围

```text
GET  /api/agent/capabilities
POST /api/agent/context   {"project_id": "P-000005", "task": "给借阅增加续借能力"}
GET  /api/agent/impact?project_id=P-000005&object_type=module&object_id=<模块ID>
GET  /api/agent/impact?project_id=P-000005&object_type=file&object_id=<文件ID>
POST /api/agent/request   {"op": "read", "project_id": "P-000005", "id": "<文件或符号ID>",
                           "start_line": 10, "end_line": 40}
```

先查影响面，再按需取正文；不要通读整个仓库。

### 改完之后：必须把 Workspace 同步到与代码一致

```text
1) 批量登记（一次提交所有改动路径，不要逐文件调用）：
   POST /api/agent/command
   {"actor": "agent-on", "operation": "record_file_changes", "project_id": "P-000005",
    "parameters": {"paths": ["app/domain/rules.py", "tests/test_rules.py"]},
    "reason": "登记本次维护造成的文件变化"}

2) 语义层同步（职责 / 实现 / 依赖变了就写回）：
   - 模块职责变了 → update_module（name / function）
   - 新增实现文件 → create_implementation
   - 模块依赖或共享数据关系变了 → create_relation
   - 需要新模块 → declare_module

3) 自查：GET /api/agent/events?project_id=P-000005 确认命令都成功。
```

Workspace 与代码不一致 = 这次维护不算完成。

## 读取纪律
按下面的顺序与限额工作。目标不是查得多，而是**读得少、读得准**。

**1. 先定问题，再读代码。**
每次读文件前，先写一句你要确认什么（例如"续借上限在哪个常量里"）。读到能回答它就停。

**2. 只读窗口，不读整文件。**
- 单次读取不超过 **80 行**；需要更多时，分段读并说明每一段要回答什么。
- 先用符号/搜索定位，再按行号区间取正文，不要整文件通读。
- 同一段内容**不读第二遍**；已经读过的结论写进你的计划，不要重复取。

**3. 用索引定位，而不是用眼睛扫。**
- 先用 Workspace 的影响面/上下文拿到候选（它已经验证过的东西不要重新读一遍来确认）。
- `context` 返回的条目如果带 `_budget.truncated: true`，说明正文被压缩过：按它的引用精确回取你要的那几行，**不要重新拉整包**。

**4. 合并操作。**
- 改动一次做完，不要"改一处-跑一次-改一处"。
- 文件变化**一次批量登记**，语义同步一次提交。
- 测试先只跑受影响的文件，最后再跑一次全量。

**5. 验证聚焦。**
只验证与本次改动直接相关的行为；不相关的既有行为用全量测试兜底，不要逐个手工复验。

**报告里额外写一行**：本次读了多少个文件、大约多少行、有没有重复读同一段。

