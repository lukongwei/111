# 本次运行说明 —— OFF 组

## 你的工作目录

```text
C:\Users\0\Documents\deepseek-harness\default-workspace\PROJECTS\_experiment_sandbox\minitaskflow-ab\off\minitaskflow
```

git 分支：`maintenance/baseline`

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
4. 在 `maintenance/baseline` 分支上 `git add -A && git commit`（不要 `--amend`、不要改历史）。
5. 汇报（不超过 400 字）：改了哪些文件、每个文件为什么必须改、测试结果、
   你是如何确定"影响范围"的。

## Workspace

本次**不使用** Workspace。不要调用任何 `/api/agent/*` 接口，不要读写 `DASHBOARD/` 下的任何数据。
影响范围完全靠你自己读代码、跑测试来确定。
