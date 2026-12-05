"""interest_tracker 真实项目端到端验收测试。

测试在临时 SQLite 上运行，不触碰 ``DASHBOARD/data/index.sqlite3``；复用
``scripts/bootstrap_interest_tracker.bootstrap``，确保引导脚本和验收使用同一套
注册、扫描、索引与语义播种逻辑。
"""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from CORE.index import IndexDatabase, IndexService
from CORE.semantic import SemanticService
from DASHBOARD.backend.console import ConsoleService
from scripts.bootstrap_interest_tracker import (
    ANNOTATION_MEANING,
    GOAL_TITLE,
    MODULE_NAME,
    PROBLEM_TITLE,
    SUPPORT_MODULE_NAME,
    TAGS,
    bootstrap,
)


SCORING = "src/interest_tracker/scoring.py"
SERVICE = "src/interest_tracker/service.py"
RECOMMENDER = "src/interest_tracker/recommender.py"
TEST_SCORING = "tests/test_scoring.py"

ACCEPTANCE_TASKS: dict[str, tuple[str, ...]] = {
    "兴趣评分在哪里实现？": (SCORING,),
    "谁调用兴趣评分？": (SCORING, SERVICE),
    "一篇文章从输入到最终推荐经历了什么？": (SCORING, SERVICE, RECOMMENDER),
    "如果修改兴趣评分公式，哪些文件最可能需要修改？": (
        SCORING, SERVICE, RECOMMENDER, TEST_SCORING,
    ),
    "兴趣评分的测试在哪里？": (TEST_SCORING,),
    "这个模块为什么存在？": (SCORING,),
    "这个 Goal 由哪些 Module 实现？": (SCORING,),
}


class InterestTrackerAcceptanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temp = tempfile.TemporaryDirectory()
        cls.database_path = Path(cls.temp.name) / "interest_tracker.sqlite3"
        cls.project_root = ROOT / "PROJECTS" / "interest_tracker"
        if not cls.project_root.is_dir():
            raise unittest.SkipTest(f"缺少真实示例项目: {cls.project_root}")
        cls.first = bootstrap(cls.database_path, cls.project_root)
        if cls.first["scan"]["status"] != "completed":
            raise AssertionError("interest_tracker 首次扫描未完成")
        if int(cls.first["counts"]["files"]) < 30:
            raise AssertionError("interest_tracker 文件数异常")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.temp.cleanup()

    # ------------------------------------------------------------------
    # 只读辅助
    # ------------------------------------------------------------------
    def _service(self) -> tuple[IndexDatabase, ConsoleService]:
        database = IndexDatabase(self.database_path)
        service = ConsoleService(
            IndexService(database), semantic=SemanticService(database),
        )
        return database, service

    def _object_by_title(self, database: IndexDatabase, object_type: str, column: str, value: str):
        table = {
            "problem": "semantic_problems",
            "goal": "semantic_goals",
            "module": "semantic_modules",
        }[object_type]
        return database.connection.execute(
            f"SELECT * FROM {table} WHERE {column} = ? ORDER BY 1 LIMIT 1", (value,)
        ).fetchone()

    @staticmethod
    def _paths(package: dict[str, object]) -> list[str]:
        return [str(item.get("path")) for item in package["items"]]

    # ------------------------------------------------------------------
    # 语义链
    # ------------------------------------------------------------------
    def test_required_semantic_chain_is_seeded_with_human_provenance(self) -> None:
        database, service = self._service()
        try:
            project_id = self.first["project_id"]
            problem = self._object_by_title(database, "problem", "title", PROBLEM_TITLE)
            self.assertIsNotNone(problem)
            self.assertEqual(problem["provenance"], "Human")

            goal = self._object_by_title(database, "goal", "title", GOAL_TITLE)
            self.assertIsNotNone(goal)

            module = self._object_by_title(database, "module", "name", MODULE_NAME)
            self.assertIsNotNone(module)
            self.assertEqual(module["primary_goal_id"], goal["goal_id"])

            support = self._object_by_title(database, "module", "name", SUPPORT_MODULE_NAME)
            self.assertIsNotNone(support)

            meaning = service.module_meaning(project_id, module["module_id"])
            self.assertEqual(meaning["primary_goal"]["goal_id"], goal["goal_id"])
            self.assertIn(
                SCORING,
                [item["resolved"]["path"] for item in meaning["implementations"]],
            )
            self.assertTrue(meaning["problem_chain"]["problems"][0]["problem_id"] == problem["problem_id"])

            tags = service.tags(project_id, "module", module["module_id"])["tags"]
            active_tags = {row["tag"]: row for row in tags if row["state"] == "active"}
            for tag in TAGS:
                self.assertIn(tag, active_tags)
                self.assertEqual(active_tags[tag]["provenance"], "Human")
                self.assertEqual(active_tags[tag]["actor"], "人工")

            annotations = service.annotations(project_id, "module", module["module_id"])["annotations"]
            annotation = next(item for item in annotations if item["meaning"] == ANNOTATION_MEANING)
            self.assertEqual(annotation["provenance"], "Human")
            self.assertEqual(annotation["actor"], "人工")

            implementations = database.connection.execute(
                "SELECT implementation_id, reference_type, reference_id, project_id, provenance "
                "FROM semantic_implementations WHERE project_id = ?",
                (project_id,),
            ).fetchall()
            scoring_file = database.connection.execute(
                "SELECT file_id FROM files WHERE project_id = ? AND current_path = ?",
                (project_id, SCORING),
            ).fetchone()
            scoring_impl = [
                row for row in implementations
                if row["reference_type"] == "file" and row["reference_id"] == scoring_file["file_id"]
            ]
            self.assertEqual(len(scoring_impl), 1)
            self.assertEqual(scoring_impl[0]["provenance"], "System")
        finally:
            database.close()

    def test_composite_queries_expose_module_goal_and_problem_chain(self) -> None:
        database, service = self._service()
        try:
            project_id = self.first["project_id"]
            module = self._object_by_title(database, "module", "name", MODULE_NAME)
            goal = self._object_by_title(database, "goal", "title", GOAL_TITLE)
            module_id = module["module_id"]

            meaning = service.module_meaning(project_id, module_id)
            self.assertEqual(meaning["module"]["name"], MODULE_NAME)
            self.assertIn("primary_goal", meaning)
            self.assertIn("problem_chain", meaning)
            self.assertTrue(meaning["tags"])
            self.assertTrue(meaning["annotations"])
            self.assertTrue(meaning["implementations"])

            goal_modules = service.goal_modules(project_id, goal["goal_id"])
            names = {item["name"] for item in goal_modules["modules"]}
            self.assertIn(MODULE_NAME, names)
            self.assertIn(SUPPORT_MODULE_NAME, names)
            implementation_paths = {
                item["resolved"]["path"] for item in goal_modules["implementations"]
            }
            self.assertTrue({SCORING, SERVICE, RECOMMENDER} <= implementation_paths)

            problem = self._object_by_title(database, "problem", "title", PROBLEM_TITLE)
            chain = service.problem_chain(project_id, problem["problem_id"])
            self.assertEqual(chain["problem"]["problem_id"], problem["problem_id"])
            self.assertIn(goal["goal_id"], {item["goal_id"] for item in chain["goals"]})
            self.assertIn(module_id, {item["module_id"] for item in chain["modules"]})
            self.assertIn(
                SCORING,
                {item["resolved"]["path"] for item in chain["implementations"]},
            )
        finally:
            database.close()

    # ------------------------------------------------------------------
    # ContextEngine 验收任务
    # ------------------------------------------------------------------
    def test_context_engine_semantic_expansion_for_acceptance_tasks(self) -> None:
        database, service = self._service()
        try:
            project_id = self.first["project_id"]
            for task, expected_paths in ACCEPTANCE_TASKS.items():
                with self.subTest(task=task):
                    package = service.assemble_context(project_id, task, 10)
                    self.assertEqual(package["project_id"], project_id)
                    self.assertEqual(package["task"], task)
                    self.assertTrue(package["items"], f"任务未返回任何上下文: {task}")
                    self.assertIsInstance(package["total_tokens"], int)
                    self.assertGreaterEqual(package["total_tokens"], 0)
                    for item in package["items"]:
                        self.assertIn("path", item)
                        self.assertIsInstance(item["score"], (int, float))
                        self.assertIsInstance(item["reason"], str)
                        self.assertTrue(item["reason"].strip())
                        self.assertIn("semantic", item)

                    available = set(self._paths(package))
                    missing = [path for path in expected_paths if path not in available]
                    self.assertFalse(missing, f"{task} 缺少预期路径: {missing}; 实际: {sorted(available)}")

                    if task == "这个模块为什么存在？":
                        self.assertTrue(
                            any(
                                (item.get("semantic") or {}).get("object_type") == "module"
                                for item in package["items"]
                            ),
                            "模块存在问题应携带 module 语义元数据",
                        )
                    if task == "谁调用兴趣评分？":
                        reasons = {item["path"]: item["reason"] for item in package["items"]}
                        self.assertIn(SERVICE, reasons)
        finally:
            database.close()

    # ------------------------------------------------------------------
    # 幂等与只读
    # ------------------------------------------------------------------
    def test_bootstrap_is_idempotent(self) -> None:
        with IndexDatabase(self.database_path) as database:
            before = {
                "files": database.connection.execute("SELECT COUNT(*) FROM files").fetchone()[0],
                "symbols": database.connection.execute("SELECT COUNT(*) FROM symbols").fetchone()[0],
                "relations": database.connection.execute("SELECT COUNT(*) FROM relations").fetchone()[0],
                "problems": database.connection.execute(
                    "SELECT COUNT(*) FROM semantic_problems").fetchone()[0],
                "goals": database.connection.execute(
                    "SELECT COUNT(*) FROM semantic_goals").fetchone()[0],
                "modules": database.connection.execute(
                    "SELECT COUNT(*) FROM semantic_modules").fetchone()[0],
                "implementations": database.connection.execute(
                    "SELECT COUNT(*) FROM semantic_implementations").fetchone()[0],
                "tags": database.connection.execute(
                    "SELECT COUNT(*) FROM semantic_tags").fetchone()[0],
                "annotations": database.connection.execute(
                    "SELECT COUNT(*) FROM semantic_annotations").fetchone()[0],
                "relations_semantic": database.connection.execute(
                    "SELECT COUNT(*) FROM semantic_relations").fetchone()[0],
            }

        second = bootstrap(self.database_path, self.project_root)

        with IndexDatabase(self.database_path) as database:
            after = {
                "files": database.connection.execute("SELECT COUNT(*) FROM files").fetchone()[0],
                "symbols": database.connection.execute("SELECT COUNT(*) FROM symbols").fetchone()[0],
                "relations": database.connection.execute("SELECT COUNT(*) FROM relations").fetchone()[0],
                "problems": database.connection.execute(
                    "SELECT COUNT(*) FROM semantic_problems").fetchone()[0],
                "goals": database.connection.execute(
                    "SELECT COUNT(*) FROM semantic_goals").fetchone()[0],
                "modules": database.connection.execute(
                    "SELECT COUNT(*) FROM semantic_modules").fetchone()[0],
                "implementations": database.connection.execute(
                    "SELECT COUNT(*) FROM semantic_implementations").fetchone()[0],
                "tags": database.connection.execute(
                    "SELECT COUNT(*) FROM semantic_tags").fetchone()[0],
                "annotations": database.connection.execute(
                    "SELECT COUNT(*) FROM semantic_annotations").fetchone()[0],
                "relations_semantic": database.connection.execute(
                    "SELECT COUNT(*) FROM semantic_relations").fetchone()[0],
            }

        self.assertEqual(before, after)
        self.assertEqual(second["semantic"]["created"]["problems"], 0)
        self.assertEqual(second["semantic"]["created"]["goals"], 0)
        self.assertEqual(second["semantic"]["created"]["modules"], 0)
        self.assertEqual(second["semantic"]["created"]["implementations"], 0)
        self.assertEqual(second["semantic"]["created"]["tags"], 0)
        self.assertEqual(second["semantic"]["created"]["annotations"], 0)

    def test_bootstrap_does_not_modify_project_files(self) -> None:
        import hashlib

        def snapshot() -> dict[str, str]:
            result: dict[str, str] = {}
            for path in sorted(self.project_root.rglob("*")):
                if path.is_file():
                    result[path.relative_to(self.project_root).as_posix()] = hashlib.sha256(
                        path.read_bytes()
                    ).hexdigest()
            return result

        before = snapshot()
        bootstrap(self.database_path, self.project_root)
        after = snapshot()
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
