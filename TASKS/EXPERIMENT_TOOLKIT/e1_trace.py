"""记录 Agent 的**决策过程**，并判定它到底有没有用 Workspace。

回答的问题很具体：

- 它有没有调用 Workspace？调了哪几个端点、几次？
- 是**先查影响面再改代码**，还是先改了再说？（决定"检索价值"是否被真正使用）
- 它写了哪些语义（登记 / 建关系 / 改模块），还是只读不写？
- 对照组有没有偷偷访问 Workspace（一旦有，该 Run 作废）。

数据来源：`~/.dsh/sessions/<workspace>/<session-id>/session.v4.jsonl.zstd`
（多帧 zstd，用 tools/zstd_extract.js 逐帧解）。

产出（写到 `--out` 目录）：

    steps.jsonl      每一步：模型说了什么、想了什么、调了什么工具、结果多大
    decisions.json   汇总：Workspace 使用图谱、首次使用与首次编辑的先后、泄漏标记

用法：

    python e1_trace.py --session 639dd9ff --arm on --run run-02-on \
        --out C:\\dsh-lab\\e1\\runs\\run-02-on
"""

from __future__ import annotations

import argparse
import collections
import json
import re
import subprocess
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

SESSIONS_ROOT = Path.home() / ".dsh" / "sessions"
NODE = (Path.home() / ".dsh" / "dsh-runtimes" / "dsh-primary-runtime"
        / "dependencies" / "node" / "bin" / "node.exe")
EXTRACTOR = Path(__file__).resolve().parent / "tools" / "zstd_extract.js"

ENDPOINT_PATTERN = re.compile(r"/api/agent/([a-z][a-z0-9\-]*)")
PROJECT_PATTERN = re.compile(r"\bP-\d{6}\b")
PORT_PATTERN = re.compile(r"127\.0\.0\.1:(\d{2,5})")
EXIT_PATTERN = re.compile(r"\[exit code: (-?\d+)\]")

SHELL_TOOLS = {"bash", "pwsh", "shell", "powershell"}
EDIT_TOOLS = {"edit", "write", "str_replace_editor", "apply_patch"}
READ_TOOLS = {"read", "grep", "glob", "list_directory", "ls"}
#: 读端点 vs 写端点：分开统计才能看出"检索"与"记账"各占多少
READ_ENDPOINTS = {"capabilities", "context", "request", "events", "impact",
                  "module-proposals", "uml", "behavior"}
WRITE_ENDPOINTS = {"command", "session", "tool"}


def session_file(session_id: str) -> Path:
    """按子串找会话（会话目录名前缀不固定：有 `session-` 前缀的、也有裸 uuid 的）。"""

    direct = list(SESSIONS_ROOT.glob(f"*/{session_id}*/session.v4.jsonl.zstd"))
    if direct:
        return direct[0]
    matches = [path for path in SESSIONS_ROOT.glob("*/*/session.v4.jsonl.zstd")
               if session_id in path.parent.name]
    if not matches:
        matches = [path for path in SESSIONS_ROOT.glob(f"*/*{session_id}*/session.v4.jsonl.zstd")]
    if not matches:
        raise SystemExit(f"找不到会话 {session_id} 的轨迹文件")
    return matches[0]


def extract(session_id: str, target: Path) -> Path:
    if not NODE.is_file() or not EXTRACTOR.is_file():
        raise SystemExit("缺少 node 或 zstd 解压器")
    target.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [str(NODE), str(EXTRACTOR), str(session_file(session_id)), str(target)],
        capture_output=True, text=True, encoding="utf-8",
    )
    if result.returncode != 0 or not target.is_file():
        raise SystemExit(f"解压失败: {result.stdout[-300:]} {result.stderr[-300:]}")
    return target


def load_rows(path: Path) -> list[dict]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def parse_arguments(raw) -> dict:
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str):
        return {}
    try:
        value = json.loads(raw)
        return value if isinstance(value, dict) else {}
    except json.JSONDecodeError:
        return {}


def workspace_facts(name: str, arguments: dict) -> dict:
    """从一次工具调用里抽出"它想干什么"。

    返回 `{"intent": ..., "endpoints": [...], "projects": [...], "ports": [...]}`。
    """

    text = json.dumps(arguments, ensure_ascii=False)
    endpoints = sorted(set(ENDPOINT_PATTERN.findall(text)))
    projects = sorted(set(PROJECT_PATTERN.findall(text)))
    ports = sorted(set(PORT_PATTERN.findall(text)))
    intent = "other"
    lowered = name.lower()
    if lowered in SHELL_TOOLS:
        command = str(arguments.get("command") or "")
        if endpoints:
            intent = "workspace_api"
        elif any(hint in command.lower() for hint in ("pytest", "unittest", "run_tests")):
            intent = "test"
        elif "git " in command.lower():
            intent = "git"
        elif "python" in command.lower():
            intent = "python"
        else:
            intent = "shell"
    elif lowered in EDIT_TOOLS:
        intent = "edit"
    elif lowered in READ_TOOLS:
        intent = "read"
    elif lowered == "todo_write":
        intent = "plan"
    return {"intent": intent, "endpoints": endpoints, "projects": projects, "ports": ports}


