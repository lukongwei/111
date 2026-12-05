"""复合命令测试：declare_module（模块 + 实现绑定 + 关系，一次原子提交）。"""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from CORE.index import IndexDatabase, IndexService
from CORE.kernel import WorkspaceKernel


class DeclareModuleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.project_root = self.root / "project"
        self.project_root.mkdir()
        (self.project_root / "scoring.py").write_bytes(
            '"""评分模块。"""\n\n\ndef score(value: int) -> int:\n    return value\n'.encode("utf-8")
        )
        (self.project_root / "reports.py").write_bytes(
            '"""报告模块。"""\n\n\ndef render() -> str:\n    return "report"\n'.encode("utf-8")
        )
        self.database = IndexDatabase(self.root / "index.sqlite3")
        self.kernel = WorkspaceKernel(self.database)
        index = IndexService(self.database)
        self.project = index.register_project("composite", self.project_root)
        index.scan_project(self.project.project_id)
        index.index_code(self.project.project_id)
        self.goal_id = self._command("create_goal", {
            "title": "让评分可解释",
            "description": "评分必须有可追溯的工程依据",
        })["target"]
        self.other_module_id = self._command("create_module", {
            "name": "报告模块",
            "function": "把结果渲染成报告",
            "goal_id": self.goal_id,
            "rationale": "需要输出",
            "trigger": "需要报告时",
            "gap": "没有报告",
            "response": "渲染报告",
        })["target"]

    def tearDown(self) -> None:
        self.database.close()
        self.temp.cleanup()

    # ------------------------------------------------------------------
    def _command(self, operation: str, parameters: dict) -> dict:
        result = self.kernel.execute({
            "actor": "ai",
            "operation": operation,
            "project_id": self.project.project_id,
            "parameters": parameters,
            "reason": "复合命令测试",
        })
        self.assertTrue(result["ok"], result.get("error"))
        return result

    def _object_count(self, object_type: str) -> int:
        return int(self.database.connection.execute(
            "SELECT COUNT(*) FROM semantic_project_objects WHERE project_id = ? AND object_type = ?",
            (self.project.project_id, object_type),
        ).fetchone()[0])

    def _relation_rows(self, relation_type: str) -> list:
        return self.database.connection.execute(
            "SELECT source_id, target_id FROM semantic_relations r WHERE relation_type = ? "
            "AND EXISTS (SELECT 1 FROM semantic_project_objects o WHERE o.project_id = ? "
            "AND o.object_type = 'module' AND o.object_id = r.source_id)",
            (relation_type, self.project.project_id),
        ).fetchall()

    def _relation_count(self, relation_type: str) -> int:
        return len(self._relation_rows(relation_type))

    def _command_count(self, operation: str) -> int:
        return int(self.database.connection.execute(
            "SELECT COUNT(*) FROM workspace_commands WHERE project_id = ? AND operation = ?",
            (self.project.project_id, operation),
        ).fetchone()[0])

    # ------------------------------------------------------------------
    def test_declare_module_creates_everything_in_one_command(self) -> None:
        before_modules = self._object_count("module")
        before_impls = self._object_count("implementation")
        result = self._command("declare_module", {
            "name": "评分模块",
            "function": "计算分数",
            "goal_id": self.goal_id,
            "rationale": "评分是核心",
            "trigger": "需要排序时",
            "gap": "分数不可解释",
            "response": "集中评分逻辑",
            "implementations": [
                {"reference_type": "file", "reference_id": "scoring.py"},
                {"reference_type": "file", "reference_id": "reports.py"},
            ],
            "relations": [
                {"source_type": "module", "source_id": "$module",
                 "relation_type": "depends_on", "target_type": "module",
                 "target_id": self.other_module_id,
                 "rationale": "评分结果要渲染成报告"},
            ],
        })
        payload = result["data"]
        self.assertEqual(result["operation"], "declare_module")
        self.assertEqual(self._command_count("declare_module"), 1)
        self.assertEqual(len(payload["implementations"]), 2)
        self.assertEqual(len(payload["relations"]), 1)

        event = result["event"]
        self.assertEqual(event["event_type"], "ModuleDeclared")
        event_payload = event["payload"]
        self.assertEqual(event_payload["module_id"], payload["module_id"])
        self.assertEqual(len(event_payload["implementations"]), 2)
        self.assertEqual(len(event_payload["relations"]), 1)
        # "$module" 必须被解析成真实 module_id
        self.assertEqual(event_payload["relations"][0]["source_id"], payload["module_id"])

        self.assertEqual(self._object_count("module"), before_modules + 1)
        self.assertEqual(self._object_count("implementation"), before_impls + 2)
        realized = self._relation_rows("realized_by")
        self.assertEqual(len(realized), 2)
        self.assertEqual(
            {row["target_id"] for row in realized},
            {item["implementation_id"] for item in payload["implementations"]},
        )
        depends = self._relation_rows("depends_on")
        self.assertEqual([row["target_id"] for row in depends], [self.other_module_id])

    def test_declare_module_without_optional_parts_still_works(self) -> None:
        result = self._command("declare_module", {
            "name": "最小模块",
            "function": "只声明自己",
            "goal_id": self.goal_id,
            "rationale": "最小用法",
            "trigger": "测试用",
            "gap": "无",
            "response": "无",
        })
        self.assertEqual(result["data"]["implementations"], [])
        self.assertEqual(result["data"]["relations"], [])
        self.assertEqual(result["event"]["event_type"], "ModuleDeclared")

    def test_declare_module_is_atomic_when_a_part_fails(self) -> None:
        before_modules = self._object_count("module")
        before_impls = self._object_count("implementation")
        result = self.kernel.execute({
            "actor": "ai",
            "operation": "declare_module",
            "project_id": self.project.project_id,
            "parameters": {
                "name": "会失败的模块",
                "function": "不该留下痕迹",
                "goal_id": self.goal_id,
                "rationale": "测试回滚",
                "trigger": "测试",
                "gap": "测试",
                "response": "测试",
                "implementations": [{"reference_type": "file", "reference_id": "scoring.py"}],
                "relations": [{"source_type": "nonsense", "source_id": "$module",
                               "relation_type": "x", "target_type": "module",
                               "target_id": self.other_module_id}],
            },
            "reason": "这条命令必须整体失败",
        })
        self.assertFalse(result["ok"])
        # 半成品不允许留下：模块与实现都必须回滚
        self.assertEqual(self._object_count("module"), before_modules)
        self.assertEqual(self._object_count("implementation"), before_impls)
        rejected = self.database.connection.execute(
            "SELECT status FROM workspace_commands WHERE project_id = ? AND operation = 'declare_module'",
            (self.project.project_id,),
        ).fetchall()
        self.assertTrue(all(row["status"] == "rejected" for row in rejected))

    def test_declare_module_reuses_relation_created_with_the_module(self) -> None:
        """create_module 会自带 module→goal 的 implements 关系。

        复合命令里再声明同一条关系时必须复用而不是整条命令失败，
        否则调用方无法放心地一次性提交完整语义。
        """

        result = self._command("declare_module", {
            "name": "重复声明关系的模块",
            "function": "验证复合命令的幂等性",
            "goal_id": self.goal_id,
            "rationale": "r", "trigger": "t", "gap": "g", "response": "s",
            "relations": [{
                "source_type": "module", "source_id": "$module",
                "relation_type": "implements", "target_type": "goal",
                "target_id": self.goal_id, "rationale": "与自动建立的关系相同",
            }],
        })
        module_id = result["data"]["module_id"]
        self.assertEqual(len(result["data"]["relations"]), 1)
        self.assertTrue(result["data"]["relations"][0]["reused"])
        count = self.database.connection.execute(
            "SELECT COUNT(*) FROM semantic_relations WHERE relation_type = 'implements' "
            "AND source_id = ?", (module_id,),
        ).fetchone()[0]
        self.assertEqual(count, 1)

    def test_declare_module_requires_module_fields(self) -> None:
        result = self.kernel.execute({
            "actor": "ai",
            "operation": "declare_module",
            "project_id": self.project.project_id,
            "parameters": {"name": "缺字段", "implementations": []},
            "reason": "缺少 function / goal_id 必须被拒绝",
        })
        self.assertFalse(result["ok"])
        self.assertIn("missing required parameter", result["error"])

    def test_declare_module_rejects_malformed_arrays(self) -> None:
        result = self.kernel.execute({
            "actor": "ai",
            "operation": "declare_module",
            "project_id": self.project.project_id,
            "parameters": {
                "name": "x", "function": "y", "goal_id": self.goal_id,
                "rationale": "r", "trigger": "t", "gap": "g", "response": "s",
                "implementations": "not-a-list",
            },
            "reason": "非法数组必须被拒绝",
        })
        self.assertFalse(result["ok"])
        self.assertIn("对象数组", result["error"])


if __name__ == "__main__":
    unittest.main()
