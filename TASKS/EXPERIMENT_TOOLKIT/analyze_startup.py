"""量化"开头把上下文撑大"的成本：每个工具返回会在后面每一步被重发。

一条 payload 在第 k 步进入上下文，之后 (总步数 - k) 步每次都要重发它，
所以它的真实代价 ≈ tokens × (总步数 - k)。这就是前缀膨胀。

用法：python analyze_startup.py --runs C:\\dsh-lab\\e1\\runs
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from e1_trace import extract, load_rows, parse_arguments  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CHARS_PER_TOKEN = 4.0
SHELL = {"pwsh", "bash", "shell", "powershell"}
EDIT = {"edit", "write"}
ENDPOINTS = ("capabilities", "context", "request", "command", "events", "impact",
             "module-proposals", "uml", "session", "tool", "behavior")


def endpoint_of(arguments: dict) -> str | None:
    text = json.dumps(arguments, ensure_ascii=False)
    for name in ENDPOINTS:
        if f"/api/agent/{name}" in text:
            return name
    return None


def analyse(session_id: str, work: Path) -> dict:
    raw = work / f"{session_id}.jsonl"
    extract(session_id, raw)
    rows = load_rows(raw)
    total_steps = len([row for row in rows if row.get("type") == "step/start"])

    # 工具调用 → 结果字符数
    result_chars: dict[str, int] = {}
    for row in rows:
        if row.get("type") != "tool/result":
            continue
        data = row.get("data") or {}
        call_id = str(data.get("toolCallId") or (data.get("message") or {}).get("toolCallId") or "")
        content = (data.get("message") or {}).get("content") or []
        chars = 0
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                chars += len(str(block.get("text") or ""))
        result_chars[call_id] = chars

    first_edit = None
    calls: list[dict] = []
    for row in rows:
        if row.get("type") != "tool/call":
            continue
        data = row.get("data") or {}
        step = int(data.get("step") or 0)
        name = str(data.get("name") or "?")
        arguments = parse_arguments(data.get("arguments"))
        chars = result_chars.get(str(data.get("callId") or ""), 0)
        if name.lower() in EDIT and first_edit is None:
            first_edit = step
        calls.append({
            "step": step, "name": name, "chars": chars,
            "endpoint": endpoint_of(arguments) if name.lower() in SHELL else None,
            "carry": chars / CHARS_PER_TOKEN * max(0, total_steps - step),
        })

    startup = [call for call in calls if first_edit is None or call["step"] <= first_edit]
    workspace = [call for call in calls if call["endpoint"]]
    biggest = sorted(calls, key=lambda item: item["carry"], reverse=True)[:6]

    return {
        "steps": total_steps,
        "first_edit_step": first_edit,
        "startup_calls": len(startup),
        "startup_chars": sum(call["chars"] for call in startup),
        "workspace_calls": len(workspace),
        "workspace_chars": sum(call["chars"] for call in workspace),
        "workspace_carry_tokens": sum(call["carry"] for call in workspace),
        "total_carry_tokens": sum(call["carry"] for call in calls),
        "by_endpoint": {
            name: {"calls": sum(1 for c in workspace if c["endpoint"] == name),
                   "chars": sum(c["chars"] for c in workspace if c["endpoint"] == name),
                   "carry": sum(c["carry"] for c in workspace if c["endpoint"] == name)}
            for name in ENDPOINTS
            if any(c["endpoint"] == name for c in workspace)
        },
        "biggest": [{"step": c["step"], "name": c["name"], "endpoint": c["endpoint"],
                     "chars": c["chars"], "carry": round(c["carry"])} for c in biggest],
    }


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", default=r"C:\dsh-lab\e1\runs")
    args = parser.parse_args(argv[1:])
    runs_dir = Path(args.runs)

    sessions = {
        "run-01-off": "5ebcd7dd", "run-02-on": "61441f52", "run-03-on": "e69635c8",
        "run-04-off": "ccdab905", "run-05-off": "5f754a17", "run-06-on": "5df24181",
    }
    work = runs_dir / "_raw"
    work.mkdir(parents=True, exist_ok=True)
    summary = {}
    for name, session in sessions.items():
        data = analyse(session, work)
        data["arm"] = "on" if name.endswith("on") else "off"
        summary[name] = data

    print(f"{'run':<13}{'步':>4}{'首改':>5}{'前缀段调用':>10}{'WS调用':>7}{'WS字符':>9}"
          f"{'WS携带':>12}{'全部携带':>12}")
    print("-" * 74)
    for name, data in summary.items():
        print(f"{name:<13}{data['steps']:>4}{str(data['first_edit_step']):>5}"
              f"{data['startup_calls']:>10}{data['workspace_calls']:>7}"
              f"{data['workspace_chars']:>9,}{data['workspace_carry_tokens']:>12,.0f}"
              f"{data['total_carry_tokens']:>12,.0f}")

    print("\nON 臂按端点的代价（携带 token = 字符/4 × 剩余步数）:")
    for name, data in summary.items():
        if data["arm"] != "on":
            continue
        print(f"  {name}:")
        for endpoint, info in sorted(data["by_endpoint"].items(),
                                     key=lambda kv: kv[1]["carry"], reverse=True):
            print(f"    {endpoint:<16} 调用 {info['calls']:>2}  字符 {info['chars']:>7,}  "
                  f"携带 {info['carry']:>10,.0f}")
        print("    最大单条:")
        for item in data["biggest"][:4]:
            print(f"      step{item['step']:>3} {item['name']:<10}{str(item['endpoint']):<14}"
                  f"字符 {item['chars']:>7,}  携带 {item['carry']:>9,}")
    (runs_dir / "startup_analysis.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n明细: {runs_dir / 'startup_analysis.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
