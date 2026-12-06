"""模块依赖派生的幂等性与项目隔离测试。

背景（E3 黑箱实跑）：一次 `derive_module_relations` 报了
``UNIQUE constraint failed: semantic_relations...``，而且事件显示
**每次派生都会把别的项目的 42 条边退休掉**。两个缺陷都由同一个原因引起：
查询 ``existing`` 时没有按项目过滤，导致 A 项目的派生把 B 项目的边当"陈旧边"退休；
而 append-only + UNIQUE(..., state) 又让同一条边无法被退休两次。

这里固定三件事：
1. 同项目重复派生 = 幂等（只复用，不新增、不退休）；
2. 派生只影响本项目；
3. "退休 → 复活 → 再退休"不会抛唯一约束错误（第二次退休报告为 already_retired）。
"""

from pathlib import Path
import tempfile
import unittest

from CORE.index import IndexDatabase, IndexService
from CORE.kernel import WorkspaceKernel


A_SOURCE = """import b


def run():
    return b.helper()
"""

B_SOURCE = """def helper():
    return 42
"""

A_WITHOUT_IMPORT = """def run():
    return 42
"""


class DeriveRelationsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.db = IndexDatabase(self.root / "index.sqlite3")
        self.addCleanup(self.db.close)
        self.index = IndexService(self.db)
        self.kernel = WorkspaceKernel(self.db)
        self.projects = {}
        for name in ("p1", "p2"):
            root = self.root / name
            root.mkdir()
            (root / "a.py").write_text(A_SOURCE, encoding="utf-8")
            (root / "b.py").write_text(B_SOURCE, encoding="utf-8")
            project = self.index.register_project(name, root)
            self.index.scan_project(project.project_id)
            self.index.index_code(project.project_id)
            self.projects[name] = project.project_id

    # -- helpers -------------------------------------------------------

    def _execute(self, operation: str, parameters: dict, pid: str, actor: str = "alice") -> dict:
        return self.kernel.execute({
            "actor": actor,
            "operation": operation,
            "parameters": parameters,
            "reason": "test reason",
            "project_id": pid,
        })

    def _file_id(self, pid: str, relative_path: str) -> str:
        return next(
            item.file_id for item in self.index.list_files(pid)
            if item.current_path == relative_path
        )

    def _build_modules(self, pid: str) -> dict[str, str]:
        goal = self._execute("create_goal", {"title": "Goal", "description": "d"}, pid)
        self.assertTrue(goal["ok"], goal["error"])
        modules = {}
        for path, name in (("a.py", "module_a"), ("b.py", "module_b")):
            created = self._execute(
                "create_module",
                {"name": name, "function": f"{name} function", "goal_id": goal["target"]},
                pid,
            )
            self.assertTrue(created["ok"], created["error"])
            implementation = self._execute(
                "create_implementation",
                {
                    "reference_type": "file",
                    "reference_id": self._file_id(pid, path),
                    "observed_meaning": path,
                },
                pid,
            )
            self.assertTrue(implementation["ok"], implementation["error"])
            bound = self._execute(
                "bind_implementation",
                {
                    "module_id": created["target"],
                    "implementation_id": implementation["target"],
                    "rationale": "binding",
                },
                pid,
            )
            self.assertTrue(bound["ok"], bound["error"])
            modules[name] = str(created["target"])
        return modules

    def _derive(self, pid: str) -> dict:
        result = self._execute("derive_module_relations", {}, pid)
        self.assertTrue(result["ok"], result["error"])
        return result["data"]

    def _live_edges(self, pid: str) -> int:
        return self.db.connection.execute(
            "SELECT COUNT(*) FROM semantic_relations r "
            "WHERE r.relation_type = 'depends_on' AND r.source_type = 'module' "
            "AND r.state = 'active' "
            "AND NOT EXISTS (SELECT 1 FROM semantic_relations s WHERE s.supersedes_relation_id = r.relation_id) "
            "AND r.source_id IN (SELECT o.object_id FROM semantic_project_objects o "
            "                    WHERE o.project_id = ? AND o.object_type = 'module')",
            (pid,),
        ).fetchone()[0]

    # -- tests ---------------------------------------------------------

    def test_repeated_derive_is_idempotent(self) -> None:
        pid = self.projects["p1"]
        self._build_modules(pid)
        first = self._derive(pid)
        self.assertEqual(first["created_count"], 1)
        self.assertEqual(first["retired_count"], 0)

        second = self._derive(pid)
        self.assertEqual(second["created_count"], 0)
        self.assertEqual(second["reused_count"], 1)
        self.assertEqual(second["retired_count"], 0)
        self.assertEqual(self._live_edges(pid), 1)

    def test_derive_does_not_touch_other_projects(self) -> None:
        p1, p2 = self.projects["p1"], self.projects["p2"]
        self._build_modules(p1)
        self._build_modules(p2)

        self._derive(p1)
        self.assertEqual(self._live_edges(p1), 1)
        self.assertEqual(self._live_edges(p2), 0, "派生 p1 不应给 p2 建边或退休 p2 的边")

        self._derive(p2)
        self.assertEqual(self._live_edges(p1), 1, "派生 p2 不应退休 p1 的边")
        self.assertEqual(self._live_edges(p2), 1)

    def test_retire_reactivate_retire_does_not_raise(self) -> None:
        pid = self.projects["p1"]
        self._build_modules(pid)
        self._derive(pid)

        # 1) 去掉 import → 这条派生边被退休
        (self.root / "p1" / "a.py").write_text(A_WITHOUT_IMPORT, encoding="utf-8")
        self.index.scan_project(pid)
        self.index.index_code(pid)
        retired = self._derive(pid)
        self.assertEqual(retired["retired_count"], 1)
        self.assertEqual(self._live_edges(pid), 0)

        # 2) import 回来 → 新一轮 active 行（generation 递增），不撞唯一约束
        (self.root / "p1" / "a.py").write_text(A_SOURCE, encoding="utf-8")
        self.index.scan_project(pid)
        self.index.index_code(pid)
        revived = self._derive(pid)
        self.assertEqual(revived["created_count"], 1)
        self.assertTrue(revived["created"][0].get("reactivated"))
        self.assertEqual(self._live_edges(pid), 1)

        # 3) 再去掉 → 第二代也能被退休，循环闭合
        (self.root / "p1" / "a.py").write_text(A_WITHOUT_IMPORT, encoding="utf-8")
        self.index.scan_project(pid)
        self.index.index_code(pid)
        again = self._derive(pid)
        self.assertEqual(again["retired_count"], 1)
        self.assertEqual(self._live_edges(pid), 0)

        # 4) 再来一轮，证明不是只能循环一次
        (self.root / "p1" / "a.py").write_text(A_SOURCE, encoding="utf-8")
        self.index.scan_project(pid)
        self.index.index_code(pid)
        third = self._derive(pid)
        self.assertEqual(third["created_count"], 1)
        self.assertEqual(self._live_edges(pid), 1)
