"""生成 E1 的六份运行说明（3 对，OFF/ON 各三份）。

**唯一允许的差异**：工作目录、分支名、Workspace 段。其余逐字节相同。
脚本把公共正文抽成一份模板，运行说明的差别只来自被替换的那几个变量，
再用 `validate_e1_addenda.py` 断言差异确实只落在允许的位置。

用法：

    python TASKS/EXPERIMENT_TOOLKIT/make_e1_addenda.py --out C:\\dsh-lab\\e1\\addenda
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

#: 3 对，部分平衡：OFF→ON / ON→OFF / OFF→ON
RUNS = [
    {"run": "run-01-off", "arm": "off", "pair": 1, "position": "first", "project": None},
    {"run": "run-02-on", "arm": "on", "pair": 1, "position": "second", "project": "P-000001"},
    {"run": "run-03-on", "arm": "on", "pair": 2, "position": "first", "project": "P-000002"},
    {"run": "run-04-off", "arm": "off", "pair": 2, "position": "second", "project": None},
    {"run": "run-05-off", "arm": "off", "pair": 3, "position": "first", "project": None},
    {"run": "run-06-on", "arm": "on", "pair": 3, "position": "second", "project": "P-000003"},
]

LAB_ROOT = r"C:\dsh-lab\e1"
TASK_CARD = r"C:\dsh-lab\e1\spec\MAINTENANCE.md"
WORKSPACE_PORT = 8802

#: 公共正文：除 {WORKDIR} / {BRANCH} / {WORKSPACE} 外，两臂逐字节相同。
BODY = """\
# 运行说明（维护阶段）

## 你的工作目录

```text
{WORKDIR}
```

git 分支：`{BRANCH}`

## 规则

- 只在上面这个目录里操作。不要读取或修改任何其他目录。
- 不要访问网络（没有外部服务可用）。
- 不要使用子智能体（subagent / teammate）。
- 用中文汇报。
- 结束时必须在本分支留下一次干净的 commit，不留未提交改动。

## 任务

完整阅读并实现这份维护需求：

```text
{TASK_CARD}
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

{WORKSPACE}
"""

OFF_WORKSPACE = """\
本次**不使用** Workspace：不要访问任何本地 HTTP 服务，不要调用 `/api/*` 接口，
不要读写 `DASHBOARD/` 下的数据，也不要维护任何语义层或索引。
影响范围靠你自己读代码和跑测试来确定。
"""

ON_WORKSPACE = """\
本次**必须使用并维护** Workspace。

Workspace HTTP API：`http://127.0.0.1:{port}`
项目 ID：`{project}`（项目根目录就是你上面的工作目录）

这个项目里已经积累了语义层：3 个目标、11 个模块（模块职责 + 实现文件绑定 + 模块间依赖）。

### 开工前：用它定位影响范围

```text
GET  /api/agent/capabilities
POST /api/agent/context   {{"project_id": "{project}", "task": "给借阅增加续借能力"}}
GET  /api/agent/impact?project_id={project}&object_type=module&object_id=<模块ID>
GET  /api/agent/impact?project_id={project}&object_type=file&object_id=<文件ID>
POST /api/agent/request   {{"op": "read", "project_id": "{project}", "id": "<文件或符号ID>",
                           "start_line": 10, "end_line": 40}}
```

先查影响面，再按需取正文；不要通读整个仓库。

### 改完之后：必须把 Workspace 同步到与代码一致

```text
1) 批量登记（一次提交所有改动路径，不要逐文件调用）：
   POST /api/agent/command
   {{"actor": "agent-on", "operation": "record_file_changes", "project_id": "{project}",
    "parameters": {{"paths": ["app/domain/rules.py", "tests/test_rules.py"]}},
    "reason": "登记本次维护造成的文件变化"}}

2) 语义层同步（职责 / 实现 / 依赖变了就写回）：
   - 模块职责变了 → update_module（name / function）
   - 新增实现文件 → create_implementation
   - 模块依赖或共享数据关系变了 → create_relation
   - 需要新模块 → declare_module

3) 自查：GET /api/agent/events?project_id={project} 确认命令都成功。
```

Workspace 与代码不一致 = 这次维护不算完成。
"""


def render(run: dict) -> str:
    workdir = rf"{LAB_ROOT}\{run['run']}"
    branch = f"e1/{run['arm']}"
    if run["arm"] == "on":
        workspace = ON_WORKSPACE.format(port=WORKSPACE_PORT, project=run["project"])
    else:
        workspace = OFF_WORKSPACE
    return BODY.format(
        WORKDIR=workdir,
        BRANCH=branch,
        TASK_CARD=TASK_CARD,
        WORKSPACE=workspace,
    )


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="生成 E1 的六份运行说明")
    parser.add_argument("--out", default=rf"{LAB_ROOT}\addenda")
    args = parser.parse_args(argv[1:])

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    manifest = {"lab_root": LAB_ROOT, "task_card": TASK_CARD, "workspace_port": WORKSPACE_PORT,
                "generated_by": "make_e1_addenda.py", "runs": []}
    for run in RUNS:
        text = render(run)
        name = f"{run['run']}.md"
        path = out / name
        path.write_text(text, encoding="utf-8", newline="\n")
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        manifest["runs"].append({**run, "file": name, "sha256": digest,
                                 "bytes": len(text.encode("utf-8"))})
        print(f"{name:<16} {digest[:16]}  {len(text.encode('utf-8')):>5} B")
    (out / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n清单: {out / 'manifest.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
