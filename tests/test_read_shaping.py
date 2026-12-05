"""读内容整形测试：Gateway 行范围读取、摘要化、按需取正文与会话工作集。"""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from CORE.context import ContextEngine, read_summary
from CORE.context.shaping import (
    content_fingerprint,
    diff_lines,
    estimate_tokens,
    python_outline,
    select_lines,
)
from CORE.gateway import ContextGateway
from CORE.index import IndexDatabase, IndexService
from CORE.protocol import GatewayRequest


SAMPLE = '''"""示例模块。"""

from __future__ import annotations

LIMIT = 3


def clamp(value: int) -> int:
    """截断到上限。"""

    return min(value, LIMIT)


class Box:
    """一个箱子。"""

    def open(self) -> int:
        return 1
'''

#: 足够大、摘要才划算的文件（小文件直接给正文更便宜）。
LARGE = '"""大模块。"""\n\n\n' + "\n\n\n".join(
    f'def func_{index}(value: int) -> int:\n    """第 {index} 个函数。"""\n\n    return value + {index}'
    for index in range(40)
) + "\n"


class ShapingTests(unittest.TestCase):
    def test_estimate_tokens_matches_context_engine_heuristic(self) -> None:
        self.assertEqual(estimate_tokens(""), 0)
        self.assertEqual(estimate_tokens("abcd"), 1)
        self.assertEqual(estimate_tokens("a" * 400), 100)

    def test_python_outline_lists_top_level_and_methods(self) -> None:
        outline = python_outline(SAMPLE)
        names = [item["name"] for item in outline]
        self.assertEqual(names, ["clamp", "Box", "Box.open"])
        kinds = {item["name"]: item["kind"] for item in outline}
        self.assertEqual(kinds["clamp"], "function")
        self.assertEqual(kinds["Box"], "class")
        self.assertEqual(kinds["Box.open"], "method")
        clamp = next(item for item in outline if item["name"] == "clamp")
        self.assertEqual(clamp["doc"], "截断到上限。")
        self.assertIn("def clamp", clamp["signature"])
        self.assertGreaterEqual(clamp["end_line"], clamp["start_line"])

    def test_python_outline_returns_empty_on_syntax_error(self) -> None:
        self.assertEqual(python_outline("def broken(:\n"), [])

    def test_read_summary_prefers_structure_and_reports_scale(self) -> None:
        shaped = read_summary("src/big.py", LARGE)
        self.assertEqual(shaped["lines"], len(LARGE.splitlines()))
        self.assertEqual(shaped["bytes"], len(LARGE.encode("utf-8")))
        self.assertEqual(shaped["fingerprint"], content_fingerprint(LARGE))
        self.assertIn("def func_0", shaped["summary"])
        self.assertNotIn("return value + 0", shaped["summary"])
        self.assertLess(shaped["summary_tokens"], shaped["full_tokens"])
        self.assertFalse(shaped["inline_full_text"])
        # 摘要必须说明"这只是摘要、正文要按行取"
        self.assertIn("摘要", shaped["summary"])
        self.assertIn("start_line", shaped["summary"])

    def test_small_file_is_returned_inline_because_summary_would_be_bigger(self) -> None:
        shaped = read_summary("src/mod.py", SAMPLE)
        self.assertTrue(shaped["inline_full_text"])
        self.assertIn("return min(value, LIMIT)", shaped["summary"])
        self.assertLessEqual(shaped["summary_tokens"], shaped["full_tokens"] + 20)

    def test_read_summary_falls_back_to_preview_for_non_python(self) -> None:
        text = "\n".join(f"这是第 {index} 行的说明文字，用来把文件撑到摘要划算的规模。" for index in range(1, 401))
        shaped = read_summary("README.md", text, preview_lines=5)
        self.assertEqual(shaped["symbols"], [])
        self.assertFalse(shaped["inline_full_text"])
        self.assertIn("第 5 行", shaped["summary"])
        self.assertNotIn("第 6 行", shaped["summary"])
        self.assertIn("未列出", shaped["summary"])
        self.assertLess(shaped["summary_tokens"], shaped["full_tokens"])

    def test_read_summary_is_lossless_because_pointers_can_fetch_lines(self) -> None:
        shaped = read_summary("src/mod.py", SAMPLE)
        rebuilt = "\n".join(
            select_lines(SAMPLE, start, min(start + 4, shaped["lines"]))
            for start in range(1, shaped["lines"] + 1, 5)
        )
        self.assertEqual(rebuilt, SAMPLE.rstrip("\n"))

    def test_select_lines_boundaries(self) -> None:
        self.assertEqual(select_lines("a\nb\nc", 1, 3), "a\nb\nc")
        self.assertEqual(select_lines("a\nb\nc", 2, 2), "b")
        self.assertEqual(select_lines("a\nb\nc", 2, 99), "b\nc")
        with self.assertRaises(ValueError):
            select_lines("a\nb", 0, 1)
        with self.assertRaises(ValueError):
            select_lines("a\nb", 3, 2)
        with self.assertRaises(ValueError):
            select_lines("a\nb", 5, 6)

    def test_diff_lines_reports_only_changes(self) -> None:
        before = LARGE
        after = before.replace("return value + 7", "return value + 700", 1)
        change = diff_lines(before, after)
        self.assertTrue(change["changed"])
        self.assertEqual(change["added_lines"], 1)
        self.assertEqual(change["removed_lines"], 1)
        self.assertIn("+    return value + 700", change["diff"])
        self.assertLess(change["diff_tokens"], change["full_tokens"])
        same = diff_lines(before, before)
        self.assertFalse(same["changed"])


class GatewayLineWindowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.project_root = self.root / "project"
        self.project_root.mkdir()
        (self.project_root / "mod.py").write_text(SAMPLE, encoding="utf-8")
        (self.project_root / "notes.md").write_text(
            "\n".join(f"line {index}" for index in range(1, 31)), encoding="utf-8",
        )
        self.database_path = self.root / "index.sqlite3"
        with IndexDatabase(self.database_path) as database:
            index = IndexService(database)
            self.project = index.register_project("shaping", self.project_root)
            index.scan_project(self.project.project_id)
            index.index_code(self.project.project_id)
            self.file_id = next(
                record.file_id for record in index.list_files(self.project.project_id)
                if record.current_path == "mod.py"
            )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _gateway(self):
        """在 ``with IndexDatabase(...)`` 内部使用，避免 Windows 上临时库被连接占用。"""

        return None

    def test_read_line_window_returns_exact_lines(self) -> None:
        with IndexDatabase(self.database_path) as database:
            gateway = ContextGateway(IndexService(database))
            response = gateway.handle(GatewayRequest(
                op="read", project_id=self.project.project_id, agent="t",
                id=self.file_id, start_line=8, end_line=12,
            ))
        self.assertTrue(response.ok, response.error)
        self.assertEqual(response.data["kind"], "lines")
        self.assertEqual(response.data["start_line"], 8)
        self.assertEqual(response.data["end_line"], 12)
        self.assertIn("def clamp", response.data["content"])
        self.assertNotIn("class Box", response.data["content"])
        self.assertEqual(response.data["content"], select_lines(SAMPLE, 8, 12))

    def test_read_without_window_still_returns_full_content(self) -> None:
        with IndexDatabase(self.database_path) as database:
            gateway = ContextGateway(IndexService(database))
            response = gateway.handle(GatewayRequest(
                op="read", project_id=self.project.project_id, agent="t", id=self.file_id,
            ))
        self.assertTrue(response.ok)
        self.assertEqual(response.data["kind"], "file")
        # 换行已归一化：无论磁盘上是 LF 还是 CRLF，返回的文本一致。
        self.assertEqual(response.data["content"], SAMPLE)

    def test_read_window_chunks_reassemble_original(self) -> None:
        total = len(SAMPLE.splitlines())
        pieces = []
        with IndexDatabase(self.database_path) as database:
            gateway = ContextGateway(IndexService(database))
            for start in range(1, total + 1, 4):
                response = gateway.handle(GatewayRequest(
                    op="read", project_id=self.project.project_id, agent="t",
                    id=self.file_id, start_line=start, end_line=start + 3,
                ))
                self.assertTrue(response.ok, response.error)
                pieces.append(response.data["content"])
        self.assertEqual("\n".join(pieces), SAMPLE.rstrip("\n"))

    def test_read_out_of_range_is_rejected_with_clear_error(self) -> None:
        with IndexDatabase(self.database_path) as database:
            gateway = ContextGateway(IndexService(database))
            response = gateway.handle(GatewayRequest(
                op="read", project_id=self.project.project_id, agent="t",
                id=self.file_id, start_line=9999, end_line=10000,
            ))
        self.assertFalse(response.ok)
        self.assertIn("超出文件行数", response.error or "")

    def test_symbol_read_respects_line_window_override(self) -> None:
        with IndexDatabase(self.database_path) as database:
            index = IndexService(database)
            symbol = next(
                item for item in index.list_symbols(self.project.project_id)
                if item["qualified_name"].endswith("clamp")
            )
            gateway = ContextGateway(index)
            response = gateway.handle(GatewayRequest(
                op="read", project_id=self.project.project_id, agent="t",
                id=symbol["symbol_id"], start_line=9, end_line=10,
            ))
        self.assertTrue(response.ok, response.error)
        self.assertEqual(response.data["kind"], "symbol")
        self.assertEqual(response.data["content"], select_lines(SAMPLE, 9, 10))

    def test_request_validation_for_line_fields(self) -> None:
        with self.assertRaises(ValueError):
            GatewayRequest.from_dict({"op": "read", "project_id": "P", "start_line": 0})
        with self.assertRaises(ValueError):
            GatewayRequest.from_dict({
                "op": "read", "project_id": "P", "start_line": 5, "end_line": 2,
            })
        with self.assertRaises(ValueError):
            GatewayRequest.from_dict({"op": "read", "project_id": "P", "start_line": "8"})
        request = GatewayRequest.from_dict({
            "op": "read", "project_id": "P", "start_line": 4, "end_line": 9,
        })
        self.assertEqual(request.line_window, (4, 9))
        self.assertIsNone(GatewayRequest.from_dict({"op": "read", "project_id": "P"}).line_window)


class ContextEngineShapingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.project_root = self.root / "project"
        self.project_root.mkdir()
        (self.project_root / "mod.py").write_text(SAMPLE, encoding="utf-8")
        self.database_path = self.root / "index.sqlite3"
        with IndexDatabase(self.database_path) as database:
            index = IndexService(database)
            self.project = index.register_project("ctx", self.project_root)
            index.scan_project(self.project.project_id)
            index.index_code(self.project.project_id)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_context_items_carry_summary_and_outline_not_full_text(self) -> None:
        (self.project_root / "big.py").write_bytes(LARGE.encode("utf-8"))
        with IndexDatabase(self.database_path) as database:
            index = IndexService(database)
            index.scan_project(self.project.project_id)
            index.index_code(self.project.project_id)
            gateway = ContextGateway(index)
            package = ContextEngine(gateway).assemble(
                self.project.project_id, "func_1 func_2 big.py", max_items=3,
            )
        self.assertTrue(package.items)
        item = next(item for item in package.items if item.path == "big.py")
        # 摘要：有结构、没有整份正文
        self.assertIn("def func_0", item.content or "")
        self.assertNotIn("return value + 0", item.content or "")
        self.assertTrue(item.outline)
        self.assertIsNotNone(item.full_tokens)
        self.assertLess(estimate_tokens(item.content or ""), item.full_tokens)

    def test_summary_plus_line_fetch_still_reaches_original_text(self) -> None:
        (self.project_root / "big.py").write_bytes(LARGE.encode("utf-8"))
        with IndexDatabase(self.database_path) as database:
            index = IndexService(database)
            index.scan_project(self.project.project_id)
            index.index_code(self.project.project_id)
            gateway = ContextGateway(index)
            package = ContextEngine(gateway).assemble(
                self.project.project_id, "func_1 func_2 big.py", max_items=3,
            )
            item = next(item for item in package.items if item.path == "big.py")
            body = next(entry for entry in item.outline if entry["name"] == "func_0")
            response = gateway.handle(GatewayRequest(
                op="read", project_id=self.project.project_id, agent="t", id=item.id,
                start_line=body["start_line"], end_line=body["end_line"],
            ))
        self.assertTrue(response.ok, response.error)
        self.assertIn("return value + 0", response.data["content"])


if __name__ == "__main__":
    unittest.main()
