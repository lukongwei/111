"""增量索引与批量登记测试。

核心保证：

1. 登记一个文件的代价与**路径数**成正比，而不是与项目规模成正比；
2. 增量重建的符号/关系与全量重建**逐条一致**（含反向依赖文件）；
3. 批量登记一次命令完成，不产生 N 次全量扫描。
"""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from CORE.index import IndexDatabase, IndexService
from CORE.kernel import WorkspaceKernel


MODULE_A = '''"""模块 A。"""


def alpha(value: int) -> int:
    """返回入参。"""

    return value
'''

MODULE_B = '''"""模块 B：调用 A。"""

from a import alpha


def beta(value: int) -> int:
    return alpha(value)
'''

MODULE_C = '''"""模块 C。"""


def gamma() -> int:
    return 3
'''


class IncrementalIndexTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.project_root = self.root / "project"
        self.project_root.mkdir()
        (self.project_root / "a.py").write_bytes(MODULE_A.encode("utf-8"))
        (self.project_root / "b.py").write_bytes(MODULE_B.encode("utf-8"))
        (self.project_root / "c.py").write_bytes(MODULE_C.encode("utf-8"))
        self.database_path = self.root / "index.sqlite3"
        self.database = IndexDatabase(self.database_path)
        self.index = IndexService(self.database)
        self.project = self.index.register_project("incremental", self.project_root)
        self.index.scan_project(self.project.project_id)
        self.index.index_code(self.project.project_id)

    def tearDown(self) -> None:
        self.database.close()
        self.temp.cleanup()

    # ------------------------------------------------------------------
    def _snapshot(self) -> tuple[set, set]:
        connection = self.database.connection
        symbols = {
            (row["symbol_id"], row["qualified_name"], row["start_line"], row["end_line"])
            for row in connection.execute(
                "SELECT symbol_id, qualified_name, start_line, end_line FROM symbols "
                "WHERE project_id = ?", (self.project.project_id,),
            )
        }
        relations = {
            (row["source_type"], row["source_id"], row["relation_type"],
             row["target_type"], row["target_id"])
            for row in connection.execute(
                "SELECT source_type, source_id, relation_type, target_type, target_id "
                "FROM relations WHERE project_id = ?", (self.project.project_id,),
            )
        }
        return symbols, relations

    def _indexed_paths(self) -> set[str]:
        return {
            row["current_path"] for row in self.database.connection.execute(
                "SELECT current_path FROM files WHERE project_id = ? AND status = 'active'",
                (self.project.project_id,),
            )
        }

    def test_refresh_paths_cost_is_proportional_to_paths_not_project(self) -> None:
        result = self.index.refresh_paths(self.project.project_id, ["a.py"])
        self.assertEqual(result["mode"], "incremental")
        # 项目里有 3 个文件，但只处理点名的 1 个。
        self.assertEqual(result["scanned_count"], 1)
        self.assertEqual(result["paths"], ["a.py"])

    def test_refresh_paths_detects_new_changed_and_deleted(self) -> None:
        (self.project_root / "d.py").write_bytes(MODULE_C.encode("utf-8"))
        (self.project_root / "a.py").write_bytes(
            (MODULE_A + "\n\ndef alpha_extra() -> int:\n    return 1\n").encode("utf-8")
        )
        (self.project_root / "c.py").unlink()

        result = self.index.refresh_paths(self.project.project_id, ["d.py", "a.py", "c.py"])
        self.assertEqual(result["added_count"], 1)
        self.assertEqual(result["changed_count"], 1)
        self.assertEqual(result["deleted_count"], 1)
        self.assertEqual(self._indexed_paths(), {"a.py", "b.py", "d.py"})
        # 删除是 tombstone，不是物理删除。
        tombstone = self.database.connection.execute(
            "SELECT status FROM files WHERE project_id = ? AND current_path = 'c.py'",
            (self.project.project_id,),
        ).fetchone()
        self.assertEqual(tombstone["status"], "deleted")

    def test_refresh_paths_unchanged_file_is_cheap_and_does_not_rehash(self) -> None:
        first = self.index.refresh_paths(self.project.project_id, ["b.py"])
        self.assertEqual(first["unchanged_count"], 1)
        self.assertEqual(first["hash_recomputed_count"], 0)

    def test_refresh_paths_rejects_unsafe_paths(self) -> None:
        for bad in ("../outside.py", "/etc/passwd", "C:/Windows/system32/x.py", ""):
            with self.assertRaises(ValueError):
                self.index.refresh_paths(self.project.project_id, [bad])
        with self.assertRaises(ValueError):
            self.index.refresh_paths(self.project.project_id, [])

    def test_incremental_code_index_matches_full_rebuild(self) -> None:
        """增量重建的结果必须与全量重建逐条一致（含反向依赖文件）。"""

        (self.project_root / "a.py").write_bytes(
            ('"""模块 A（改过，行号变了）。"""\n\n\n# 新注释\n\n\n'
             "def alpha(value: int) -> int:\n    return value\n").encode("utf-8")
        )
        self.index.refresh_paths(self.project.project_id, ["a.py"])
        incremental = self.index.index_code_paths(self.project.project_id, ["a.py"])
        self.assertGreaterEqual(incremental["files"], 2)  # a.py 与调用它的 b.py 一起重建

        incremental_snapshot = self._snapshot()
        self.index.index_code(self.project.project_id)  # 全量重建
        full_snapshot = self._snapshot()
        self.assertEqual(incremental_snapshot, full_snapshot)

        # b.py 指向 a.alpha 的 calls 关系必须仍然有效（Symbol ID 已随行号变化）。
        relations = self._snapshot()[1]
        calls = [item for item in relations if item[2] == "calls"]
        self.assertTrue(calls)
        target_ids = {item[4] for item in calls}
        live_symbols = {
            row["symbol_id"] for row in self.database.connection.execute(
                "SELECT symbol_id FROM symbols WHERE project_id = ?",
                (self.project.project_id,),
            )
        }
        self.assertTrue(target_ids <= live_symbols)

    def test_incremental_code_index_only_touches_named_files(self) -> None:
        result = self.index.index_code_paths(self.project.project_id, ["c.py"])
        # c.py 没有反向依赖，所以只重建它自己。
        self.assertEqual(result["files"], 1)

    def test_incremental_code_index_keeps_unrelated_relations(self) -> None:
        before = self._snapshot()[1]
        (self.project_root / "c.py").write_bytes(
            '"""模块 C。"""\n\n\ndef gamma() -> int:\n    return 4\n'.encode("utf-8")
        )
        self.index.refresh_paths(self.project.project_id, ["c.py"])
        self.index.index_code_paths(self.project.project_id, ["c.py"])
        after = self._snapshot()[1]
        # a→b 的 imports 关系没有被误删（只重建了 c.py）
        self.assertTrue(before & after)
        self.assertTrue(any(item[2] == "imports" for item in before & after))


class BatchRecordFileChangeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.project_root = self.root / "project"
        self.project_root.mkdir()
        (self.project_root / "a.py").write_bytes(MODULE_A.encode("utf-8"))
        (self.project_root / "b.py").write_bytes(MODULE_B.encode("utf-8"))
        self.database = IndexDatabase(self.root / "index.sqlite3")
        self.kernel = WorkspaceKernel(self.database)
        self.index = IndexService(self.database)
        self.project = self.index.register_project("batch", self.project_root)
        self.index.scan_project(self.project.project_id)
        self.index.index_code(self.project.project_id)

    def tearDown(self) -> None:
        self.database.close()
        self.temp.cleanup()

    def _run_count(self) -> int:
        return self.database.connection.execute(
            "SELECT COUNT(*) FROM index_runs WHERE project_id = ?", (self.project.project_id,),
        ).fetchone()[0]

    def _write_and_record(self, name: str, content: str) -> dict:
        (self.project_root / name).write_bytes(content.encode("utf-8"))
        return self.kernel.execute({
            "actor": "ai",
            "operation": "record_file_change",
            "project_id": self.project.project_id,
            "parameters": {"path": name},
            "reason": "登记文件变化",
        })

    def test_single_record_does_not_rescan_whole_project(self) -> None:
        before = self._run_count()
        result = self._write_and_record("new.py", 'def new_fn():\n    return 1\n')
        self.assertTrue(result["ok"], result["error"])
        self.assertEqual(self._run_count(), before + 1)
        refresh = result["data"]["refresh"]
        self.assertEqual(refresh["mode"], "incremental")
        self.assertEqual(refresh["scanned_count"], 1)  # 项目现在有 3 个文件，只扫 1 个

    def test_batch_record_registers_many_files_in_one_command(self) -> None:
        before = self._run_count()
        (self.project_root / "x.py").write_bytes('def x():\n    return 1\n'.encode("utf-8"))
        (self.project_root / "y.py").write_bytes('def y():\n    return 2\n'.encode("utf-8"))
        (self.project_root / "z.md").write_bytes("# 说明\n".encode("utf-8"))
        result = self.kernel.execute({
            "actor": "ai",
            "operation": "record_file_changes",
            "project_id": self.project.project_id,
            "parameters": {"paths": ["x.py", "y.py", "z.md"]},
            "reason": "批量登记一个模块的三个文件",
        })
        self.assertTrue(result["ok"], result["error"])
        payload = result["data"]
        self.assertEqual(payload["paths"], ["x.py", "y.py", "z.md"])
        self.assertEqual(payload["actions"], ["created", "created", "created"])
        self.assertEqual(len(payload["files"]), 3)
        # 一次命令 = 一次增量刷新（而不是 3 次全量扫描）
        self.assertEqual(self._run_count(), before + 1)
        self.assertEqual(payload["refresh"]["scanned_count"], 3)
        self.assertEqual(payload["code_index"]["files"], 2)  # 只有 .py 进代码索引

    def test_batch_record_requires_paths(self) -> None:
        result = self.kernel.execute({
            "actor": "ai", "operation": "record_file_changes",
            "project_id": self.project.project_id,
            "parameters": {"paths": []}, "reason": "空数组必须被拒绝",
        })
        self.assertFalse(result["ok"])
        self.assertIn("paths", result["error"])

    def test_batch_record_rejects_unsafe_paths(self) -> None:
        result = self.kernel.execute({
            "actor": "ai", "operation": "record_file_changes",
            "project_id": self.project.project_id,
            "parameters": {"paths": ["../escape.py"]}, "reason": "越界路径必须被拒绝",
        })
        self.assertFalse(result["ok"])
        self.assertIn("safe", result["error"])

    def test_recorded_change_updates_symbols_and_relations(self) -> None:
        result = self._write_and_record(
            "a.py",
            '"""模块 A（改）。"""\n\n\ndef alpha(value: int) -> int:\n    return value\n',
        )
        self.assertTrue(result["ok"], result["error"])
        self.assertEqual(result["data"]["action"], "updated")
        symbols = self.database.connection.execute(
            "SELECT qualified_name FROM symbols WHERE project_id = ?",
            (self.project.project_id,),
        ).fetchall()
        self.assertIn("alpha", {row["qualified_name"] for row in symbols})
        live = {
            row["symbol_id"] for row in self.database.connection.execute(
                "SELECT symbol_id FROM symbols WHERE project_id = ?",
                (self.project.project_id,),
            )
        }
        dangling = [
            row["target_id"] for row in self.database.connection.execute(
                "SELECT target_id FROM relations WHERE project_id = ? AND target_type = 'symbol'",
                (self.project.project_id,),
            ) if row["target_id"] not in live
        ]
        self.assertEqual(dangling, [])


if __name__ == "__main__":
    unittest.main()
