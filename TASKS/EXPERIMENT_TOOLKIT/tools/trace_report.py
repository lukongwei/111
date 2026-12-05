"""一键生成会话轨迹报告：解压 → 归因 → 固定指标集。

一条命令跑完全部过程指标，替代"手工解压再手工分析"：

    python trace_report.py --out report.json
    python trace_report.py --arm fix-on=1a2acc0c fix-bare=a75bc6f0 --out report.json

固定指标（不再临时想）：
    步数 / 工具调用 / 按工具 / shell 分类 / Workspace 读与写 / 探索与写文件次数
    工具耗时与单步中位 / 工具返回字符 / reasoning 字符与覆盖率
    是否被中断（缺 turn/end）/ 重试记录数 / 工具失败数 / 系统提示是否可见
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from analyze_trace import analyze  # noqa: E402

SESSIONS_ROOT = Path.home() / ".dsh" / "sessions"
WORKSPACE_DIR = "--C-Users-0-Documents-deepseek-harness-default-workspace--"
NODE = Path.home() / ".dsh" / "dsh-runtimes" / "dsh-primary-runtime" / "dependencies" / "node" / "bin" / "node.exe"
EXTRACTOR = Path(__file__).resolve().parent / "zstd_extract.js"
SYSTEM_PROMPT_MARKERS = ("You are an AI agent powered by DeepSeek Harness", "system-reminder")
EXIT_CODE = re.compile(r"\[exit code: (-?\d+)\]")

#: 默认要报告的臂（LibFlow 维护比拼的三个臂 + 构建两臂）
DEFAULT_ARMS = [
    ("build-off", "2969a81a-3bf2-4357-9b13-5c6cd36ad934"),
    ("build-on", "6819c3ff-d664-47c0-b5a5-2fddb9ce8f3e"),
    ("fix-off", "84c6d4cd-eefe-47f0-b241-ebeeb1a49d9d"),
    ("fix-bare", "a75bc6f0-b332-4db1-a50c-95f323927d91"),
    ("fix-on", "1a2acc0c-b874-4c88-ab90-7365764ae0aa"),
]


def session_file(session_id: str) -> Path:
    matches = list(SESSIONS_ROOT.glob(f"*/{session_id}/session.v4.jsonl.zstd"))
    if not matches:
        # 允许只给前缀
        matches = list(SESSIONS_ROOT.glob(f"*/{session_id}*/session.v4.jsonl.zstd"))
    if not matches:
        raise SystemExit(f"找不到会话 {session_id} 的轨迹文件")
    return matches[0]


def extract(session_id: str, work: Path) -> Path:
    target = work / f"{session_id}.jsonl"
    result = subprocess.run(
        [str(NODE), str(EXTRACTOR), str(session_file(session_id)), str(target)],
        capture_output=True, text=True, encoding="utf-8",
    )
    if result.returncode != 0 or not target.is_file():
        raise SystemExit(f"解压失败 {session_id}: {result.stdout[-200:]} {result.stderr[-200:]}")
    return target


def extra_metrics(path: Path) -> dict:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    reasoning_total = reasoning_filled = 0
    for row in rows:
        if row.get("type") != "assistant/message":
            continue
        for block in ((row.get("data") or {}).get("message") or {}).get("content") or []:
            if isinstance(block, dict) and block.get("type") == "reasoning":
                reasoning_total += 1
                if str(block.get("text") or "").strip():
                    reasoning_filled += 1

    failures = 0
    for row in rows:
        if row.get("type") != "tool/result":
            continue
        text = json.dumps(row.get("data") or {}, ensure_ascii=False)
        for match in EXIT_CODE.finditer(text):
            if int(match.group(1)) != 0:
                failures += 1
                break

    blob = "\n".join(json.dumps(row, ensure_ascii=False) for row in rows)
    return {
        "interrupted": not any(row.get("type") == "turn/end" for row in rows),
        "attempts": sum(1 for row in rows if row.get("type") == "assistant/attempt"),
        "tool_failures": failures,
        "reasoning_blocks": reasoning_total,
        "reasoning_filled": reasoning_filled,
        "reasoning_coverage": round(reasoning_filled / reasoning_total, 3) if reasoning_total else None,
        "system_prompt_visible": any(marker in blob for marker in SYSTEM_PROMPT_MARKERS),
        "todo_snapshots": sum(1 for row in rows if row.get("type") == "todo/write"),
    }


def report_one(name: str, session_id: str, work: Path) -> dict:
    path = extract(session_id, work)
    report = analyze(path)
    report.update({"arm": name, "session": session_id, **extra_metrics(path)})
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="会话轨迹一键报告")
    parser.add_argument("--arm", nargs="*", default=None,
                        help="形如 name=session_id，可给多个；不给则用默认的 LibFlow 五臂")
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    arms = DEFAULT_ARMS
    if args.arm:
        arms = []
        for item in args.arm:
            if "=" not in item:
                raise SystemExit(f"--arm 需要 name=session_id 形式，收到 {item}")
            name, session_id = item.split("=", 1)
            arms.append((name, session_id))

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        reports = [report_one(name, session_id, work) for name, session_id in arms]

    header = (f"{'臂':<11}{'步数':>5}{'工具':>6}{'shell':>6}{'WS读':>5}{'WS写':>5}"
              f"{'探索':>5}{'写文件':>7}{'工具秒':>8}{'reasoning':>10}{'失败':>5}{'中断':>5}")
    print(header)
    print("-" * len(header))
    for report in reports:
        print(f"{report['arm']:<11}{report['steps']:>5}{report['tool_calls']:>6}"
              f"{report['shell_calls']:>6}"
              f"{(report['workspace_kinds'].get('读（impact/context/request/events）', 0)):>5}"
              f"{(report['workspace_kinds'].get('写（command）', 0)):>5}"
              f"{report['explore_calls']:>5}{report['edit_calls']:>7}"
              f"{report['total_tool_seconds']:>8.0f}"
              f"{str(report['reasoning_coverage']):>10}{report['tool_failures']:>5}"
              f"{('是' if report['interrupted'] else '否'):>5}")
    print()
    print("工具构成：")
    for report in reports:
        print(f"  {report['arm']:<11}{report['by_tool']}")
    print("shell 分类：")
    for report in reports:
        print(f"  {report['arm']:<11}{report['shell_kinds']}")

    out = Path(args.out) if args.out else Path(__file__).resolve().parent / "trace_report.json"
    out.write_text(json.dumps(reports, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n明细已写入 {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
