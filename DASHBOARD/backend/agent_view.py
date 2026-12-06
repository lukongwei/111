"""Agent 端点的返回整形层：给索引卡，不给整本书。

为什么需要它（E1 实测，2026-12-06）：

- `impact` 一次返回 4.99 万字符（并被 DSH 的 spill 机制截断）；
- `context` 每条带 2.6k 字符正文 + 4.6k 字符 outline；
- `uml` 每次 4–5 万字符，一场维护里被调 4–6 次。

这些内容进入上下文后会**一直留在那里**，之后每一步都要重发一次。
E1 的 ON 臂多出对照组的上下文里，74% 是这三类载荷的重复发送。

整形原则：**保留"去哪找"的信息，压缩"内容本身"**。需要正文时由 Agent 用
`/api/agent/request` 的 `op=read` 按行取——那才是按需付费。

只作用于 `/api/agent/*`；控制台 UI 仍读完整数据。
"""

from __future__ import annotations

import json
from typing import Any

#: 每个端点的目标上限（字符）。超过就继续压缩并标记 truncated。
CAPS: dict[str, int] = {
    # 能力说明里的操作清单是契约（调用方按清单决定能发什么命令），不能截断；
    # 所以它的上限只能定得比别的端点宽，主要靠压字符串。
    "capabilities": 10_000,
    "context": 8_000,
    "impact": 4_000,
    # events 的 payload 被接口契约依赖（测试与调用方会读 payload.goal_id 等字段），
    # 结构开销下不去，上限定 3.5k。
    "events": 3_500,
    # 白名单砍完仍有结构开销（4 张图 × 6 节点），所以上限定 6k。
    "uml": 6_000,
    # 文件地图：一次注入要能塞进开局指导文本，所以压得更狠。
    "map": 3_000,
}

#: 保留的元信息：调用方可以据此判断"我给的是指针还是全文"。
BUDGET_KEY = "_budget"


def _truncate(value: str, limit: int) -> str:
    text = value.replace("\n", " ").replace("\r", " ")
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def slim(
    payload: Any,
    *,
    drop_keys: frozenset[str] = frozenset(),
    max_list: int = 12,
    string_limit: int = 120,
) -> Any:
    """递归压缩：丢指定键、截断长列表、截断长字符串。

    只用"少给"的方式压缩，不改变已有字段的类型，避免破坏调用方的解析。
    """

    if isinstance(payload, dict):
        return {
            key: slim(value, drop_keys=drop_keys, max_list=max_list, string_limit=string_limit)
            for key, value in payload.items()
            if key not in drop_keys
        }
    if isinstance(payload, list):
        return [
            slim(item, drop_keys=drop_keys, max_list=max_list, string_limit=string_limit)
            for item in payload[:max_list]
        ]
    if isinstance(payload, str):
        return _truncate(payload, string_limit)
    return payload


def size(payload: Any) -> int:
    return len(json.dumps(payload, ensure_ascii=False, default=str))


def fit(payload: Any, endpoint: str, truncate_lists: bool = True) -> Any:
    """按端点预算压缩，并在返回体里带上 `_budget` 说明。

    `truncate_lists=False` 用于"清单类"返回（例如能力说明里的操作列表）：
    那些列表本身就是契约，截断会破坏调用方；这类端点只压缩长字符串。
    """

    cap = CAPS[endpoint]
    ladder = ((24, 120), (12, 100), (6, 80), (3, 60), (3, 40))
    if not truncate_lists:
        ladder = ((999, 160), (999, 120), (999, 90), (999, 70))
    baseline = size(payload)
    result = payload
    for max_list, string_limit in ladder:
        if size(result) + 200 <= cap:
            break
        result = payload
        if isinstance(payload, dict):
            result = slim(payload, max_list=max_list, string_limit=string_limit)
    budget = {
        "endpoint": endpoint,
        "chars": size(result),
        "cap": cap,
        "truncated": size(result) != baseline,
        "within_cap": size(result) + 200 <= cap,
    }
    if isinstance(result, dict):
        result = dict(result)
        result[BUDGET_KEY] = budget
    return result


