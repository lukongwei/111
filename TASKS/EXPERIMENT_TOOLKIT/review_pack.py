"""为"独立评审"准备物料包：把一个臂的产出整理成一份可评审的文档。

为什么要独立评审：现在的质量口径只有我写的功能探针 + Agent 自己的汇报，
两者都不独立（探针和规格出自同一人；汇报是作者自述）。
评审者必须**看不到作者自述**，只看代码与客观事实。

用法：
    python review_pack.py --arm fix-on --out review_fix-on.md
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys

BASE = Path(__file__).resolve().parent

ARMS = {
    "fix-off": (BASE / "off" / "libflow", "456d21b", "maintenance/baseline"),
    "fix-bare": (BASE / "on-bare" / "libflow", "93dee52", "maintenance/bare"),
    "fix-on": (BASE / "on" / "libflow", "93dee52", "maintenance/workspace"),
}


def run(cmd: list[str], cwd: Path) -> str:
    result = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8")
    return result.stdout or ""


def pack(arm: str, out: Path) -> int:
    if arm not in ARMS:
        raise SystemExit(f"未知臂 {arm}，可选：{', '.join(ARMS)}")
    arm_dir, baseline, branch = ARMS[arm]
    if not arm_dir.is_dir():
        raise SystemExit(f"臂目录不存在：{arm_dir}")

    diff = run(["git", "diff", f"{baseline}..HEAD"], arm_dir)
    stat = run(["git", "diff", "--stat", f"{baseline}..HEAD"], arm_dir)
    log = run(["git", "log", "--oneline", f"{baseline}..HEAD"], arm_dir)
    files = run(["git", "diff", "--name-only", f"{baseline}..HEAD"], arm_dir).split()

    probe = {}
    grade_path = BASE / "grade_fix.json"
    if grade_path.is_file():
        for item in json.loads(grade_path.read_text(encoding="utf-8")):
            if item.get("arm") == arm:
                probe = {
                    "pytest_exit": item.get("pytest_exit"),
                    "collected": item.get("collected"),
                    "checks": item.get("steps"),
                    "workspace_sync": item.get("workspace_sync"),
                }

    lines = [
        f"# 独立评审物料包 —— {arm}",
        "",
        "> 评审者须知：本包**不包含**作者的自我汇报与总结，只给代码改动与客观事实。",
        "> 请按 `REVIEW_RUBRIC.md` 逐项打分，禁止把「能跑通」当成「写得好」。",
        "",
        "## 1. 客观事实",
        "",
        f"- 分支：`{branch}`",
        f"- 相对基线的提交：",
        "",
        "```text",
        (log or "（无）").strip(),
        "```",
        "",
        "## 2. 改动规模",
        "",
        "```text",
        (stat or "（无）").strip(),
        "```",
        "",
        f"改动文件（{len(files)} 个）：",
        "",
        "```text",
        "\n".join(files) or "（无）",
        "```",
        "",
        "## 3. 我独立跑的验收探针（不依赖该臂自己的测试）",
        "",
        "```json",
        json.dumps(probe, ensure_ascii=False, indent=2)[:4000] if probe else "（没有该臂的探针结果）",
        "```",
        "",
        "## 4. 完整 diff",
        "",
        "```diff",
        diff[:200000] or "（无改动）",
        "```",
        "",
    ]
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"{arm}: 写出 {out}（{len(diff)} 字符 diff，{len(files)} 个文件）")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="生成独立评审物料包")
    parser.add_argument("--arm", required=True)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()
    out = Path(args.out) if args.out else BASE / f"review_{args.arm}.md"
    return pack(args.arm, out)


if __name__ == "__main__":
    raise SystemExit(main())
