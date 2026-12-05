"""验收测试：批量折扣必须按 DISCOUNT_TIERS 生效。"""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pricing.pricing import DISCOUNT_TIERS, describe, discount_rate, subtotal, total_cost  # noqa: E402


class DiscountRateTests(unittest.TestCase):
    def test_no_discount_below_first_tier(self) -> None:
        self.assertEqual(discount_rate(1), 0.0)
        self.assertEqual(discount_rate(9), 0.0)
        self.assertEqual(describe(9), "9 件：无批量折扣")

    def test_first_tier_applies(self) -> None:
        self.assertEqual(discount_rate(10), 0.10)
        self.assertEqual(discount_rate(49), 0.10)

    def test_higher_tiers_apply(self) -> None:
        self.assertEqual(discount_rate(50), 0.15)
        self.assertEqual(discount_rate(100), 0.20)
        self.assertEqual(discount_rate(1000), 0.20)

    def test_tier_table_is_ordered_descending(self) -> None:
        minimums = [minimum for minimum, _ in DISCOUNT_TIERS]
        self.assertEqual(minimums, sorted(minimums, reverse=True))


class TotalCostTests(unittest.TestCase):
    def test_small_order_has_no_discount(self) -> None:
        self.assertAlmostEqual(subtotal(10.0, 9), 90.0)
        self.assertAlmostEqual(total_cost(10.0, 9), 90.0)

    def test_ten_units_get_ten_percent_off(self) -> None:
        self.assertAlmostEqual(total_cost(10.0, 10), 90.0)

    def test_fifty_units_get_fifteen_percent_off(self) -> None:
        self.assertAlmostEqual(total_cost(4.0, 50), 170.0)

    def test_hundred_units_get_twenty_percent_off(self) -> None:
        self.assertAlmostEqual(total_cost(2.0, 100), 160.0)

    def test_negative_quantity_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            total_cost(10.0, -1)


if __name__ == "__main__":
    unittest.main()