def build(run_rows: list[dict]) -> tuple[list[dict], dict]:
    results: dict[str, dict] = {}
    for row in run_rows:
        if row.get("type") != "tool/result":
            continue
        data = row.get("data") or {}
        call_id = str(data.get("toolCallId") or (data.get("message") or {}).get("toolCallId") or "")
        if not call_id:
            continue
        content = (data.get("message") or {}).get("content") or []
        text = ""
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                text += str(block.get("text") or "")
        exit_codes = [int(m) for m in EXIT_PATTERN.findall(text)]
        results[call_id] = {
            "chars": len(text),
            "exit_nonzero": any(code != 0 for code in exit_codes),
        }

    steps: dict[tuple[int, int], dict] = {}
    by_tool: collections.Counter = collections.Counter()
    endpoints: collections.Counter = collections.Counter()
    projects: set[str] = set()
    ports: set[str] = set()
    workspace_calls: list[dict] = []
    reading = {"read_calls": 0, "grep_calls": 0, "glob_calls": 0, "window_reads": 0,
               "window_lines": 0, "files": set(), "seen": set(), "repeat_reads": 0,
               "result_chars": 0}
    first_edit_step = None
    reasoning_blocks = reasoning_filled = reasoning_chars = 0
    final_todos: list[str] = []
    todo_snapshots = 0

    for row in run_rows:
        kind = row.get("type")
        data = row.get("data") or {}
        turn = int(data.get("turn") or 0)
        step = int(data.get("step") or 0)
        key = (turn, step)
        if kind == "assistant/message":
            entry = steps.setdefault(key, {"turn": turn, "step": step, "tools": [],
                                           "reasoning": "", "say": ""})
            for block in (data.get("message") or {}).get("content") or []:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "reasoning":
                    reasoning_blocks += 1
                    text = str(block.get("text") or "")
                    if text.strip():
                        reasoning_filled += 1
                    reasoning_chars += len(text)
                    if text:
                        entry["reasoning"] = (entry["reasoning"] + text)[:4000]
                elif block.get("type") == "text":
                    entry["say"] = (entry["say"] + str(block.get("text") or ""))[:2000]
        elif kind == "tool/call":
            entry = steps.setdefault(key, {"turn": turn, "step": step, "tools": [],
                                           "reasoning": "", "say": ""})
            name = str(data.get("name") or "?")
            arguments = parse_arguments(data.get("arguments"))
            facts = workspace_facts(name, arguments)
            call_id = str(data.get("callId") or "")
            result = results.get(call_id, {})
            by_tool[name] += 1
            if facts["endpoints"]:
                for endpoint in facts["endpoints"]:
                    endpoints[endpoint] += 1
                projects.update(facts["projects"])
                ports.update(facts["ports"])
                workspace_calls.append({
                    "turn": turn, "step": step, "name": name,
                    "endpoints": facts["endpoints"],
                    "projects": facts["projects"],
                })
            if name.lower() in EDIT_TOOLS and first_edit_step is None:
                first_edit_step = step
            lowered = name.lower()
            if lowered in READ_TOOLS:
                reading["result_chars"] += int(result.get("chars") or 0)
                if lowered == "read":
                    reading["read_calls"] += 1
                    path = str(arguments.get("file_path") or arguments.get("path") or "")
                    start = int(arguments.get("offset") or arguments.get("start_line") or 1)
                    limit = arguments.get("limit")
                    end = arguments.get("end_line")
                    if limit is not None:
                        lines = int(limit)
                    elif end is not None:
                        lines = max(0, int(end) - start + 1)
                    else:
                        lines = 0  # 未给范围 = 整文件读，行数未知
                    if lines:
                        reading["window_reads"] += 1
                        reading["window_lines"] += lines
                    if path:
                        reading["files"].add(path)
                        key = (path, start, lines)
                        if key in reading["seen"]:
                            reading["repeat_reads"] += 1
                        reading["seen"].add(key)
                elif lowered == "grep":
                    reading["grep_calls"] += 1
                elif lowered == "glob":
                    reading["glob_calls"] += 1
            entry["tools"].append({
                "name": name,
                "intent": facts["intent"],
                "endpoints": facts["endpoints"],
                "result_chars": result.get("chars"),
                "exit_nonzero": result.get("exit_nonzero"),
                "arguments_digest": json.dumps(arguments, ensure_ascii=False)[:300],
            })
        elif kind == "todo/write":
            todo_snapshots += 1
            items = data.get("todos") or []
            final_todos = [str(item.get("content")) for item in items
                           if isinstance(item, dict) and item.get("content")]

    ordered = [steps[key] for key in sorted(steps)]
    writes = [call for call in workspace_calls
              if any(endpoint in WRITE_ENDPOINTS for endpoint in call["endpoints"])]
    reads = [call for call in workspace_calls
             if any(endpoint in READ_ENDPOINTS for endpoint in call["endpoints"])]
    first_workspace_step = workspace_calls[0]["step"] if workspace_calls else None

    summary = {
        "steps": len([row for row in run_rows if row.get("type") == "step/start"]),
        "tool_calls": sum(by_tool.values()),
        "by_tool": dict(by_tool.most_common()),
        "workspace": {
            "calls": len(workspace_calls),
            "read_calls": len(reads),
            "write_calls": len(writes),
            "by_endpoint": dict(endpoints.most_common()),
            "projects": sorted(projects),
            "ports": sorted(ports),
            "first_step": first_workspace_step,
            "first_edit_step": first_edit_step,
            "consulted_before_first_edit": (
                None if first_workspace_step is None or first_edit_step is None
                else first_workspace_step < first_edit_step
            ),
            "usage": [[call["step"], ",".join(call["endpoints"])] for call in workspace_calls[:40]],
        },
        "decisions": {
            "reasoning_blocks": reasoning_blocks,
            "reasoning_filled": reasoning_filled,
            "reasoning_coverage": round(reasoning_filled / reasoning_blocks, 3) if reasoning_blocks else None,
            "reasoning_chars": reasoning_chars,
            "todo_snapshots": todo_snapshots,
            "final_todos": final_todos,
        },
        "reading": {
            "read_calls": reading["read_calls"],
            "grep_calls": reading["grep_calls"],
            "glob_calls": reading["glob_calls"],
            "unique_files": len(reading["files"]),
            "window_reads": reading["window_reads"],
            "window_lines": reading["window_lines"],
            # 整文件读没有行号，用字符数换算（约 40 字符/行）作为可比的代理指标
            "read_chars": reading["result_chars"],
            "est_lines": reading["result_chars"] // 40,
            "repeat_reads": reading["repeat_reads"],
        },
    }
    return ordered, summary


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="记录 Agent 决策过程并判定 Workspace 使用")
    parser.add_argument("--session", required=True)
    parser.add_argument("--arm", required=True, choices=["off", "on"])
    parser.add_argument("--run", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--keep-raw", action="store_true", help="保留解压出的原始 jsonl")
    args = parser.parse_args(argv[1:])

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    raw = out / "_session.jsonl"
    extract(args.session, raw)
    rows = load_rows(raw)
    steps, summary = build(rows)

    with (out / "steps.jsonl").open("w", encoding="utf-8") as handle:
        for step in steps:
            handle.write(json.dumps(step, ensure_ascii=False) + "\n")

    workspace = summary["workspace"]
    if args.arm == "off":
        leak = workspace["calls"] > 0
        if leak:
            verdict = "leaked"
        else:
            verdict = "clean_off"
    else:
        leak = False
        verdict = "used_workspace" if workspace["calls"] else "did_not_use"

    summary.update({
        "run": args.run,
        "arm": args.arm,
        "session": args.session,
        "flags": {"off_arm_leak": leak},
        "verdict": verdict,
    })
    (out / "decisions.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    if not args.keep_raw:
        raw.unlink(missing_ok=True)

    print(f"{args.run} ({args.arm})  verdict={verdict}")
    print(f"  步数 {summary['steps']}  工具 {summary['tool_calls']}  "
          f"Workspace {workspace['calls']} 次（读 {workspace['read_calls']} / 写 {workspace['write_calls']}）")
    print(f"  端点: {workspace['by_endpoint'] or '无'}")
    print(f"  先查后改: {workspace['consulted_before_first_edit']}  "
          f"（首次 WS step={workspace['first_step']}，首次编辑 step={workspace['first_edit_step']}）")
    print(f"  reasoning 覆盖: {summary['decisions']['reasoning_coverage']}")
    read_block = summary["reading"]
    print(f"  读代码: read {read_block['read_calls']} 次 / {read_block['unique_files']} 个文件 / "
          f"约 {read_block['est_lines']} 行（字符估算）；窗口读 {read_block['window_reads']} 次；"
          f"重复读 {read_block['repeat_reads']} 次")
    if leak:
        print("  ⚠ 对照组访问了 Workspace → 该 Run 作废")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
