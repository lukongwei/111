"""E1 主分析：严格按预注册口径算，不改口径。

预注册（TASKS/EXPERIMENT_DESIGN_TOKEN_TIME.md §5）：

    主指标   T_billed（计费等效 token = 0.02·缓存命中 + 1·未命中 + 4·输出）
    次级指标 T_llm、T_tool（Holm 校正，用 97.5% 区间更严格）
    估计量   配对对数比值 d_i = ln(ON_i / OFF_i)；效应 = exp(mean d) - 1
    区间     百分位 Bootstrap，10000 次，seed = 20260101
    红线     质量优先：ON 探针通过数不得低于 OFF

用法：

    python stats_e1.py --ledger C:\\dsh-lab\\e1\\runs.jsonl [--out result.json]
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import random
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

DEFAULT_LEDGER = Path(r"C:\dsh-lab\e1\runs.jsonl")
RESAMPLES = 10_000
SEED = 20260101


def bootstrap_ci(values: list[float], lower: float, upper: float) -> tuple[float, float]:
    rng = random.Random(SEED)
    n = len(values)
    means = []
    for _ in range(RESAMPLES):
        sample = [values[rng.randrange(n)] for _ in range(n)]
        means.append(sum(sample) / n)
    means.sort()
    def percentile(q: float) -> float:
        index = min(len(means) - 1, max(0, int(round(q * (len(means) - 1)))))
        return means[index]
    return percentile(lower), percentile(upper)


def metric(record: dict, name: str) -> float:
    if name in record["metrics"]:
        return float(record["metrics"][name])
    return float(record["derived"][name])


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="E1 配对分析")
    parser.add_argument("--ledger", default=str(DEFAULT_LEDGER))
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv[1:])

    records = [json.loads(line) for line in Path(args.ledger).read_text(encoding="utf-8").splitlines() if line.strip()]
    pairs: dict[int, dict[str, dict]] = {}
    for record in records:
        pairs.setdefault(int(record["pair"]), {})[record["arm"]] = record

    rows = []
    for index in sorted(pairs):
        members = pairs[index]
        if set(members) != {"off", "on"}:
            raise SystemExit(f"第 {index} 对不完整：{sorted(members)}")
        off, on = members["off"], members["on"]
        rows.append({"pair": index, "off": off, "on": on})

    # 质量红线
    off_probes = [row["off"]["quality"]["probes_passed"] for row in rows]
    on_probes = [row["on"]["quality"]["probes_passed"] for row in rows]
    quality_ok = all(a >= b for a, b in zip(on_probes, off_probes))

    result: dict = {
        "pairs": len(rows),
        "quality": {"off": off_probes, "on": on_probes, "red_line_ok": quality_ok},
        "endpoints": {},
        "per_pair": [],
    }

    for row in rows:
        entry = {"pair": row["pair"]}
        for name in ("t_billed", "steps", "llm_ms", "tool_ms"):
            off_value = metric(row["off"], name)
            on_value = metric(row["on"], name)
            entry[name] = {"off": off_value, "on": on_value,
                           "ratio": (on_value / off_value) if off_value else None}
        entry["cost_cny"] = {"off": row["off"]["derived"]["cost_cny"],
                             "on": row["on"]["derived"]["cost_cny"]}
        entry["workspace"] = row["on"]["decisions"]
        result["per_pair"].append(entry)

    for name in ("t_billed", "llm_ms", "tool_ms"):
        diffs = []
        skip = False
        for row in rows:
            off_value = metric(row["off"], name)
            on_value = metric(row["on"], name)
            if off_value <= 0 or on_value <= 0:
                skip = True
                break
            diffs.append(math.log(on_value / off_value))
        if skip:
            result["endpoints"][name] = {"available": False, "reason": "存在 0 值，无法取对数"}
            continue
        mean = sum(diffs) / len(diffs)
        strict = name != "t_billed"
        low, high = bootstrap_ci(diffs, 0.0125 if strict else 0.025,
                                 0.9875 if strict else 0.975)
        result["endpoints"][name] = {
            "available": True,
            "log_diffs": diffs,
            "geometric_mean_ratio": math.exp(mean),
            "effect": math.exp(mean) - 1,
            "ci_level": 0.975 if strict else 0.95,
            "ci_ratio": [math.exp(low), math.exp(high)],
            "excludes_one": (high < 0 or low > 0),
            "direction": "增加" if mean > 0 else "降低",
        }

    primary = result["endpoints"]["t_billed"]
    if not quality_ok:
        verdict = "quality_regression_cost_uninterpretable"
    elif not primary.get("excludes_one"):
        verdict = "not_identifiable"
    elif primary["direction"] == "增加":
        verdict = "cost_regression"
    else:
        verdict = "cost_reduction"
    result["verdict"] = verdict

    # 输出
    print(f"配对 {result['pairs']} 对；质量红线 {'通过' if quality_ok else '未通过'}")
    print(f"  探针  OFF {off_probes}  ON {on_probes}")
    print()
    header = f"{'对':>3}{'OFF ¥':>9}{'ON ¥':>9}{'成本比':>8}{'步数比':>8}{'t_billed 比':>13}"
    print(header)
    print("-" * len(header))
    for entry in result["per_pair"]:
        print(f"{entry['pair']:>3}{entry['cost_cny']['off']:>9.3f}{entry['cost_cny']['on']:>9.3f}"
              f"{entry['cost_cny']['on'] / entry['cost_cny']['off']:>8.2f}"
              f"{entry['steps']['ratio']:>8.2f}{entry['t_billed']['ratio']:>13.3f}")
    print()
    names = {"t_billed": "T_billed（主指标）", "llm_ms": "T_llm", "tool_ms": "T_tool"}
    for name in ("t_billed", "llm_ms", "tool_ms"):
        data = result["endpoints"][name]
        if not data.get("available"):
            print(f"{names[name]}: {data['reason']}")
            continue
        low, high = data["ci_ratio"]
        print(f"{names[name]}: ON/OFF = {data['geometric_mean_ratio']:.2f}× "
              f"（{data['ci_level'] * 100:.1f}% CI {low:.2f}–{high:.2f}）"
              f"  效应 {data['effect']:+.1%}  排除 1: {'是' if data['excludes_one'] else '否'}")
    print()
    print(f"结论（按预注册规则）: {verdict}")

    if args.out:
        path = Path(args.out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n明细: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
