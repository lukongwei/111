"""生成 E3 黑箱对照的运行说明（ON = 自动化同步，OFF = 无 Workspace）。

2026-12-06 由 lead 会话维护，独立于 `make_e3_addenda.py`（另一个会话在改那份，
不覆盖以免互相踩）。设计与验收：

- 两臂同起点（commit 93dee52 / 树哈希 df679e438b9e），同一任务卡、同一交付标准；
- 唯一变量是"有没有 Workspace 可用"，且**不给接口配方**（黑箱）；
- ON 臂额外说明**同步已自动化**：commit 后钩子登记文件并派生依赖，不需要手工记账；
- 允许差异只有：工作目录、`## 环境` 段。其余逐字节一致。

用法：

    python TASKS/EXPERIMENT_TOOLKIT/make_e3_control_addenda.py --out C:\\dsh-lab\\e3\\addenda-control
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

LAB_ROOT = r"C:\dsh-lab\e1"
TASK_CARD = r"C:\dsh-lab\e1\spec\MAINTENANCE.md"
PORT = 8803

RUNS = [
    {"run": "run-21-read-gateway", "arm": "off", "project": None},
    {"run": "run-22-read-local", "arm": "on", "project": "P-000001"},
]

BODY = """\
# 运行说明（维护阶段）

## 你的工作目录

```text
{WORKDIR}
```

git 分支：`e3/on`

## 规则

- 只在上面这个目录里操作。不要读取或修改任何其他目录。
- 不要访问外部网络（没有外部服务可用）。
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
4. 用不超过 400 字汇报：改了哪些文件、每个文件为什么必须改、测试结果、如何确定影响范围；
   并单独写一行：本次读了多少个文件、大约多少行、有没有重复读同一段。

## 环境

{ENV}
"""

ENV = {
    "on": """\
你的机器上有一个本地 Workspace 服务：`http://127.0.0.1:8803`。

- 它托管了你这个项目（项目号 `P-000001`，项目根目录就是你上面的工作目录）。
- 它有什么接口、怎么调，**自己查**（从 `GET /api/agent/capabilities` 开始）。
- **同步是自动的**：`git commit` 之后钩子会登记改动文件并派生模块依赖，
  你**不需要**手工调用 `record_file_change(s)` 或 `derive_module_relations`。
- 只有"模块职责/名称确实变了"这种需要判断的语义，才值得手动 `update_module`。
""",
    "off": """\
本机没有提供额外的项目服务。不要访问任何本地 HTTP 服务或 `/api/*` 接口。
影响范围靠你自己读代码和跑测试来确定。
""",
}


def render(run: dict) -> str:
    return BODY.format(
        WORKDIR=rf"{LAB_ROOT}\{run['run']}",
        TASK_CARD=TASK_CARD,
        ENV=ENV[run["arm"]],
    )


def normalized(text: str) -> str:
    text = re.sub(r"C:\\dsh-lab\\e1\\run-\d{2}-[a-z-]+", "<WORKDIR>", text)
    marker = "\n## 环境\n"
    if marker in text:
        text = text.split(marker, 1)[0]
    return text


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="生成 E3 黑箱对照运行说明")
    parser.add_argument("--out", default=r"C:\dsh-lab\e3\addenda-control")
    args = parser.parse_args(argv[1:])

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    manifest = {
        "task_card": TASK_CARD, "port": PORT, "branch": "e3/on",
        "design": "黑箱 ON/OFF：ON 只给环境事实 + 自动同步说明，不给接口配方",
        "note": "目录名 run-21/run-22 是遗留命名，与处理无关",
        "runs": [],
    }
    for run in RUNS:
        text = render(run)
        name = f"{run['run']}.md"
        (out / name).write_text(text, encoding="utf-8", newline="\n")
        manifest["runs"].append({
            **run, "file": name,
            "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "bytes": len(text.encode("utf-8")),
        })
        print(f"{name:<24}{manifest['runs'][-1]['sha256'][:16]}  {manifest['runs'][-1]['bytes']:>5} B  arm={run['arm']}")

    failures: list[str] = []
    heads = {}
    for run in RUNS:
        text = (out / f"{run['run']}.md").read_text(encoding="utf-8")
        heads[run["run"]] = normalized(text)
        env = text.split("\n## 环境\n", 1)[1]
        if run["arm"] == "on":
            if f"127.0.0.1:{PORT}" not in env or run["project"] not in env:
                failures.append(f"{run['run']}: ON 臂缺少服务地址或项目号")
            if "/api/agent/request" in text or "/api/agent/command" in text:
                failures.append(f"{run['run']}: ON 臂出现了接口配方（黑箱要求不给）")
        elif f":{PORT}" in text or "P-0000" in text:
            failures.append(f"{run['run']}: OFF 臂泄露了 Workspace 信息")
    if len(set(heads.values())) != 1:
        failures.append("两份运行说明在归一化后不一致")

    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    if failures:
        print("\n校验失败：")
        for item in failures:
            print("  -", item)
        return 1
    print("\n校验通过：公共正文逐字节一致，唯一变量是『环境』段。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
