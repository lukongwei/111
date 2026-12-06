"""生成 E3 对照实验的两份运行说明：唯一变量 = 正文怎么读。

两臂相同：任务卡、规则、交付、Workspace 段、任务级 session、定位方式（先 `/api/agent/map`）。
唯一差异：拿到地图之后，"正文"是经网关按窗口取，还是本地整文件读。

用法：

    python TASKS/EXPERIMENT_TOOLKIT/make_e3_addenda.py --out C:\\dsh-lab\\e3\\addenda
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

import make_e1_addenda as base  # noqa: E402

LAB_ROOT = r"C:\dsh-lab\e1"
TASK_CARD = r"C:\dsh-lab\e1\spec\MAINTENANCE.md"
PORT = base.WORKSPACE_PORT

RUNS = [
    {"run": "run-21-read-gateway", "arm": "gateway", "project": "P-000008",
     "session": "e3:run-21-read-gateway"},
    {"run": "run-22-read-local", "arm": "local", "project": "P-000009",
     "session": "e3:run-22-read-local"},
]

COMMON_TAIL = """\
## 定位（两臂相同）

开工先用一次地图拿到候选：

```text
POST http://127.0.0.1:{port}/api/agent/map
{{"project_id": "{project}", "task": "给借阅增加续借能力", "max_files": 8}}
```

返回 `files[]`：每个文件的 `path`、`why`、`symbols[]`（符号名@行号）。
**行号只当提示**（索引时刻的位置），真实内容以磁盘为准。

## 任务会话（两臂相同）

本任务的所有 Workspace 请求都要带任务级会话，便于按任务记账：

```text
"session": "{session}"
```

## 正文怎么读

{reading}
"""

GATEWAY_READING = """\
正文一律**经网关按窗口批量取**，不要用本地 read 工具打开源码文件：

```text
POST http://127.0.0.1:{port}/api/agent/request
{{"op": "read", "project_id": "{project}", "session": "{session}",
 "targets": [
   {{"id": "<文件ID>", "windows": [{{"start_line": 10, "end_line": 40}}]}},
   {{"id": "<文件ID>", "start_line": 60, "end_line": 90}}
 ]}}
```

一次最多 8 个对象、每个最多 8 段窗口；同一段内容本任务只会下发一次，重复请求会返回
`already_delivered`（说明你已经拿到过，直接沿用之前的正文）。
"""

LOCAL_READING = """\
正文一律**用本地 read 工具按整个文件读**，保持文件完整性；不要按行窗口切碎：

- 只读地图里列出的文件；不要通读整个仓库。
- 一个文件读一次，读完整；需要确认细节时再看一遍对应函数即可。
- 不要为了"精确"去调网关取正文；网关只用来定位和同步。

```text
read C:\\dsh-lab\\e1\\<你的工作目录>\\<地图里的相对路径>
```
"""


def render(run: dict) -> str:
    workdir = rf"{LAB_ROOT}\{run['run']}"
    workspace = base.ON_WORKSPACE.format(port=PORT, project=run["project"])
    reading = (GATEWAY_READING if run["arm"] == "gateway" else LOCAL_READING).format(
        port=PORT, project=run["project"], session=run["session"],
    )
    body = base.BODY.format(
        WORKDIR=workdir, BRANCH="e3/on", TASK_CARD=TASK_CARD, WORKSPACE=workspace + "\n" +
        COMMON_TAIL.format(port=PORT, project=run["project"], session=run["session"],
                           reading=reading),
    )
    return body


def without_reading_section(text: str) -> str:
    """去掉"正文怎么读"这一节，用于断言其余部分逐字节相同。"""

    marker = "\n## 正文怎么读\n"
    head, _, tail = text.partition(marker)
    if not _:
        raise SystemExit("缺少 '## 正文怎么读' 段")
    # 尾部是 reading block，到下一个 '## ' 或文件结尾为止
    rest = tail.split("\n## ", 1)[1] if "\n## " in tail else ""
    return head + ("\n## " + rest if rest else "")


def normalize(text: str, run: dict) -> str:
    return (text
            .replace(rf"{LAB_ROOT}\{run['run']}", "<WORKDIR>")
            .replace(run["project"], "<PROJECT>")
            .replace(run["session"], "<SESSION>"))


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="生成 E3 对照运行说明")
    parser.add_argument("--out", default=r"C:\dsh-lab\e3\addenda")
    args = parser.parse_args(argv[1:])

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    manifest = {"lab_root": LAB_ROOT, "task_card": TASK_CARD, "port": PORT, "runs": []}
    common_versions: dict[str, str] = {}

    for run in RUNS:
        text = render(run)
        name = f"{run['run']}.md"
        (out / name).write_text(text, encoding="utf-8", newline="\n")
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        manifest["runs"].append({**run, "file": name, "sha256": digest})
        common_versions[run["run"]] = normalize(without_reading_section(text), run)
        print(f"{name:<26}{digest[:16]}  {len(text):>5} 字符")

    (out / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    values = set(common_versions.values())
    if len(values) != 1:
        print("\n校验失败：除『正文怎么读』以外的内容不一致")
        first, second = list(common_versions.items())
        for a, b in zip(common_versions[first[0]].splitlines(),
                        common_versions[second[0]].splitlines()):
            if a != b:
                print("  差异：", repr(a), "vs", repr(b))
                break
        return 1
    print("\n校验通过：两臂除『正文怎么读』一节外逐字节一致。")
    print(f"清单: {out / 'manifest.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
