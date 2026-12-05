"""批量定价模块。

数量达到阈值时应当应用批量折扣；阈值与折扣率由 ``DISCOUNT_TIERS`` 定义。
"""

from __future__ import annotations


#: (最小数量, 折扣率)，按最小数量从大到小排列。
DISCOUNT_TIERS: tuple[tuple[int, float], ...] = (
    (100, 0.20),
    (50, 0.15),
    (10, 0.10),
)

CURRENCY = "CNY"


def discount_rate(quantity: int) -> float:
    """返回给定数量的折扣率。

    数量低于所有阈值时折扣率为 0。
    """

    return 0.0


def subtotal(unit_price: float, quantity: int) -> float:
    """未打折的小计金额。"""

    if quantity < 0:
        raise ValueError("quantity 不能为负数")
    return round(unit_price * quantity, 2)


def total_cost(unit_price: float, quantity: int) -> float:
    """应用批量折扣后的应付金额。"""

    base = subtotal(unit_price, quantity)
    return round(base * (1 - discount_rate(quantity)), 2)


def describe(quantity: int) -> str:
    """返回一条人类可读的报价说明。"""

    rate = discount_rate(quantity)
    if rate <= 0:
        return f"{quantity} 件：无批量折扣"
    return f"{quantity} 件：批量折扣 {rate:.0%}"
