"""单一变量校验：一对 Run 里除 `arm` 外还不许有什么不同。

读 E1 台账，逐对检查：

    commit / tree_hash 一致        （起点代码逐字节相同）
    model / temperature 一致       （同一模型、同一参数）
    addendum 结构一致              （除工作目录/分支/Workspace 段外逐字节相同）
    一方 off、一方 on              （处理变量只有一个）
    没有对照组泄漏、没有失败 Run

任何一条不过 → 该对判 invalid，**不进入统计**。

用法：

    python validate_pairs.py --ledger C:\\dsh-lab\\e1\\runs.jsonl \
        --addenda C:\\dsh-lab\\e1\\addenda
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

DEFAULT_LEDGER = Path(r"C:\dsh-lab\e1\runs.jsonl")
RUN_DIR = re.compile(r"C:\\dsh-lab\\e1\\run-\d{2}-(?:off|on)", re.IGNORECASE)
BRANCH_LINE = re.compile(r"^git 分支：`e1/(?:off|on)`$", re.MULTILINE)


def public_part(text: str) -> str:
    """去掉允许差异后的公共正文（工作目录、分支名、Workspace 段）。"""
    marker = "\n## Workspace\n"
    head = text.split(marker)[0]
    head = RUN_DIR.sub("<WORKDIR>", head)
    return BRANCH_LINE.sub("git 分支：`<BRANCH>`", head)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="E1 配对有效性校验")
    parser.add_argument("--ledger", default=str(DEFAULT_LEDGER))
    parser.add_argument("--addenda", default=r"C:\dsh-lab\e1\addenda")
    args = parser.parse_args(argv[1:])

    ledger_path = Path(args.ledger)
    if not ledger_path.is_file():
        raise SystemExit(f"台账不存在: {ledger_path}")
    records = [json.loads(line) for line in ledger_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not records:
        raise SystemExit("台账为空")

    # 0) 时序必须单调
    sequences = [item["run_seq"] for item in records]
    if sequences != sorted(set(sequences)):
        raise SystemExit(f"run_seq 不是严格递增: {sequences}")

    addenda_dir = Path(args.addenda)
    pairs: dict[int, list[dict]] = {}
    for record in records:
        pairs.setdefault(int(record["pair"]), []).append(record)

    failures = 0
    print(f"{'对':>3}{'OFF':<14}{'ON':<14}{'状态':>6}  原因")
    print("-" * 90)
    for pair_index in sorted(pairs):
        members = pairs[pair_index]
        problems: list[str] = []
        if len(members) != 2:
            problems.append(f"该对只有 {len(members)} 次 Run（应为 2）")
        offs = [item for item in members if item["arm"] == "off"]
        ons = [item for item in members if item["arm"] == "on"]
        if len(offs) != 1 or len(ons) != 1:
            problems.append(f"组成不对：off={len(offs)} on={len(ons)}")
        if offs and ons:
            off, on = offs[0], ons[0]
            for field, getter in (
                ("commit", lambda r: r["env"]["commit"]),
                ("tree_hash", lambda r: r["env"]["tree_hash"]),
                ("model", lambda r: r["model"]),
                ("temperature", lambda r: r["temperature"]),
            ):
                if getter(off) != getter(on):
                    problems.append(f"{field} 不一致: {getter(off)} vs {getter(on)}")
            # 运行说明的公共正文必须相同
            published = {}
            for record in (off, on):
                path = addenda_dir / record["env"]["addendum"]
                if not path.is_file():
                    problems.append(f"找不到运行说明 {path.name}")
                    continue
                published[record["arm"]] = public_part(path.read_text(encoding="utf-8"))
            if len(published) == 2 and published["off"] != published["on"]:
                problems.append("两份运行说明的公共正文不同（差异超出了允许的三处）")
            for record in (off, on):
                if record["flags"]["failed"]:
                    problems.append(f"{record['run']} 是失败 Run")
                if record["flags"]["off_arm_leak"]:
                    problems.append(f"{record['run']} 对照组泄漏（访问了 Workspace）")
        status = "valid" if not problems else "INVALID"
        if problems:
            failures += 1
        print(f"{pair_index:>3}{(offs[0]['run'] if offs else '—'):<14}"
              f"{(ons[0]['run'] if ons else '—'):<14}{status:>6}  "
              f"{'；'.join(problems) if problems else '—'}")

    print()
    valid = len(pairs) - failures
    print(f"有效对 {valid} / {len(pairs)}")
    if failures:
        print("存在无效对：这些对不得进入统计（不要用「补跑」把它变成有效）")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
