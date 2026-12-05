"""语义层加固：重复模块、未绑定文件、所有权移交、调用边按导入绑定解析。

这四条都是"实测暴露出来的问题"对应的回归测试：

- 重复模块会让依赖边成对出现，并直接损害 impact 的召回；
- 未被任何模块绑定的文件会让 impact 从那里查不到下游，必须被提示；
- 维护者变更时逐个过户实测吃掉 5 步，需要一次性移交；
- 裸函数名匹配会连出跨模块假边，必须按导入绑定解析。
"""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from CORE.index import IndexDatabase, IndexService
from CORE.kernel import WorkspaceKernel


class SemanticsHardeningTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.project_root = self.root / "project"
        (self.project_root / "lib").mkdir(parents=True)
        (self.project_root / "lib" / "enums.py").write_bytes(
            'class Kind:\n    A = "a"\n'.encode("utf-8")
        )
        (self.project_root / "lib" / "rules.py").write_bytes(
            "from lib.enums import Kind\n\n\ndef check(value):\n    return value == Kind.A\n\n\n"
            "def build():\n    return Kind()\n".encode("utf-8")
        )
        (self.project_root / "lib" / "service.py").write_bytes(
            "from lib.rules import check\n\n\ndef run(value):\n    return check(value)\n".encode("utf-8")
        )
        (self.project_root / "lib" / "other.py").write_bytes(
            "def check(value):\n    return value\n\n\ndef use():\n    return check(1)\n".encode("utf-8")
        )
        self.database = IndexDatabase(self.root / "index.sqlite3")
        self.kernel = WorkspaceKernel(self.database)
        index = IndexService(self.database)
        self.project = index.register_project("hardening", self.project_root)
        index.scan_project(self.project.project_id)
        index.index_code(self.project.project_id)
        self.goal_id = self._run("create_goal", {
            "title": "让语义层可信", "description": "语义层必须与代码一致",
        })["target"]

    def tearDown(self) -> None:
        self.database.close()
        self.temp.cleanup()

    # ------------------------------------------------------------------
    def _run(self, operation: str, parameters: dict, actor: str = "ai") -> dict:
        result = self.kernel.execute({
            "actor": actor, "operation": operation, "project_id": self.project.project_id,
            "parameters": parameters, "reason": "语义层加固测试",
        })
        self.assertTrue(result["ok"], result.get("error"))
        return result

    def _declare(self, name: str, path: str, **extra) -> dict:
        parameters = {
            "name": name, "function": f"{name} 的职责", "goal_id": self.goal_id,
            "rationale": "r", "trigger": "t", "gap": "g", "response": "s",
            "implementations": [{"reference_type": "file", "reference_id": path}],
        }
        parameters.update(extra)
        return self._run("declare_module", parameters)["data"]

    def _module_count(self) -> int:
        return int(self.database.connection.execute(
            "SELECT COUNT(*) FROM semantic_project_objects WHERE project_id = ? "
            "AND object_type = 'module'", (self.project.project_id,),
        ).fetchone()[0])

    # ------------------------------------------------------------------
    # ① 重复模块
    # ------------------------------------------------------------------
    def test_same_name_module_is_reused_not_duplicated(self) -> None:
        first = self._declare("lib.rules", "lib/rules.py")
        self.assertFalse(first["reused"])
        second = self._declare("lib.rules", "lib/rules.py")
        self.assertTrue(second["reused"])
        self.assertEqual(first["module_id"], second["module_id"])
        self.assertEqual(self._module_count(), 1)

    def test_allow_duplicate_still_possible_when_explicit(self) -> None:
        first = self._declare("lib.rules", "lib/rules.py")
        second = self._declare("lib.rules", "lib/rules.py", allow_duplicate=True)
        self.assertNotEqual(first["module_id"], second["module_id"])
        self.assertEqual(self._module_count(), 2)

    def test_declare_modules_reuses_within_one_batch(self) -> None:
        result = self._run("declare_modules", {
            "goal_id": self.goal_id,
            "modules": [
                {"name": "lib.enums", "function": "定义取值",
                 "rationale": "r", "trigger": "t", "gap": "g", "response": "s",
                 "implementations": [{"reference_type": "file", "reference_id": "lib/enums.py"}]},
                {"name": "lib.enums", "function": "定义取值",
                 "rationale": "r", "trigger": "t", "gap": "g", "response": "s"},
            ],
        })
        modules = result["data"]["modules"]
        self.assertEqual(modules[0]["module_id"], modules[1]["module_id"])
        self.assertEqual(self._module_count(), 1)

    # ------------------------------------------------------------------
    # ② 未绑定文件提示
    # ------------------------------------------------------------------
    def test_record_file_changes_reports_files_without_module(self) -> None:
        self._declare("lib.enums", "lib/enums.py")
        payload = self._run("record_file_changes", {
            "paths": ["lib/enums.py", "lib/rules.py"],
        })["data"]
        self.assertEqual(payload["unbound_files"], ["lib/rules.py"])

        self._declare("lib.rules", "lib/rules.py")
        payload = self._run("record_file_changes", {"paths": ["lib/rules.py"]})["data"]
        self.assertEqual(payload["unbound_files"], [])

    # ------------------------------------------------------------------
    # ③ 所有权一次性移交
    # ------------------------------------------------------------------
    def test_transfer_project_ownership_unblocks_another_actor(self) -> None:
        data = self._declare("lib.rules", "lib/rules.py", actor_hint=None) if False else None
        module = self._declare("lib.rules", "lib/rules.py")
        blocked = self.kernel.execute({
            "actor": "bob", "operation": "update_module",
            "project_id": self.project.project_id,
            "parameters": {"module_id": module["module_id"], "function": "别人改的职责"},
            "reason": "非 owner 改模块必须被拒",
        })
        self.assertFalse(blocked["ok"])

        moved = self._run("transfer_project_ownership", {"owner": "bob"}, actor="alice")["data"]
        self.assertGreaterEqual(moved["transferred_count"], 1)
        self.assertEqual(moved["owner"], "bob")

        allowed = self.kernel.execute({
            "actor": "bob", "operation": "update_module",
            "project_id": self.project.project_id,
            "parameters": {"module_id": module["module_id"], "function": "bob 改的职责"},
            "reason": "移交之后应该可以改",
        })
        self.assertTrue(allowed["ok"], allowed.get("error"))

    def test_transfer_project_ownership_is_idempotent(self) -> None:
        self._declare("lib.rules", "lib/rules.py")
        first = self._run("transfer_project_ownership", {"owner": "bob"}, actor="alice")["data"]
        second = self._run("transfer_project_ownership", {"owner": "bob"}, actor="alice")["data"]
        self.assertGreaterEqual(first["transferred_count"], 1)
        self.assertEqual(second["transferred_count"], 0)
        self.assertGreaterEqual(second["already_owned_count"], 1)

    # ------------------------------------------------------------------
    # ④ 调用边按导入绑定解析
    # ------------------------------------------------------------------
    def test_call_edges_follow_import_bindings(self) -> None:
        rows = self.database.connection.execute(
            "SELECT s.name AS source_name, f.current_path AS source_path, "
            "       t.name AS target_name, tf.current_path AS target_path "
            "FROM relations r "
            "JOIN symbols s ON s.symbol_id = r.source_id "
            "JOIN files f ON f.file_id = s.file_id "
            "JOIN symbols t ON t.symbol_id = r.target_id "
            "JOIN files tf ON tf.file_id = t.file_id "
            "WHERE r.project_id = ? AND r.relation_type = 'calls'",
            (self.project.project_id,),
        ).fetchall()
        edges = {
            (str(row["source_path"]), str(row["target_path"]), str(row["target_name"]))
            for row in rows
        }
        # service.run 调用了从 lib.rules 导入的 check → 必须连到 rules.check
        self.assertIn(("lib/service.py", "lib/rules.py", "check"), edges)
        # other.py 里自己定义了 check 并调用 → 只该连自己，不该连到 rules.check
        self.assertNotIn(("lib/other.py", "lib/rules.py", "check"), edges)
        self.assertIn(("lib/other.py", "lib/other.py", "check"), edges)
        # rules.build 调用了从 lib.enums 导入的 Kind（构造调用） → 连到 enums.Kind
        self.assertIn(("lib/rules.py", "lib/enums.py", "Kind"), edges)
        # 已知限制：`Kind.A` 这类**属性/常量访问不是调用**，不产生 calls 边。
        # 要覆盖"谁读了这个常量"需要单独的 references 关系，目前没有。


if __name__ == "__main__":
    unittest.main()