# ----------------------------------------------------------------------
# 各端点的专用整形
# ----------------------------------------------------------------------
def shape_capabilities(data: dict) -> dict:
    """能力说明：保留端点清单与操作清单（那是契约），只压长描述。"""

    result = slim(data, max_list=999, string_limit=120)
    return fit(result, "capabilities", truncate_lists=False)


def shape_context(data: dict, include_content: bool = False) -> dict:
    """ContextPackage：默认不给正文，outline 只留符号名。"""

    drop = frozenset() if include_content else frozenset({"content"})
    result = slim(data, drop_keys=drop, max_list=12, string_limit=120)
    if not include_content and isinstance(result, dict):
        for item in result.get("items") or []:
            if not isinstance(item, dict):
                continue
            outline = item.get("outline")
            if isinstance(outline, list):
                # outline 原本是结构化符号表；只留"名字 + 行号"，够定位即可。
                names: list[str] = []
                for entry in outline:
                    if isinstance(entry, dict):
                        name = entry.get("name") or entry.get("symbol") or entry.get("kind")
                        line = entry.get("start_line") or entry.get("line")
                        if name:
                            names.append(f"{name}@{line}" if line else str(name))
                    elif isinstance(entry, str):
                        names.append(entry)
                item["outline"] = names[:40]
    return fit(result, "context")


def shape_impact(data: dict, limit: int = 12) -> dict:
    """影响候选：只留"哪个对象、多相关、为什么"。"""

    result = slim(data, max_list=limit, string_limit=140)
    return fit(result, "impact")


def shape_events(data: dict, limit: int = 20) -> dict:
    """事件日志：截断 payload，只留判断同步成败所需的信息。"""

    result = slim(data, max_list=limit, string_limit=140)
    return fit(result, "events")


#: UML 视图的字段白名单：只留"看结构、能定位"的字段。
#: 一整个视图有几百个字段，即使每个只 20 字符，结构开销也有好几千——所以必须按白名单砍。
UML_TOP_KEYS = ("project", "purpose", "diagrams", "generated_at", "stats", "truncated")
UML_DIAGRAM_KEYS = ("id", "title", "math_hint", "nodes", "edges")
UML_NODE_KEYS = ("id", "kind", "label", "name", "purpose", "function", "paths")


def _whitelist(payload: Any, keys: tuple[str, ...]) -> Any:
    if isinstance(payload, dict):
        return {key: payload[key] for key in keys if key in payload}
    return payload


def shape_map(data: dict) -> dict:
    """文件地图：路径 + 为什么相关 + 关键符号行号，压到一次注入能承受的大小。"""

    files = []
    for item in (data.get("files") or [])[:8]:
        entry = {key: item[key] for key in ("id", "path", "score", "why") if key in item}
        symbols = []
        for symbol in (item.get("symbols") or [])[:6]:
            if not isinstance(symbol, dict) or not symbol.get("name"):
                continue
            start = symbol.get("start_line")
            end = symbol.get("end_line")
            symbols.append(f"{symbol['name']}@{start}-{end}" if start else str(symbol["name"]))
        entry["symbols"] = symbols
        files.append(entry)
    result = {
        "task": data.get("task"),
        "project_id": data.get("project_id"),
        "files": files,
        "note": data.get("note"),
    }
    return fit(result, "map")


def shape_uml(data: dict) -> dict:
    """UML 视图：白名单 + 节点数受控；测试依赖的字段（purpose/paths/math_hint）保持不变。"""

    trimmed = _whitelist(data, UML_TOP_KEYS)
    diagrams = []
    for diagram in (trimmed.get("diagrams") or []) [:4]:
        entry = _whitelist(diagram, UML_DIAGRAM_KEYS)
        entry["nodes"] = [
            _whitelist(node, UML_NODE_KEYS) for node in (entry.get("nodes") or [])[:6]
        ]
        diagrams.append(entry)
    trimmed["diagrams"] = diagrams
    result = slim(trimmed, max_list=6, string_limit=100)
    return fit(result, "uml")
