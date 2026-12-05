# 运行说明（构建阶段）—— OFF 组

## 你的工作目录

```text
C:\Users\0\Documents\deepseek-harness\default-workspace\PROJECTS\_experiment_sandbox\libflow-ab\off\libflow
```

git 分支：`maintenance/baseline`（仓库已经 `git init`，还没有任何提交）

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
3. 在 `maintenance/baseline` 分支上 `git add -A && git commit`（不要 `--amend`、不要改历史）。
4. 用不超过 500 字汇报：做了什么、目录结构、测试数量、如何验证的、遇到的取舍。

## Workspace

本次**不使用** Workspace。不要调用任何 `/api/agent/*` 接口，不要读写 `DASHBOARD/` 下的任何数据。
