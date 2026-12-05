"""生成 E2 的四份运行说明（on vs on-steer，唯一变量是"读取纪律"那段）。

为什么要新的生成器：E2 要回答"一段指导文本能不能让 Agent 少读代码"，
所以两份运行说明**必须只差这一段**。复用 E1 的公共正文，避免两份模板各自漂移。

用法：

    python TASKS/EXPERIMENT_TOOLKIT/make_e2_addenda.py --out C:\\dsh-lab\\e2\\addenda
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

import make_e1_addenda as base  # noqa: E402

LAB_ROOT = r"C:\dsh-lab\e1"
TASK_CARD = r"C:\dsh-lab\e1\spec\MAINTENANCE.md"
STEERING_FILE = (Path(__file__).resolve().parents[1]
                 / "EXPERIMENT_PROMPTS" / "E2_STEERING.md")

#: on → on-steer → on-steer → on（顺序部分平衡）
RUNS = [
    {"run": "run-11-on", "arm": "on", "project": "P-000004", "pair": 1, "position": "first"},
    {"run": "run-12-on-steer", "arm": "on-steer", "project": "P-000005", "pair": 1, "position": "second"},
    {"run": "run-13-on-steer", "arm": "on-steer", "project": "P-000006", "pair": 2, "position": "first"},
    {"run": "run-14-on", "arm": "on", "project": "P-000007", "pair": 2, "position": "second"},
]


def steering_section() -> str:
    """只取 E2_STEERING.md 里 `## 读取纪律` 之后的部分。"""

    text = STEERING_FILE.read_text(encoding="utf-8")
    marker = "\n## 读取纪律\n"
    if marker not in text:
        raise SystemExit(f"{STEERING_FILE} 缺少 '## 读取纪律' 段")
    return "## 读取纪律\n" + text.split(marker, 1)[1].strip() + "\n"


def render(run: dict) -> str:
    workdir = rf"{LAB_ROOT}\{run['run']}"
    workspace = base.ON_WORKSPACE.format(port=base.WORKSPACE_PORT, project=run["project"])
    if run["arm"] == "on-steer":
        workspace = workspace.rstrip("\n") + "\n\n" + steering_section()
    return base.BODY.format(
        WORKDIR=workdir,
        BRANCH="e2/on",
        TASK_CARD=TASK_CARD,
        WORKSPACE=workspace,
    )


def public_part(text: str) -> str:
    """`## Workspace` 之前的公共正文，把工作目录归一化掉。"""

    head = text.split("\n## Workspace\n", 1)[0]
    return re.sub(r"C:\\dsh-lab\\e1\\run-\d+-(?:on-steer|on)", "<WORKDIR>", head)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="生成 E2 运行说明")
    parser.add_argument("--out", default=r"C:\dsh-lab\e2\addenda")
    args = parser.parse_args(argv[1:])

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    manifest = {"lab_root": LAB_ROOT, "task_card": TASK_CARD,
                "branch": "e2/on", "runs": []}
    heads: dict[str, str] = {}
    workspaces: dict[str, str] = {}

    for run in RUNS:
        text = render(run)
        name = f"{run['run']}.md"
        (out / name).write_text(text, encoding="utf-8", newline="\n")
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        manifest["runs"].append({**run, "file": name, "sha256": digest})
        heads[run["run"]] = public_part(text)
        workspaces[run["run"]] = text.split("\n## Workspace\n", 1)[1].replace(
            run["project"], "<PROJECT>")
        has_steering = "## 读取纪律" in text
        print(f"{name:<22}{digest[:16]}  {len(text):>5} B  读取纪律={'有' if has_steering else '无'}")

    failures = []
    if len(set(heads.values())) != 1:
        failures.append("公共正文不一致")
    # Workspace 段：同臂内必须一致；跨臂只允许差一个"读取纪律"段。
    by_arm: dict[str, set[str]] = {}
    for run in RUNS:
        by_arm.setdefault(run["arm"], set()).add(workspaces[run["run"]])
    if len(by_arm.get("on", set())) != 1:
        failures.append("on 两臂的 Workspace 段不一致")
    if len(by_arm.get("on-steer", set())) != 1:
        failures.append("on-steer 两臂的 Workspace 段不一致")
    if len(by_arm.get("on", set())) == 1 and len(by_arm.get("on-steer", set())) == 1:
        plain = next(iter(by_arm["on"]))
        steered = next(iter(by_arm["on-steer"]))
        expected = plain.rstrip("\n") + "\n\n" + steering_section()
        if steered.rstrip("\n") != expected.rstrip("\n"):
            failures.append("on-steer 与 on 的差异不止『读取纪律』段")
    for run in RUNS:
        text = (out / f"{run['run']}.md").read_text(encoding="utf-8")
        has_steering = "## 读取纪律" in text
        expected = run["arm"] == "on-steer"
        if has_steering != expected:
            failures.append(f"{run['run']}: 读取纪律段存在性={has_steering}，应为 {expected}")
        if run["project"] not in text:
            failures.append(f"{run['run']}: 缺少项目号 {run['project']}")

    (out / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    if failures:
        print("\n校验失败：")
        for item in failures:
            print("  -", item)
        return 1
    print("\n校验通过：四份公共正文逐字节一致；Workspace 段除项目号外一致；")
    print("          差异只有『读取纪律』段（on 无 / on-steer 有）。")
    print(f"\n清单: {out / 'manifest.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
