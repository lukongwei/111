"""校验六份运行说明：差异是否**只**落在允许的三个位置。

允许差异：
1. 工作目录（`C:\\dsh-lab\\e1\\run-XX-arm`）
2. 分支名（`e1/off` / `e1/on`）
3. `## Workspace` 之后的整段

其余任何差异都视为装置缺陷（会污染单一变量），直接失败退出。

用法：

    python TASKS/EXPERIMENT_TOOLKIT/validate_e1_addenda.py --dir C:\\dsh-lab\\e1\\addenda
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
import sys

RUN_DIR = re.compile(r"C:\\dsh-lab\\e1\\run-\d{2}-(?:off|on)", re.IGNORECASE)
BRANCH_LINE = re.compile(r"^git 分支：`e1/(?:off|on)`$", re.MULTILINE)


def head(text: str) -> str:
    """取 `## Workspace` 之前的公共部分，并把允许差异归一化掉。"""
    marker = "\n## Workspace\n"
    if marker not in text:
        raise SystemExit("缺少 '## Workspace' 段，无法判定允许差异")
    part = text.split(marker)[0]
    part = RUN_DIR.sub("<WORKDIR>", part)
    part = BRANCH_LINE.sub("git 分支：`<BRANCH>`", part)
    return part


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="校验 E1 运行说明的单一变量")
    parser.add_argument("--dir", default=r"C:\dsh-lab\e1\addenda")
    args = parser.parse_args(argv[1:])

    directory = Path(args.dir)
    manifest_path = directory / "manifest.json"
    if not manifest_path.is_file():
        raise SystemExit(f"找不到清单: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    failures: list[str] = []
    heads: dict[str, str] = {}
    for run in manifest["runs"]:
        path = directory / run["file"]
        text = path.read_text(encoding="utf-8")
        actual = hashlib.sha256(text.encode("utf-8")).hexdigest()
        if actual != run["sha256"]:
            failures.append(f"{run['file']}: sha256 与清单不符（文件被改过）")
        heads[run["file"]] = head(text)
        # 分支名必须与本臂一致
        expected_branch = f"git 分支：`e1/{run['arm']}`"
        if expected_branch not in text:
            failures.append(f"{run['file']}: 分支名不是 {expected_branch}")
        # ON 必须有项目 ID 与端口，OFF 必须没有
        if run["arm"] == "on":
            if run["project"] not in text:
                failures.append(f"{run['file']}: 缺少项目 ID {run['project']}")
            if f"127.0.0.1:{manifest['workspace_port']}" not in text:
                failures.append(f"{run['file']}: 缺少 Workspace 端口")
        else:
            if "127.0.0.1:" in text and "HTTP 服务" not in text:
                failures.append(f"{run['file']}: OFF 组出现了服务地址")
            if run["project"] is not None:
                failures.append(f"{run['file']}: OFF 组不应有项目 ID")

    # 1) 六份的公共部分必须完全一致
    distinct = {value for value in heads.values()}
    if len(distinct) != 1:
        failures.append(f"公共部分出现 {len(distinct)} 种版本（应为 1 种）：")
        files = list(heads)
        base = heads[files[0]]
        for name in files[1:]:
            if heads[name] != base:
                failures.append(f"  {name} 与 {files[0]} 的公共部分不同")

    # 2) ON 的项目 ID 必须各不相同且与清单一致
    projects = [run["project"] for run in manifest["runs"] if run["arm"] == "on"]
    if len(set(projects)) != len(projects):
        failures.append(f"ON 项目 ID 重复: {projects}")

    # 3) Workspace 段：OFF 三份一致、ON 三份除项目 ID 外一致
    off_blocks, on_blocks = set(), set()
    for run in manifest["runs"]:
        text = (directory / run["file"]).read_text(encoding="utf-8")
        block = text.split("\n## Workspace\n", 1)[1]
        if run["arm"] == "off":
            off_blocks.add(block)
        else:
            on_blocks.add(block.replace(run["project"], "<PROJECT>"))
    if len(off_blocks) != 1:
        failures.append(f"OFF 的 Workspace 段有 {len(off_blocks)} 种版本（应为 1 种）")
    if len(on_blocks) != 1:
        failures.append(f"ON 的 Workspace 段除项目 ID 外有 {len(on_blocks)} 种版本（应为 1 种）")

    if failures:
        print("校验失败：")
        for item in failures:
            print("  -", item)
        return 1

    print("校验通过：")
    print(f"  六份文件的公共部分逐字节一致（归一化工作目录与分支名后）")
    print(f"  OFF / ON 的 Workspace 段各自唯一（ON 仅项目 ID 不同）")
    print(f"  ON 项目 ID: {projects}")
    print(f"  端口: {manifest['workspace_port']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
