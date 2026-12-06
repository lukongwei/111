"""读窗口的边际成本模型：一次取多少行，由文件大小与剩余步数决定。

## 为什么需要这个函数

Agent 的每一步都要把整段历史重发一次。E1 实测：一步的边际成本约 **¥0.0055**
（约 11 万 token 前缀、deepseek-flash 缓存价），而多读 1 token 只在下一次之前
的每一步各付一次缓存价（**¥0.02 / 百万 token**）。

两者相等时，就得到「一次读多少 token 才值」的边界：

    一步的钱 = 多读的 token × 缓存价 × 剩余步数
    token*  = 0.0055 / (0.02 × 10⁻⁶ × R)  =  275_000 / R

- 剩余 60 步：一次最多读 ≈4,600 token（≈460 行）
- 剩余 20 步：≈13,700 token（≈1,370 行）
- 剩余 10 步：≈27,500 token，受绝对上限（默认 20,000）截断 → 多数文件可整读

所以「窗口调大」有定量边界：**越接近收尾，越应该整读**；固定的 80 行在任何阶段都偏小。

## 边界条件

- 文件本身比经济窗口小：整读，一步到位。
- 向下取整到 ``minimum``：窗口小到几百 token 时，"再省一点 token"已经不值一次往返。
- 向上不超过 ``cap``（默认 20,000，与 ``max_single_file_tokens`` 对齐）。

注意：这是**上限**，不是目标。如果定位（map/符号）已经给出精确行号，
读「那一小段 + 少量上下文」仍然更便宜；经济窗口回答的是"最多值得一次取多少"。
"""

from __future__ import annotations

#: 一步的边际成本（元）。来自 E1：ON 臂 127 步 / ¥0.707，前缀约 12 万 token。
STEP_COST_CNY = 0.0055

#: 缓存命中的输入单价（元 / token）：¥0.02 / 百万 token。
CACHE_HIT_CNY = 0.02 / 1_000_000

#: 不知道剩余步数时的保守默认值（约等于一次维护任务的中段）。
DEFAULT_REMAINING_STEPS = 60

#: 单次读取的下限：再小就退化成"多走一步换几百 token"，不划算。
MIN_WINDOW_TOKENS = 300

#: 单次读取的绝对上限，与 Gateway 预算的 ``max_single_file_tokens`` 对齐。
MAX_WINDOW_TOKENS = 20_000


def break_even_tokens(
    remaining_steps: int,
    step_cost_cny: float = STEP_COST_CNY,
    cache_price_cny: float = CACHE_HIT_CNY,
) -> int:
    """多读 1 token 与多走 1 步打平时的窗口大小（token）。"""

    remaining = max(1, int(remaining_steps))
    if cache_price_cny <= 0:
        return MAX_WINDOW_TOKENS
    budget = step_cost_cny / (cache_price_cny * remaining)
    return int(budget)


def optimal_read_tokens(
    file_tokens: int,
    remaining_steps: int = DEFAULT_REMAINING_STEPS,
    cap: int = MAX_WINDOW_TOKENS,
    minimum: int = MIN_WINDOW_TOKENS,
) -> int:
    """一次读取最多值得给多少 token。

    返回 min(文件大小, 经济窗口)；文件比经济窗口小时整读。
    """

    if file_tokens <= 0:
        return 0
    budget = min(int(cap), break_even_tokens(remaining_steps))
    budget = max(int(minimum), budget)
    return min(int(file_tokens), budget)


def estimate_tokens(text: str) -> int:
    """与 CORE.context.shaping 相同口径的确定性 Token 估算。"""

    return max(1, (len(text) + 3) // 4) if text else 0


def lines_for_tokens(content: str, start_line: int, max_tokens: int) -> int:
    """从 ``start_line``（1-based）开始，最多多少行还不超过 ``max_tokens``。

    返回**结束行号**（含）；至少返回 ``start_line``，保证不会给出空窗口。
    """

    lines = content.splitlines()
    total = len(lines)
    if total == 0:
        return 0
    start = max(1, min(int(start_line), total))
    end = start
    chars = 0
    for index in range(start - 1, total):
        chars += len(lines[index]) + 1
        tokens = (chars + 3) // 4
        if tokens > max_tokens and index > start - 1:
            break
        end = index + 1
    return end


def slice_window(
    content: str,
    start_line: int,
    max_tokens: int,
    min_end_line: int | None = None,
) -> tuple[str, int, int, int | None]:
    """按经济窗口切一段正文。

    ``min_end_line`` 用于保证"至少包含整个符号"：即使它超出窗口预算，
    也不把符号切成两半（符号本身通常几十行，不会破坏预算）。
    返回 ``(text, start_line, end_line, next_start_line)``；
    没有截断时 ``next_start_line`` 为 ``None``。
    """

    lines = content.splitlines()
    total = len(lines)
    if total == 0:
        return "", 1, 1, None
    start = max(1, min(int(start_line), total))
    end = lines_for_tokens(content, start, max_tokens)
    if min_end_line is not None:
        end = max(end, min(int(min_end_line), total))
    if start == 1 and end >= total:
        # 整读时原样返回：拼接行会丢掉末尾换行，改变"未截断 = 原文"的契约。
        return content, start, total, None
    text = "\n".join(lines[start - 1:end])
    next_start = end + 1 if end < total else None
    return text, start, end, next_start
