# 运行说明（维护阶段）—— 同一个代码库的"无 Workspace"对照臂

> 这一臂与 ON 组**代码起点完全相同**（同一分支同一提交），唯一差别是：
> ON 组使用并维护 Workspace，本臂不使用。

## 你的工作目录

```text
C:\Users\0\Documents\deepseek-harness\default-workspace\PROJECTS\_experiment_sandbox\libflow-ab\on-bare\libflow
```

git 分支：`maintenance/bare`

## 规则

- 只在上面这个目录里操作。不要读取或修改任何其他项目目录
  （特别是不要碰 `...\libflow-ab\on\` 与 `...\libflow-ab\off\`）。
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

代码与文档都在你的工作目录里，先自己把项目读懂，再动手。

## 交付

1. 修改代码 `python -m pytest` 全部通过。
2. 手工冒烟：借书 → 续借 → 列表看到续借次数与新的应还日期 → 逾期续借被拒绝 → 导出再导入次数不丢。
3. 在 `maintenance/bare` 分支上 `git add -A && git commit`（不要 `--amend`、不要改历史）。
4. 用不超过 400 字汇报：改了哪些文件、每个文件为什么必须改、测试结果、如何确定影响范围。

## Workspace

本次**不使用** Workspace。不要调用任何 `/api/agent/*` 接口，不要读写 `DASHBOARD/` 下的任何数据。
影响范围靠你自己读代码来确定。
