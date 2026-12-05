"""从 DSH 会话存储里读出一次运行的用量与耗时，并折算成本。

用法：

    python measure.py                    # 最近 6 个会话
    python measure.py <session-id> ...   # 指定会话（文件名或 uuid）

数据来源：``~/.dsh/storages/session_projcache/sessions/*.json`` 的
``record.rows.<字段>.val``。只读，不修改任何会话数据。

价格（deepseek-flash / DeepSeek-V4.1-Flash，¥/百万 token）：
缓存命中 0.02、缓存未命中 1、输出 4；北京时间工作日 09:00-12:00 与 14:00-18:00 为高峰，价格翻倍。
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

#: 本机控制台是 GBK，输出 ¥ 会直接 UnicodeEncodeError；统一成 UTF-8 且不因编码失败中断。
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

SESSIONS = Path.home() / ".dsh" / "storages" / "session_projcache" / "sessions"

PRICE_CACHE_HIT = 0.02
PRICE_CACHE_MISS = 1.0
PRICE_OUTPUT = 4.0

#: 高峰时段（北京时间 = UTC+8）：工作日 09:00-12:00、14:00-18:00。
PEAK_WINDOWS = ((9, 12), (14, 18))


def load(session: Path) -> dict:
    return json.loads(session.read_text(encoding="utf-8"))


def value(record: dict, key: str, default=None):
    row = (record.get("rows") or {}).get(key)
    if not isinstance(row, dict):
        return default
    return row.get("val", default)


def pricing_multiplier(moment: datetime | None) -> float:
    if moment is None:
        return 1.0
    beijing = moment.astimezone(timezone(timedelta(hours=8)))
    if beijing.weekday() >= 5:
        return 1.0
    for start, end in PEAK_WINDOWS:
        if start <= beijing.hour < end:
            return 2.0
    return 1.0


def summarize(session: Path) -> dict:
    data = load(session)
    record = data.get("record", {})
    usage = value(record, "tokenUsage") or {}
    stats = value(record, "sessionStats") or {}
    pressure = value(record, "contextPressure") or {}
    catalog = value(record, "subagentCatalog") or {}
    team = value(record, "agentTeam") or {}
    selection = value(record, "modelSelection") or {}
    totals = usage.get("totals") or {}

    cache_read = int(totals.get("cacheReadTokens") or 0)
    cache_write = int(totals.get("cacheWriteTokens") or 0)
    uncached = int(totals.get("uncachedInputTokens") or 0)
    output = int(totals.get("outputTokens") or 0)

    started = stats.get("startedAt") or stats.get("firstActivityAt")
    moment = None
    if isinstance(started, str):
        try:
            moment = datetime.fromisoformat(started.replace("Z", "+00:00"))
        except ValueError:
            moment = None
    multiplier = pricing_multiplier(moment)

    cost = (
        cache_read / 1_000_000 * PRICE_CACHE_HIT
        + (uncached + cache_write) / 1_000_000 * PRICE_CACHE_MISS
        + output / 1_000_000 * PRICE_OUTPUT
    ) * multiplier

    steps = int(stats.get("steps") or 0)
    return {
        "session": session.stem,
        "started_at": started if isinstance(started, str) else None,
        "title": (value(record, "title") or "")[:60],
        "model": (selection.get("model") or selection.get("name") or "") if isinstance(selection, dict) else "",
        "steps": steps,
        "turns": int(stats.get("turns") or 0),
        "cache_read": cache_read,
        "cache_write": cache_write,
        "uncached_input": uncached,
        "output": output,
        "prefix_per_step": round((cache_read + uncached + cache_write) / steps) if steps else 0,
        "llm_ms": int(stats.get("llmMs") or 0),
        "tool_ms": int(stats.get("toolMs") or 0),
        "ttft_ms": int(stats.get("ttftMs") or 0),
        "context_window": pressure.get("contextWindow"),
        "pressure_tokens": pressure.get("pressureTokens"),
        "peak": multiplier,
        "cost_cny": round(cost, 4),
        "subagents": catalog.get("inheritedEventCount") if isinstance(catalog, dict) else None,
        "members": len(team.get("members") or []) if isinstance(team, dict) else None,
    }


def main(argv: list[str]) -> int:
    args = list(argv[1:])

    #: --json <path>：把本次全部 Run 的指标落盘，避免会话被回收后无法复算。
    json_out: Path | None = None
    if "--json" in args:
        index = args.index("--json")
        if index + 1 >= len(args):
            print("--json 需要一个输出路径", file=sys.stderr)
            return 2
        json_out = Path(args[index + 1])
        del args[index:index + 2]

    if args:
        paths = []
        for token in args:
            candidate = Path(token)
            if candidate.is_file():
                paths.append(candidate)
            else:
                matches = sorted(SESSIONS.glob(f"*{token}*.json"))
                if not matches:
                    print(f"找不到会话: {token}", file=sys.stderr)
                    return 1
                paths.extend(matches)
    else:
        paths = sorted(SESSIONS.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:6]

    header = (
        f"{'session':<40}{'steps':>6}{'cacheRead':>12}{'uncached':>10}{'output':>9}"
        f"{'prefix/step':>12}{'llm s':>8}{'tool s':>8}{'¥':>9}  title"
    )
    print(header)
    print("-" * len(header))
    items: list[dict] = []
    total = 0.0
    for path in paths:
        item = summarize(path)
        items.append(item)
        total += item["cost_cny"]
        print(
            f"{item['session'][:38]:<40}{item['steps']:>6}{item['cache_read']:>12,}"
            f"{item['uncached_input']:>10,}{item['output']:>9,}{item['prefix_per_step']:>12,}"
            f"{item['llm_ms'] / 1000:>8.1f}{item['tool_ms'] / 1000:>8.1f}{item['cost_cny']:>9.3f}"
            f"  {item['title']}"
        )
    print("-" * len(header))
    print(f"{'合计':<40}{'':>6}{'':>12}{'':>10}{'':>9}{'':>12}{'':>8}{'':>8}{total:>9.3f}")
    print(f"\n价格口径：缓存命中 ¥{PRICE_CACHE_HIT}/M、未命中 ¥{PRICE_CACHE_MISS}/M、"
          f"输出 ¥{PRICE_OUTPUT}/M（高峰翻倍，脚本按会话开始时间自动判断）")

    if json_out is not None:
        payload = {
            "measured_at": datetime.now(timezone.utc).isoformat(),
            "price_table": {
                "cache_hit": PRICE_CACHE_HIT,
                "cache_miss": PRICE_CACHE_MISS,
                "output": PRICE_OUTPUT,
            },
            "total_cost_cny": round(total, 4),
            "runs": items,
        }
        json_out.parent.mkdir(parents=True, exist_ok=True)
        json_out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"JSON: {json_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
