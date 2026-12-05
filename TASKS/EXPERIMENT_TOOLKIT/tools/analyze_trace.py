"""把 DSH 会话轨迹变成"每一步在干什么"的归因表。

数据来源：`~/.dsh/sessions/<workspace>/<session-id>/session.v4.jsonl.zstd`
先用 tools/zstd_extract.js 解成 jsonl，再用本脚本分析。

能回答的问题（以前只能靠猜）：
  - 多出来的步数花在哪：探索代码 / 跑测试 / 写代码 / 查 Workspace / 写语义 / 想
  - Workspace 被查了几次（读侧，之前完全没有留痕）
  - 每步耗时、每步产出的工具调用
  - Agent 自己的计划（todo/write）

用法: python analyze_trace.py <trace.jsonl> [<trace.jsonl> ...]
"""

from __future__ import annotations

import collections
import json
from pathlib import Path
import re
import sys

WORKSPACE_HINTS = ("/api/agent/", "127.0.0.1:", "127.0.0.1", "Invoke-RestMethod", "curl ")
TEST_HINTS = ("pytest", "unittest", "run_tests")
GIT_HINTS = ("git ",)
EXPLORE_TOOLS = {"read", "grep", "glob", "list_directory", "ls"}
# 工具名在不同 harness/大小写下不一样，统一小写后判断
SHELL_TOOLS = {"bash", "pwsh", "shell", "powershell"}
# Workspace 的读端点 vs 写端点：分开统计才能看出"检索"和"记账"各占多少
WORKSPACE_READS = ("/api/agent/impact", "/api/agent/context", "/api/agent/request",
                   "/api/agent/capabilities", "/api/agent/events")


def classify_shell(command: str) -> str:
    lowered = command.lower()
    if any(hint in command for hint in WORKSPACE_HINTS):
        return "Workspace API"
    if any(hint in lowered for hint in TEST_HINTS):
        return "跑测试"
    if any(hint in lowered for hint in GIT_HINTS):
        return "git 操作"
    if lowered.strip().startswith(("python -c", "python <<", "python -")):
        return "一次性脚本"
    return "其它命令"


def workspace_kind(command: str) -> str:
    if any(endpoint in command for endpoint in WORKSPACE_READS):
        return "读（impact/context/request/events）"
    if "/api/agent/command" in command:
        return "写（command）"
    return "其它"


def analyze(path: Path) -> dict:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue

    steps = [r for r in rows if r.get("type") == "step/start"]
    calls = [r for r in rows if r.get("type") == "tool/call"]
    results = [r for r in rows if r.get("type") == "tool/result"]
    messages = [r for r in rows if r.get("type") == "assistant/message"]
    todos = [r for r in rows if r.get("type") == "todo/write"]

    by_tool: collections.Counter = collections.Counter()
    shell_kinds: collections.Counter = collections.Counter()
    workspace_kinds: collections.Counter = collections.Counter()
    workspace_calls: list[dict] = []
    shell_calls = 0
    for call in calls:
        data = call.get("data") or {}
        name = str(data.get("name") or "?")
        by_tool[name] += 1
        raw = data.get("arguments") or "{}"
        try:
            args = json.loads(raw) if isinstance(raw, str) else raw
        except json.JSONDecodeError:
            args = {}
        if name.lower() in SHELL_TOOLS:
            shell_calls += 1
            command = str(args.get("command") or "")
            kind = classify_shell(command)
            shell_kinds[kind] += 1
            if kind == "Workspace API":
                workspace_kinds[workspace_kind(command)] += 1
                workspace_calls.append({"step": data.get("step"), "command": command[:150]})

    # 每步耗时（step/start → step/end）
    durations = []
    open_step = None
    for row in rows:
        if row.get("type") == "step/start":
            open_step = int(row.get("time") or 0)
        elif row.get("type") == "step/end" and open_step:
            durations.append((int(row.get("time") or 0) - open_step) / 1000.0)
            open_step = None

    tool_names = set(by_tool)
    model_calls = [r for r in messages]
    reasoning_chars = 0
    for message in model_calls:
        content = ((message.get("data") or {}).get("message") or {}).get("content") or []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "reasoning":
                reasoning_chars += len(str(block.get("text") or ""))

    result_chars = sum(
        len(json.dumps(r.get("data") or {}, ensure_ascii=False)) for r in results
    )

    return {
        "file": path.name,
        "steps": len(steps),
        "tool_calls": len(calls),
        "by_tool": dict(by_tool.most_common()),
        "shell_calls": shell_calls,
        "shell_kinds": dict(shell_kinds.most_common()),
        "workspace_calls": len(workspace_calls),
        "workspace_kinds": dict(workspace_kinds.most_common()),
        "workspace_examples": workspace_calls[:3],
        "explore_calls": sum(by_tool.get(t, 0) for t in EXPLORE_TOOLS),
        "edit_calls": by_tool.get("edit", 0) + by_tool.get("write", 0),
        "total_tool_seconds": round(sum(durations), 1),
        "median_step_seconds": round(sorted(durations)[len(durations) // 2], 2) if durations else 0,
        "reasoning_chars": reasoning_chars,
        "tool_result_chars": result_chars,
        "todo_snapshots": len(todos),
        "last_todos": [t.get("content") for t in ((todos[-1].get("data") or {}).get("todos") or [])] if todos else [],
    }


def main(argv: list[str]) -> int:
    paths = [Path(p) for p in argv[1:]]
    if not paths:
        print(__doc__)
        return 2
    reports = [analyze(p) for p in paths]
    for report in reports:
        print("=" * 78)
        print(f"{report['file']}   步数={report['steps']}  工具调用={report['tool_calls']}  "
              f"工具耗时合计={report['total_tool_seconds']}s  单步中位={report['median_step_seconds']}s")
        print(f"  按工具: {report['by_tool']}")
        print(f"  shell 分类({report['shell_calls']} 次): {report['shell_kinds']}")
        print(f"  探索调用(read/grep/glob)={report['explore_calls']}  写文件调用={report['edit_calls']}  "
              f"Workspace 调用={report['workspace_calls']}  {report['workspace_kinds']}")
        print(f"  工具返回内容字符数={report['tool_result_chars']:,}  reasoning 字符数={report['reasoning_chars']:,}")
        if report["workspace_examples"]:
            for example in report["workspace_examples"]:
                print(f"    例: step{example['step']} {example['command']}")
    (Path(__file__).parent / "trace_analysis.json").write_text(
        json.dumps(reports, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
