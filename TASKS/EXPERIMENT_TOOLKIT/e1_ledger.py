"""E1 时序台账：追加每次 Run 的记录、查预算闸门、出状态表。

为什么单独一个台账：会话回收后 projcache 会消失，而实验结论必须可复算。
所以每次 Run 结束立刻把「用量 + 质量 + 决策过程 + 环境指纹」写成一行，
`run_seq` 单调递增、永不重用——这就是"时序"。

用法：

    # 1) 追加一次 Run（一般在 Run 结束后立刻执行）
    python e1_ledger.py append \
        --run run-01-off --arm off --pair 1 --position first \
        --session 569acb64 --commit 93dee52 --tree df679e438b9e \
        --addendum C:\\dsh-lab\\e1\\addenda\\run-01-off.md \
        --probes C:\\dsh-lab\\e1\\runs\\run-01-off\\probes.json \
        --trace  C:\\dsh-lab\\e1\\runs\\run-01-off\\decisions.json

    # 2) 跑完一次 ON 后查闸门（只判支出，不判差值）
    python e1_ledger.py gate

    # 3) 看台账
    python e1_ledger.py status
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import sys

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "TASKS" / "EXPERIMENT_TOOLKIT"))

import measure  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

DEFAULT_LEDGER = Path(r"C:\dsh-lab\e1\runs.jsonl")
PRICE_CACHE_HIT = measure.PRICE_CACHE_HIT
PRICE_CACHE_MISS = measure.PRICE_CACHE_MISS
PRICE_OUTPUT = measure.PRICE_OUTPUT
#: 预算闸门（预注册，见设计文档 §11.4）
ON_SINGLE_CAP = 1.20
ON_TWO_RUN_CAP = 1.80
ON_BUDGET = 3.00
OFF_BUDGET = 3.00


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_ledger(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    records = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            records.append(json.loads(line))
    return records


def find_session_record(session_id: str) -> dict:
    matches = sorted(measure.SESSIONS.glob(f"*{session_id}*.json"))
    if not matches:
        raise SystemExit(f"找不到会话 {session_id} 的 projcache 记录")
    return measure.summarize(matches[0])


def probe_summary(path: Path | None) -> dict:
    if path is None or not path.is_file():
        return {"available": False}
    data = json.loads(path.read_text(encoding="utf-8"))
    passed = total = 0
    pytest_exit = None
    for item in data:
        for entry in item.get("steps") or []:
            total += 1
            passed += 1 if entry.get("ok") else 0
        if item.get("pytest_exit") is not None:
            pytest_exit = item.get("pytest_exit")
    return {"available": True, "probes_passed": passed, "probes_total": total,
            "pytest_exit": pytest_exit}


def append(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="追加一条 Run 记录")
    parser.add_argument("--run", required=True)
    parser.add_argument("--arm", required=True, choices=["off", "on"])
    parser.add_argument("--pair", type=int, required=True)
    parser.add_argument("--position", required=True, choices=["first", "second"])
    parser.add_argument("--session", required=True)
    parser.add_argument("--commit", required=True, help="起点 commit（两臂必须相同）")
    parser.add_argument("--tree", required=True, help="起点树哈希（两臂必须相同）")
    parser.add_argument("--result-commit", default=None, help="该 Run 结束时的提交（可不同）")
    parser.add_argument("--addendum", required=True)
    parser.add_argument("--probes", default=None)
    parser.add_argument("--trace", default=None)
    parser.add_argument("--project-id", default=None)
    parser.add_argument("--model", default="deepseek-flash")
    parser.add_argument("--temperature", default="0")
    parser.add_argument("--ledger", default=str(DEFAULT_LEDGER))
    parser.add_argument("--failed", action="store_true")
    parser.add_argument("--failure-reason", default="")
    args = parser.parse_args(argv[2:])

    ledger_path = Path(args.ledger)
    ledger = load_ledger(ledger_path)
    if any(item["run"] == args.run for item in ledger):
        raise SystemExit(f"{args.run} 已在台账里，拒绝重复追加（run_seq 不许重用）")

    usage = find_session_record(args.session)
    t_billed = (
        usage["cache_read"] * PRICE_CACHE_HIT
        + (usage["uncached_input"] + usage["cache_write"]) * PRICE_CACHE_MISS
        + usage["output"] * PRICE_OUTPUT
    )
    trace = {"available": False}
    if args.trace and Path(args.trace).is_file():
        trace = json.loads(Path(args.trace).read_text(encoding="utf-8"))
    workspace = (trace.get("workspace") or {}) if trace.get("available", True) else {}

    record = {
        "run_seq": (ledger[-1]["run_seq"] + 1) if ledger else 1,
        "run": args.run,
        "arm": args.arm,
        "pair": args.pair,
        "position": args.position,
        "recorded_at": now(),
        "session": usage["session"],
        "model": args.model,
        "temperature": args.temperature,
        "env": {
            "commit": args.commit,
            "tree_hash": args.tree,
            "result_commit": args.result_commit,
            "addendum": Path(args.addendum).name,
            "addendum_sha256": sha256_file(Path(args.addendum)),
            "project_id": args.project_id,
        },
        "metrics": {
            "steps": usage["steps"],
            "cache_read": usage["cache_read"],
            "cache_write": usage["cache_write"],
            "uncached_input": usage["uncached_input"],
            "output": usage["output"],
            "llm_ms": usage["llm_ms"],
            "tool_ms": usage["tool_ms"],
            "ttft_ms": usage["ttft_ms"],
        },
        "derived": {"t_billed": round(t_billed, 2), "cost_cny": usage["cost_cny"]},
        "quality": probe_summary(Path(args.probes) if args.probes else None),
        "decisions": {
            "workspace_calls": workspace.get("calls"),
            "read_calls": workspace.get("read_calls"),
            "write_calls": workspace.get("write_calls"),
            "by_endpoint": workspace.get("by_endpoint"),
            "consulted_before_first_edit": workspace.get("consulted_before_first_edit"),
            "reasoning_coverage": ((trace.get("decisions") or {})
                                   .get("reasoning_coverage")) if trace else None,
            "reading": (trace.get("reading") or {}) if trace else {},
            "verdict": trace.get("verdict"),
        },
        "flags": {
            "off_arm_leak": bool((trace.get("flags") or {}).get("off_arm_leak")),
            "failed": bool(args.failed),
            "failure_reason": args.failure_reason,
        },
    }
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    with ledger_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    print(f"run_seq={record['run_seq']}  {args.run} ({args.arm})  "
          f"steps={record['metrics']['steps']}  t_billed={record['derived']['t_billed']:,.0f}  "
          f"¥{record['derived']['cost_cny']:.3f}")
    print(f"  台账: {ledger_path}")
    return 0


def gate(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="预算闸门（只看支出，不看差值）")
    parser.add_argument("--ledger", default=str(DEFAULT_LEDGER))
    args = parser.parse_args(argv[2:])

    ledger = load_ledger(Path(args.ledger))
    if not ledger:
        print("台账为空：没有支出，可以跑第 1 对")
        return 0

    spend = {"off": 0.0, "on": 0.0}
    on_costs: list[float] = []
    for record in ledger:
        cost = float(record["derived"]["cost_cny"])
        spend[record["arm"]] += cost
        if record["arm"] == "on":
            on_costs.append(cost)

    print(f"OFF 累计 ¥{spend['off']:.3f} / ¥{OFF_BUDGET:.2f}")
    print(f"ON  累计 ¥{spend['on']:.3f} / ¥{ON_BUDGET:.2f}   逐次: "
          f"{[round(cost, 3) for cost in on_costs]}")

    reasons = []
    if on_costs and max(on_costs) > ON_SINGLE_CAP:
        reasons.append(f"单次 ON ¥{max(on_costs):.3f} > ¥{ON_SINGLE_CAP}（装置成本问题，立即停）")
    if len(on_costs) == 2 and sum(on_costs) > ON_TWO_RUN_CAP:
        reasons.append(f"前 2 次 ON 合计 ¥{sum(on_costs):.3f} > ¥{ON_TWO_RUN_CAP} → 停在第 2 对")
    if spend["on"] + 0.95 > ON_BUDGET and len(on_costs) < 3:
        reasons.append("ON 余额不足以再跑一次（预估 ¥0.95）→ 停止")
    if spend["off"] + 0.50 > OFF_BUDGET:
        reasons.append("OFF 余额不足 → 停止")
    if len(on_costs) >= 3 and len([r for r in ledger if r["arm"] == "off"]) >= 3:
        reasons.append("3 对已完成 → 停止")

    if reasons:
        print("\n判定：STOP")
        for reason in reasons:
            print("  -", reason)
        return 0
    print("\n判定：CONTINUE（预算内还能跑下一对）")
    return 0


def status(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="台账状态")
    parser.add_argument("--ledger", default=str(DEFAULT_LEDGER))
    args = parser.parse_args(argv[2:])
    ledger = load_ledger(Path(args.ledger))
    if not ledger:
        print("台账为空")
        return 0
    header = (f"{'seq':>4}{'run':<14}{'臂':>4}{'对':>3}{'步数':>6}{'t_billed':>12}"
              f"{'¥':>8}{'探针':>7}{'WS读':>5}{'WS写':>5}{'先查后改':>9}")
    print(header)
    print("-" * len(header))
    for record in ledger:
        quality = record["quality"]
        probes = (f"{quality.get('probes_passed')}/{quality.get('probes_total')}"
                  if quality.get("available") else "—")
        decisions = record["decisions"]
        print(f"{record['run_seq']:>4}{record['run']:<14}{record['arm']:>4}"
              f"{record['pair']:>3}{record['metrics']['steps']:>6}"
              f"{record['derived']['t_billed']:>12,.0f}{record['derived']['cost_cny']:>8.3f}"
              f"{probes:>7}{str(decisions.get('read_calls')):>5}"
              f"{str(decisions.get('write_calls')):>5}"
              f"{str(decisions.get('consulted_before_first_edit')):>9}")
    return 0


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[1] not in {"append", "gate", "status"}:
        print(__doc__)
        return 2
    command = argv[1]
    if command == "append":
        return append(argv)
    if command == "gate":
        return gate(argv)
    return status(argv)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
