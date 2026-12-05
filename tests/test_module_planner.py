"""Unit tests for deterministic module-boundary proposals."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from CORE.index import IndexDatabase, IndexService
from CORE.kernel import ModulePlanner, ModulePlannerConfig


class ModulePlannerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.project = self.root / "project"
        (self.project / "alpha").mkdir(parents=True)
        (self.project / "beta").mkdir(parents=True)
        (self.project / "alpha" / "a.py").write_text(
            "from alpha import b\n\ndef run():\n    return b.helper()\n", encoding="utf-8"
        )
        (self.project / "alpha" / "b.py").write_text(
            "def helper():\n    return 42\n", encoding="utf-8"
        )
        (self.project / "beta" / "c.py").write_text(
            "from beta import d\n\ndef run():\n    return d.helper()\n", encoding="utf-8"
        )
        (self.project / "beta" / "d.py").write_text(
            "def helper():\n    return 7\n", encoding="utf-8"
        )
        (self.project / "test_a.py").write_text(
            "from alpha.a import run\n\ndef test_run():\n    assert run() == 42\n", encoding="utf-8"
        )

        self.database = IndexDatabase(self.root / "index.sqlite3")
        self.index = IndexService(self.database)
        self.project_record = self.index.register_project("module-planner", self.project)
        self.index.scan_project(self.project_record.project_id)
        self.index.index_code(self.project_record.project_id)
        self.planner = ModulePlanner(self.database, index=self.index)
        self.files = {item.current_path: item.file_id for item in self.index.list_files(self.project_record.project_id)}

    def tearDown(self) -> None:
        self.database.close()
        self.temp.cleanup()

    def _add_relation(self, source_path: str, target_path: str, relation: str = "imports") -> None:
        self.database.connection.execute(
            "INSERT OR IGNORE INTO relations(project_id, source_type, source_id, relation_type, target_type, target_id) "
            "VALUES (?, 'file', ?, ?, 'file', ?)",
            (self.project_record.project_id, self.files[source_path], relation, self.files[target_path]),
        )
        self.database.connection.commit()

    def test_proposes_two_dense_file_clusters_and_excludes_tests_by_default(self) -> None:
        self._add_relation("alpha/a.py", "alpha/b.py")
        self._add_relation("beta/c.py", "beta/d.py")

        result = self.planner.propose(
            self.project_record.project_id,
            path_prefixes=["alpha", "beta"],
            config=ModulePlannerConfig(max_files_per_module=4, max_lines_per_module=2000),
        )

        self.assertEqual(result["summary"]["module_count"], 2)
        self.assertEqual(result["summary"]["assigned_files"], 4)
        paths_by_module = [set(item["path"] for item in module["files"]) for module in result["modules"]]
        self.assertIn({"alpha/a.py", "alpha/b.py"}, paths_by_module)
        self.assertIn({"beta/c.py", "beta/d.py"}, paths_by_module)
        self.assertTrue(all(module["cohesion"] > 0 for module in result["modules"]))
        self.assertTrue(all(module["evidence"] for module in result["modules"]))
        self.assertFalse(any("test_a.py" in path for paths in paths_by_module for path in paths))

    def test_file_limit_is_a_hard_constraint(self) -> None:
        self._add_relation("alpha/a.py", "alpha/b.py")
        self._add_relation("beta/c.py", "beta/d.py")

        result = self.planner.propose(
            self.project_record.project_id,
            path_prefixes=["alpha", "beta"],
            config=ModulePlannerConfig(max_files_per_module=1, max_lines_per_module=2000),
        )

        self.assertEqual(result["summary"]["module_count"], 4)
        self.assertTrue(all(module["file_count"] == 1 for module in result["modules"]))

    def test_result_is_deterministic_and_read_only(self) -> None:
        self._add_relation("alpha/a.py", "alpha/b.py")
        self._add_relation("beta/c.py", "beta/d.py")
        config = ModulePlannerConfig(max_files_per_module=4, max_lines_per_module=2000)

        first = self.planner.propose(self.project_record.project_id, path_prefixes=["alpha", "beta"], config=config)
        second = self.planner.propose(self.project_record.project_id, path_prefixes=["alpha", "beta"], config=config)

        self.assertEqual(
            json.dumps(first, ensure_ascii=False, sort_keys=True),
            json.dumps(second, ensure_ascii=False, sort_keys=True),
        )
        self.assertTrue(first["read_only"])
        self.assertEqual(first["apply_hint"]["operation"], "declare_modules")


if __name__ == "__main__":
    unittest.main()
