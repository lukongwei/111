"""读窗口经济性的单元与端到端测试。

覆盖两件事：

1. ``window_policy`` 的边界：一步的成本与多读的 token 在哪个窗口大小上打平，
   以及文件大小、剩余步数、绝对上限三者如何共同决定窗口。
2. Gateway 的默认行为：不显式给 ``start_line`` 时返回"经济窗口"，
   超出时带 ``next_start_line``，收尾阶段（剩余步数少）则整读。
"""

from pathlib import Path
import tempfile
import unittest

from CORE.gateway import ContextGateway
from CORE.gateway.window_policy import (
    MAX_WINDOW_TOKENS,
    MIN_WINDOW_TOKENS,
    break_even_tokens,
    optimal_read_tokens,
    slice_window,
)
from CORE.index import IndexDatabase, IndexService
from CORE.protocol import ContextBudget


class WindowPolicyTests(unittest.TestCase):
    def test_break_even_matches_derivation(self) -> None:
        # 0.0055 / (0.02e-6 * 60) = 4583.33
        self.assertEqual(break_even_tokens(60), 4583)
        self.assertGreater(break_even_tokens(20), break_even_tokens(60))

    def test_budget_shrinks_with_remaining_steps(self) -> None:
        budgets = [break_even_tokens(steps) for steps in (10, 30, 60, 120)]
        self.assertEqual(budgets, sorted(budgets, reverse=True))

    def test_small_file_is_read_whole(self) -> None:
        self.assertEqual(optimal_read_tokens(2_000, remaining_steps=60), 2_000)

    def test_large_file_is_capped_at_economic_window(self) -> None:
        self.assertEqual(optimal_read_tokens(90_000, remaining_steps=60), 4583)

    def test_late_stage_reads_whole_file(self) -> None:
        # 剩余 10 步时经济窗口 27,500 token，文件只有 9,000 → 整读
        self.assertEqual(optimal_read_tokens(9_000, remaining_steps=10), 9_000)

    def test_absolute_cap_is_respected(self) -> None:
        self.assertEqual(optimal_read_tokens(500_000, remaining_steps=1), MAX_WINDOW_TOKENS)

    def test_minimum_window_floor(self) -> None:
        # 剩余 10,000 步时经济窗口只有几十 token，用下限兜底
        self.assertEqual(optimal_read_tokens(500_000, remaining_steps=10_000), MIN_WINDOW_TOKENS)

    def test_slice_window_reports_next_start_line(self) -> None:
        content = "\n".join(f"line_{index:04d} = {index}" for index in range(1, 201))
        text, start, end, next_start = slice_window(content, 1, max_tokens=100)
        self.assertEqual(start, 1)
        self.assertLess(end, 200)
        self.assertEqual(next_start, end + 1)
        self.assertLessEqual(len(text.splitlines()), end)

    def test_slice_window_can_cover_whole_file(self) -> None:
        content = "a = 1\nb = 2\n"
        text, start, end, next_start = slice_window(content, 1, max_tokens=10_000)
        self.assertEqual((start, end, next_start), (1, 2, None))
        self.assertIn("b = 2", text)


class GatewayAutoWindowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.project_root = self.root / "project"
        self.project_root.mkdir()
        # 约 1200 行 / 28k 字符 ≈ 7k token：在"剩余 60 步"下会被截断，在"剩余 10 步"下整读。
        self.big_lines = [
            f"value_{index:05d} = {index}  # padding" for index in range(1, 1201)
        ]
        (self.project_root / "big.py").write_text(
            "\n".join(self.big_lines) + "\n", encoding="utf-8"
        )
        (self.project_root / "small.py").write_text("def helper():\n    return 1\n", encoding="utf-8")
        self.db = IndexDatabase(self.root / "index.sqlite3")
        self.addCleanup(self.db.close)
        self.index = IndexService(self.db)
        self.project = self.index.register_project("project", self.project_root)
        self.index.scan_project(self.project.project_id)
        self.index.index_code(self.project.project_id)
        budget = ContextBudget(
            max_total_tokens=5_000_000,
            max_files=200,
            max_read_operations=200,
            max_single_file_tokens=20_000,
            max_request_count=500,
        )
        self.gateway = ContextGateway(self.index, budget=budget)
        files = {item.current_path: item.file_id for item in self.index.list_files(self.project.project_id)}
        self.big_id = files["big.py"]
        self.small_id = files["small.py"]

    def _read(self, file_id: str, **extra):
        payload = {"op": "read", "project_id": self.project.project_id, "id": file_id}
        payload.update(extra)
        response = self.gateway.handle(payload)
        self.assertTrue(response.ok, response.error)
        return response.data

    def test_auto_window_truncates_big_file_mid_task(self) -> None:
        data = self._read(self.big_id, remaining_steps=60)
        self.assertEqual(data["window"], "auto")
        self.assertTrue(data["truncated"])
        self.assertEqual(data["total_lines"], 1200)
        self.assertEqual(data["next_start_line"], data["end_line"] + 1)
        self.assertLess(data["tokens"], 6_000)
        self.assertLess(data["end_line"], 1200)

    def test_auto_window_reads_whole_file_near_the_end(self) -> None:
        data = self._read(self.big_id, remaining_steps=10)
        self.assertEqual(data["window"], "auto")
        self.assertFalse(data["truncated"])
        self.assertIsNone(data["next_start_line"])
        self.assertEqual(data["end_line"], 1200)

    def test_small_file_is_not_truncated(self) -> None:
        data = self._read(self.small_id, remaining_steps=60)
        self.assertFalse(data["truncated"])
        self.assertIn("def helper", data["content"])

    def test_explicit_window_is_unchanged(self) -> None:
        data = self._read(self.big_id, start_line=10, end_line=20)
        self.assertEqual(data["kind"], "lines")
        self.assertEqual((data["start_line"], data["end_line"]), (10, 20))
        self.assertNotIn("window", data)
        self.assertNotIn("next_start_line", data)


if __name__ == "__main__":
    unittest.main()
