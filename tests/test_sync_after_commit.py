"""``sync_after_commit``：一条命令完成"登记 + 刷新 + 派生"。

它替代的是维护任务里 4–10 步的手工记账（E1 实测），既可以由 Agent 一步调用，
也可以由 ``.githooks/post-commit`` 零步触发。这里固定三件事：

1. 一条命令同时完成登记与派生，事件类型 ``WorkspaceSynced``；
2. 重复调用幂等（第二次不再新增依赖边）；
3. 没有语义层的项目也能同步文件，不因"没有模块"失败。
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


class SyncAfterCommitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.project_root = self.root / "project"
        self.project_root.mkdir()
        (self.project_root / "a.py").write_text(A_SOURCE, encoding="utf-8")
        (self.project_root / "b.py").write_text(B_SOURCE, encoding="utf-8")
        self.db = IndexDatabase(self.root / "index.sqlite3")
        self.addCleanup(self.db.close)
        self.index = IndexService(self.db)
        self.kernel = WorkspaceKernel(self.db)
        self.project = self.index.register_project("p", self.project_root)
        self.pid = self.project.project_id
        self.index.scan_project(self.pid)
        self.index.index_code(self.pid)

    def _execute(self, operation: str, parameters: dict, project_id: str | None = None) -> dict:
        return self.kernel.execute({
            "actor": "alice",
            "operation": operation,
            "parameters": parameters,
            "reason": "test",
            "project_id": project_id or self.pid,
        })

    def _file_id(self, relative_path: str) -> str:
        return next(
            item.file_id for item in self.index.list_files(self.pid)
            if item.current_path == relative_path
        )

    def _build_modules(self) -> None:
        goal = self._execute("create_goal", {"title": "G", "description": "d"})
        self.assertTrue(goal["ok"], goal["error"])
        for path, name in (("a.py", "module_a"), ("b.py", "module_b")):
            module = self._execute(
                "create_module", {"name": name, "function": name, "goal_id": goal["target"]},
            )
            self.assertTrue(module["ok"], module["error"])
            implementation = self._execute(
                "create_implementation",
                {"reference_type": "file", "reference_id": self._file_id(path), "observed_meaning": path},
            )
            self.assertTrue(implementation["ok"], implementation["error"])
            bound = self._execute(
                "bind_implementation",
                {"module_id": module["target"], "implementation_id": implementation["target"]},
            )
            self.assertTrue(bound["ok"], bound["error"])

    def test_sync_records_refreshes_and_derives(self) -> None:
        self._build_modules()
        (self.project_root / "b.py").write_text(B_SOURCE + "\n# tweak\n", encoding="utf-8")

        result = self._execute("sync_after_commit", {"paths": ["b.py"]})
        self.assertTrue(result["ok"], result["error"])
        self.assertEqual(result["event"]["event_type"], "WorkspaceSynced")
        data = result["data"]
        self.assertEqual(data["paths"], ["b.py"])
        self.assertEqual(data["recorded"]["refresh"]["scanned_count"], 1)
        self.assertIn("code_index", data["recorded"])
        self.assertEqual(data["relations"]["created_count"], 1)
        self.assertEqual(data["relations"]["retired_count"], 0)

    def test_sync_is_idempotent(self) -> None:
        self._build_modules()
        self._execute("sync_after_commit", {"paths": ["a.py", "b.py"]})
        second = self._execute("sync_after_commit", {"paths": ["a.py", "b.py"]})
        self.assertTrue(second["ok"], second["error"])
        self.assertEqual(second["data"]["relations"]["created_count"], 0)
        self.assertEqual(second["data"]["relations"]["reused_count"], 1)

    def test_sync_works_without_modules(self) -> None:
        (self.project_root / "a.py").write_text(A_SOURCE + "# x\n", encoding="utf-8")
        result = self._execute("sync_after_commit", {"paths": ["a.py"]})
        self.assertTrue(result["ok"], result["error"])
        self.assertTrue(result["data"]["relations"].get("skipped"))


if __name__ == "__main__":
    unittest.main()
