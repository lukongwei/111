"""批量语义命令：declare_modules（一次提交多个模块）与 derive_module_relations（派生依赖）。

设计意图：Agent 只该写"只有它才知道"的语义（名称、职责、目标、理由、实现绑定）；
模块之间的依赖方向是代码事实，由 Workspace 从导入图确定性派生，
否则每次维护都要手写十几条关系——而每一条关系都是一次调用、一次重发历史。
"""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from CORE.index import IndexDatabase, IndexService
from CORE.kernel import WorkspaceKernel
from CORE.semantic.service import SemanticService


class CompositeSemanticCommandTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.project_root = self.root / "project"
        (self.project_root / "lib").mkdir(parents=True)
        # 真实导入链：使用方 → 规则 → 枚举
        (self.project_root / "lib" / "enums.py").write_bytes(
            'class Kind:\n    A = "a"\n'.encode("utf-8")
        )
        (self.project_root / "lib" / "rules.py").write_bytes(
            "from lib.enums import Kind\n\n\ndef check(value):\n    return value == Kind.A\n".encode("utf-8")
        )
        (self.project_root / "lib" / "service.py").write_bytes(
            "from lib.rules import check\n\n\ndef run(value):\n    return check(value)\n".encode("utf-8")
        )
        # 两个不同文件里同名函数：裸名匹配会连出假边
        (self.project_root / "lib" / "unrelated.py").write_bytes(
            "def check(value):\n    return value\n\n\ndef helper():\n    return check(1)\n".encode("utf-8")
        )
        self.database = IndexDatabase(self.root / "index.sqlite3")
        self.kernel = WorkspaceKernel(self.database)
        index = IndexService(self.database)
        self.index = index
        self.project = index.register_project("composite-semantic", self.project_root)
        index.scan_project(self.project.project_id)
        index.index_code(self.project.project_id)
        self.goal_id = self._run("create_goal", {
            "title": "让库可维护", "description": "模块语义要能被长期维护",
        })["target"]

    def tearDown(self) -> None:
        self.database.close()
        self.temp.cleanup()

    def _run(self, operation: str, parameters: dict) -> dict:
        result = self.kernel.execute({
            "actor": "ai", "operation": operation, "project_id": self.project.project_id,
            "parameters": parameters, "reason": "测试批量语义命令",
        })
        self.assertTrue(result["ok"], result.get("error"))
        return result

    def _depends_on(self) -> set[tuple[str, str]]:
        rows = self.database.connection.execute(
            "SELECT source_id, target_id FROM semantic_relations "
            "WHERE relation_type = 'depends_on' AND state = 'active'"
        ).fetchall()
        return {(str(row[0]), str(row[1])) for row in rows}

    def test_declare_modules_creates_many_modules_in_one_command(self) -> None:
        result = self._run("declare_modules", {
            "goal_id": self.goal_id,
            "modules": [
                {"name": "lib.enums", "function": "定义取值",
                 "rationale": "r", "trigger": "t", "gap": "g", "response": "s",
                 "implementations": [{"reference_type": "file", "reference_id": "lib/enums.py"}]},
                {"name": "lib.rules", "function": "判定规则",
                 "rationale": "r", "trigger": "t", "gap": "g", "response": "s",
                 "implementations": [{"reference_type": "file", "reference_id": "lib/rules.py"}]},
                {"name": "lib.service", "function": "对外用例",
                 "rationale": "r", "trigger": "t", "gap": "g", "response": "s",
                 "implementations": [{"reference_type": "file", "reference_id": "lib/service.py"}]},
            ],
        })
        payload = result["data"]
        self.assertEqual(payload["count"], 3)
        self.assertEqual(len({item["module_id"] for item in payload["modules"]}), 3)
        self.assertEqual(result["event"]["event_type"], "ModulesDeclared")
        # 一次命令 = 一条 workspace_command
        count = self.database.connection.execute(
            "SELECT COUNT(*) FROM workspace_commands WHERE operation = 'declare_modules'"
        ).fetchone()[0]
        self.assertEqual(count, 1)

    def test_declare_modules_requires_non_empty_array(self) -> None:
        result = self.kernel.execute({
            "actor": "ai", "operation": "declare_modules",
            "project_id": self.project.project_id,
            "parameters": {"modules": []}, "reason": "空数组必须被拒绝",
        })
        self.assertFalse(result["ok"])
        self.assertIn("modules", result["error"])

    def test_derive_module_relations_follows_the_import_graph(self) -> None:
        self._run("declare_modules", {
            "goal_id": self.goal_id,
            "modules": [
                {"name": name, "function": f"{name} 的职责",
                 "rationale": "r", "trigger": "t", "gap": "g", "response": "s",
                 "implementations": [{"reference_type": "file", "reference_id": path}]}
                for name, path in (
                    ("lib.enums", "lib/enums.py"), ("lib.rules", "lib/rules.py"),
                    ("lib.service", "lib/service.py"), ("lib.unrelated", "lib/unrelated.py"),
                )
            ],
        })
        before = self._depends_on()
        self.assertEqual(before, set())

        result = self._run("derive_module_relations", {})
        payload = result["data"]
        self.assertEqual(result["event"]["event_type"], "ModuleRelationsDerived")
        self.assertGreaterEqual(payload["created_count"], 2)

        modules = {
            str(row["module_id"]): str(row["name"]) for row in self.database.connection.execute(
                "SELECT m.module_id, m.name FROM semantic_modules m "
                "JOIN semantic_project_objects o ON o.object_id = m.module_id "
                "WHERE o.project_id = ?", (self.project.project_id,),
            )
        }
        edges = {(modules[source], modules[target]) for source, target in self._depends_on()}
        self.assertIn(("lib.rules", "lib.enums"), edges)
        self.assertIn(("lib.service", "lib.rules"), edges)
        # 同名函数在不同文件里：unrelated 没有导入别人，不应凭空连边
        self.assertNotIn(("lib.unrelated", "lib.rules"), edges)
        self.assertNotIn(("lib.unrelated", "lib.enums"), edges)

    def test_derive_module_relations_is_idempotent(self) -> None:
        self._run("declare_modules", {
            "goal_id": self.goal_id,
            "modules": [
                {"name": "lib.enums", "function": "定义取值",
                 "rationale": "r", "trigger": "t", "gap": "g", "response": "s",
                 "implementations": [{"reference_type": "file", "reference_id": "lib/enums.py"}]},
                {"name": "lib.rules", "function": "判定规则",
                 "rationale": "r", "trigger": "t", "gap": "g", "response": "s",
                 "implementations": [{"reference_type": "file", "reference_id": "lib/rules.py"}]},
            ],
        })
        first = self._run("derive_module_relations", {})["data"]
        second = self._run("derive_module_relations", {})["data"]
        self.assertGreaterEqual(first["created_count"], 1)
        self.assertEqual(second["created_count"], 0)
        self.assertEqual(second["reused_count"], first["derived_total"])
        self.assertEqual(len(self._depends_on()), first["derived_total"])

    def test_derive_module_relations_retires_stale_derived_edges(self) -> None:
        """代码里的导入没了，派生出来的依赖边必须退休，而不是永远留着。"""

        specs = [
            {"name": name, "function": f"{name} 的职责",
             "rationale": "r", "trigger": "t", "gap": "g", "response": "s",
             "implementations": [{"reference_type": "file", "reference_id": path}]}
            for name, path in (("lib.enums", "lib/enums.py"), ("lib.rules", "lib/rules.py"),
                               ("lib.service", "lib/service.py"))
        ]
        self._run("declare_modules", {"goal_id": self.goal_id, "modules": specs})
        first = self._run("derive_module_relations", {})["data"]
        modules = {
            str(row["module_id"]): str(row["name"]) for row in self.database.connection.execute(
                "SELECT m.module_id, m.name FROM semantic_modules m "
                "JOIN semantic_project_objects o ON o.object_id = m.module_id "
                "WHERE o.project_id = ?", (self.project.project_id,),
            )
        }
        live = {
            (modules[source], modules[target]) for source, target in self._live_depends_on()
        }
        self.assertIn(("lib.service", "lib.rules"), live)
        self.assertGreaterEqual(first["created_count"], 2)

        # 手工写一条依赖边（provenance 是 AI）——它绝不该被自动退休
        manual = self._run("create_relation", {
            "source_type": "module",
            "source_id": next(k for k, v in modules.items() if v == "lib.service"),
            "relation_type": "depends_on", "target_type": "module",
            "target_id": next(k for k, v in modules.items() if v == "lib.enums"),
            "rationale": "人工判断的依赖", "trigger": "t", "gap": "g", "response": "s",
        })
        self.assertEqual(manual["data"]["provenance"], "AI")

        # 把 service.py 对 rules 的导入删掉，重建索引
        (self.project_root / "lib" / "service.py").write_bytes(
            "def run(value):\n    return value\n".encode("utf-8")
        )
        self.index.refresh_paths(self.project.project_id, ["lib/service.py"])
        self.index.index_code_paths(self.project.project_id, ["lib/service.py"])

        second = self._run("derive_module_relations", {})["data"]
        self.assertGreaterEqual(second["retired_count"], 1)
        retired_names = {(item["source_name"], item["target_name"]) for item in second["retired"]}
        self.assertIn(("lib.service", "lib.rules"), retired_names)

        live_after = {
            (modules[source], modules[target]) for source, target in self._live_depends_on()
        }
        self.assertNotIn(("lib.service", "lib.rules"), live_after)
        # 人工写的边必须还在
        self.assertIn(("lib.service", "lib.enums"), live_after)
        # 历史必须完整保留：退休是"追加替代记录"，不是删除
        superseded = self.database.connection.execute(
            "SELECT COUNT(*) FROM semantic_relations WHERE supersedes_relation_id IS NOT NULL "
            "AND state = 'deprecated'"
        ).fetchone()[0]
        self.assertGreaterEqual(superseded, 1)

    def _live_depends_on(self) -> set[tuple[str, str]]:
        rows = self.database.connection.execute(
            "SELECT relation_id, source_id, target_id FROM semantic_relations "
            "WHERE relation_type = 'depends_on' AND "
            + SemanticService.live_relation_condition("semantic_relations")
        ).fetchall()
        return {(str(row["source_id"]), str(row["target_id"])) for row in rows}

    def test_derive_module_relations_needs_modules(self) -> None:
        result = self.kernel.execute({
            "actor": "ai", "operation": "derive_module_relations",
            "project_id": self.project.project_id,
            "parameters": {}, "reason": "没有模块时必须明确报错",
        })
        self.assertFalse(result["ok"])
        self.assertIn("模块", result["error"])

    def test_derived_relations_are_marked_as_system_provenance(self) -> None:
        self._run("declare_modules", {
            "goal_id": self.goal_id,
            "modules": [
                {"name": "lib.enums", "function": "定义取值",
                 "rationale": "r", "trigger": "t", "gap": "g", "response": "s",
                 "implementations": [{"reference_type": "file", "reference_id": "lib/enums.py"}]},
                {"name": "lib.rules", "function": "判定规则",
                 "rationale": "r", "trigger": "t", "gap": "g", "response": "s",
                 "implementations": [{"reference_type": "file", "reference_id": "lib/rules.py"}]},
            ],
        })
        self._run("derive_module_relations", {})
        rows = self.database.connection.execute(
            "SELECT provenance, created_by FROM semantic_relations WHERE relation_type = 'depends_on'"
        ).fetchall()
        self.assertTrue(rows)
        for row in rows:
            self.assertEqual(row["provenance"], "System")
            self.assertEqual(row["created_by"], "system:relation-indexer")


if __name__ == "__main__":
    unittest.main()
