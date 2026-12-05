"""Semantic Layer v0.1 and ContextEngine semantic expansion tests."""

from pathlib import Path
import json
import tempfile
import unittest

from CORE.context import ContextEngine
from CORE.gateway import ContextGateway
from CORE.index import IndexDatabase, IndexService
from CORE.protocol import ContextBudget
from CORE.semantic import SemanticService


APP_SOURCE = """def calculate_interest_score():
    return 42


class InterestScorer:
    def score(self):
        return calculate_interest_score()
"""

TEST_SOURCE = """from app import calculate_interest_score


def test_interest():
    return calculate_interest_score()
"""

CALLER_SOURCE = """from app import calculate_interest_score


def use_interest():
    return calculate_interest_score()
"""


class SemanticPlatformTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.project_root = self.root / "project"
        self.project_root.mkdir()
        (self.project_root / "app.py").write_text(APP_SOURCE, encoding="utf-8")
        (self.project_root / "test_app.py").write_text(TEST_SOURCE, encoding="utf-8")
        (self.project_root / "caller.py").write_text(CALLER_SOURCE, encoding="utf-8")
        self.db = IndexDatabase(self.root / "index.sqlite3")
        self.index = IndexService(self.db)
        self.project = self.index.register_project("semantic-project", self.project_root)
        self.index.scan_project(self.project.project_id)
        self.index.index_code(self.project.project_id)

        self.semantic = SemanticService(self.db)
        self.problem = self.semantic.create_problem(
            "Interest score problem", "Define an interest score", "formal", "constraints"
        )
        self.goal = self.semantic.create_goal(
            "Calculate user interest score", "Deterministic user interest score"
        )
        self.semantic.relate(
            "problem", self.problem.object_id, "derives", "goal", self.goal.object_id,
            "problem derives the engineering goal", "trigger", "gap", "response",
            provenance="AI", created_by="tester",
        )
        self.module = self.semantic.create_module(
            "Interest Scoring", "Compute user interest", self.goal.object_id,
            "module implements goal", "trigger", "gap", "response",
            provenance="AI", created_by="tester",
        )
        self.app_file_id = self._file_id("app.py")
        self.score_symbol_id = self._symbol_id("calculate_interest_score")
        self.impl_file = self.semantic.create_implementation(
            "file", self.app_file_id, "interest scoring file", self.project.project_id
        )
        self.impl_symbol = self.semantic.create_implementation(
            "symbol", self.score_symbol_id, "interest scoring function", self.project.project_id
        )
        for implementation in (self.impl_file, self.impl_symbol):
            self.semantic.relate(
                "module", self.module.object_id, "realized_by", "implementation", implementation.object_id,
                "implementation realizes module", "trigger", "gap", "response",
                provenance="AI", created_by="tester",
            )
        self.tag = self.semantic.add_tag(
            "module", self.module.object_id, "评分", "interest scoring", "AI", "tester"
        )
        self.annotation_id = self.semantic.annotate(
            "module", self.module.object_id, "Interest scoring module",
            engineering_problem="Interest is hard to locate",
            engineering_goal="Make interest scoring traceable",
            mathematical_problem="Maximize semantic traceability",
            trigger="question asks for implementation", gap="semantic gap",
            response="tag and annotate the module", provenance="AI", created_by="tester",
        )

    def tearDown(self) -> None:
        self.db.close()
        self.temp.cleanup()

    def _file_id(self, relative_path: str) -> str:
        return next(
            file.file_id for file in self.index.list_files(self.project.project_id)
            if file.current_path == relative_path
        )

    def _symbol_id(self, name: str) -> str:
        return next(
            symbol["symbol_id"] for symbol in self.index.list_symbols(self.project.project_id, name)
            if symbol["name"] == name
        )

    def _engine(self, max_read_operations: int = 8, max_request_count: int = 60) -> ContextEngine:
        gateway = ContextGateway(
            self.index,
            ContextBudget(
                max_read_operations=max_read_operations,
                max_single_file_tokens=4000,
                max_request_count=max_request_count,
            ),
        )
        return ContextEngine(gateway, semantic=self.semantic)

    # ------------------------------------------------------------------
    # Tags / annotations
    # ------------------------------------------------------------------

    def test_tags_create_update_and_history(self) -> None:
        tags = self.semantic.tags_for("module", self.module.object_id)
        self.assertEqual([item["tag"] for item in tags], ["评分"])
        self.assertEqual(tags[0]["provenance"], "AI")
        self.assertEqual(tags[0]["actor"], "tester")
        self.assertEqual(tags[0]["state"], "active")

        updated = self.semantic.update_tag(
            self.tag["tag_id"], tag="兴趣评分", rationale="refined interest wording",
            provenance="AI", actor="editor",
        )
        self.assertNotEqual(updated["tag_id"], self.tag["tag_id"])
        self.assertEqual(updated["tag"], "兴趣评分")
        self.assertEqual(updated["state"], "active")
        self.assertEqual(
            [item["tag"] for item in self.semantic.tags_for("module", self.module.object_id)],
            ["兴趣评分"],
        )
        self.assertEqual(
            [(item["tag"], item["state"]) for item in self.semantic.tags_for(
                "module", self.module.object_id, include_deprecated=True
            )],
            [("评分", "deprecated"), ("兴趣评分", "active")],
        )
        events = [entry["event_type"] for entry in self.semantic.history("module", self.module.object_id)]
        self.assertIn("tag:add", events)
        self.assertIn("tag:update", events)
        update_snapshot = json.loads(next(
            entry["snapshot"] for entry in self.semantic.history("module", self.module.object_id)
            if entry["event_type"] == "tag:update"
        ))
        self.assertEqual(update_snapshot["before"]["tag"], "评分")
        self.assertEqual(update_snapshot["after"]["tag"], "兴趣评分")

        with self.assertRaises(Exception):
            self.db.connection.execute("DELETE FROM semantic_tags")
        self.db.connection.rollback()

    def test_annotation_update_and_history(self) -> None:
        rows = self.semantic.annotations_for("module", self.module.object_id)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["actor"], "tester")
        self.assertFalse(rows[0]["review_required"])

        updated = self.semantic.update_annotation(
            self.annotation_id, {"meaning": "Updated module meaning"},
            provenance="AI", actor="editor", rationale="clarify meaning",
        )
        self.assertEqual(updated["meaning"], "Updated module meaning")
        self.assertEqual(updated["actor"], "tester")
        updated_again = self.semantic.update_annotation(
            self.annotation_id, trigger="t2", gap="g2", response="r2",
            provenance="AI", actor="editor", rationale="clarify reasons",
        )
        self.assertEqual(
            (updated_again["reason_trigger"], updated_again["reason_gap"], updated_again["reason_response"]),
            ("t2", "g2", "r2"),
        )
        events = [entry["event_type"] for entry in self.semantic.history("module", self.module.object_id)]
        self.assertEqual(events.count("annotation:update"), 2)
        snapshot = json.loads(next(
            entry["snapshot"] for entry in self.semantic.history("module", self.module.object_id)
            if entry["event_type"] == "annotation:update"
        ))
        self.assertIn("before", snapshot)
        self.assertIn("after", snapshot)

    def test_list_objects_and_drift_records(self) -> None:
        modules = self.semantic.list_objects("module")
        self.assertEqual(modules[0]["object_id"], self.module.object_id)
        self.assertEqual(modules[0]["object_type"], "module")
        self.assertTrue(self.semantic.list_objects("module", query="Interest"))
        implementations = self.semantic.list_objects("implementation")
        self.assertEqual({item["resolved"]["kind"] for item in implementations}, {"file", "symbol"})
        resolved = self.semantic.resolve_implementation(self.impl_symbol.object_id)
        self.assertEqual(resolved["resolved"]["kind"], "symbol")
        self.assertEqual(resolved["resolved"]["id"], self.score_symbol_id)

        self.assertEqual(self.semantic.drift_records(self.project.project_id), [])
        self.semantic.record_drift(self.impl_symbol.object_id, "declared", "observed", "evidence")
        records = self.semantic.drift_records(self.project.project_id)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["state"], "review_required")
        self.assertEqual(records[0]["project_id"], self.project.project_id)

    # ------------------------------------------------------------------
    # Composite queries
    # ------------------------------------------------------------------

    def test_module_meaning_and_goal_modules(self) -> None:
        meaning = self.semantic.get_module_meaning(self.module.object_id)
        self.assertEqual(meaning["module"]["object_id"], self.module.object_id)
        self.assertEqual(meaning["primary_goal"]["object_id"], self.goal.object_id)
        self.assertIn(self.goal.object_id, [item["object_id"] for item in meaning["goals"]])
        self.assertEqual(len(meaning["tags"]), 1)
        self.assertEqual(len(meaning["annotations"]), 1)
        self.assertEqual(len(meaning["implementations"]), 2)
        self.assertEqual(
            {item["resolved"]["kind"] for item in meaning["implementations"]}, {"file", "symbol"}
        )
        self.assertIn("problem_chain", meaning)
        self.assertIsInstance(meaning["review_required"], bool)
        self.assertTrue(meaning["relations"])

        goal_bundle = self.semantic.get_goal_modules(self.goal.object_id)
        self.assertEqual(goal_bundle["goal"]["object_id"], self.goal.object_id)
        self.assertEqual([item["object_id"] for item in goal_bundle["modules"]], [self.module.object_id])
        self.assertEqual(len(goal_bundle["implementations"]), 2)
        self.assertIn("tags", goal_bundle)
        self.assertIn("history", goal_bundle)

    def test_problem_chain_and_module_problem_chain(self) -> None:
        chain = self.semantic.get_problem_chain(self.problem.object_id)
        self.assertEqual(chain["problem"]["object_id"], self.problem.object_id)
        self.assertEqual([item["object_id"] for item in chain["goals"]], [self.goal.object_id])
        self.assertEqual([item["object_id"] for item in chain["modules"]], [self.module.object_id])
        self.assertEqual(len(chain["implementations"]), 2)

        reverse = self.semantic.get_module_problem_chain(self.module.object_id)
        self.assertEqual(reverse["module"]["object_id"], self.module.object_id)
        self.assertEqual(reverse["primary_goal"]["object_id"], self.goal.object_id)
        self.assertEqual([item["object_id"] for item in reverse["goals"]], [self.goal.object_id])
        self.assertEqual([item["object_id"] for item in reverse["problems"]], [self.problem.object_id])
        self.assertEqual(len(reverse["implementations"]), 2)

    # ------------------------------------------------------------------
    # Search and ContextEngine
    # ------------------------------------------------------------------

    def test_semantic_search_matches_chinese_tag(self) -> None:
        hits = self.semantic.search_semantics("兴趣评分在哪里实现？")
        self.assertTrue(hits)
        top = hits[0]
        self.assertEqual(top["object_type"], "module")
        self.assertEqual(top["object_id"], self.module.object_id)
        self.assertEqual(top["match_kind"], "tag")
        self.assertIn("评分", top["reason"])
        self.assertIn("评分", top["snippet"])
        for key in ("object_type", "object_id", "title", "score", "reason", "snippet"):
            self.assertIn(key, top)

        english_hits = self.semantic.search_semantics("interest score")
        self.assertTrue(any(hit["object_type"] == "goal" for hit in english_hits))
        self.assertEqual(len(self.semantic.search_semantics("兴趣评分", limit=1)), 1)

    def test_search_context_follows_module_to_implementation(self) -> None:
        candidates = self.semantic.search_context(self.project.project_id, "兴趣评分在哪里实现？")
        self.assertTrue(candidates)
        first = candidates[0]
        self.assertEqual(first["kind"], "file")
        self.assertEqual(first["id"], self.app_file_id)
        self.assertIn("标签", first["reason"])
        self.assertIn("评分", first["reason"])
        self.assertEqual(first["semantic"]["object_type"], "module")
        pairs = {(item["kind"], item["id"]) for item in candidates}
        self.assertIn(("symbol", self.score_symbol_id), pairs)
        for candidate in candidates:
            self.assertIn(candidate["kind"], {"file", "symbol"})
        with self.assertRaises(KeyError):
            self.semantic.search_context("P-999999", "评分")

    def test_context_engine_adds_semantic_metadata(self) -> None:
        package = self._engine().assemble(
            self.project.project_id, "兴趣评分在哪里实现？", agent="tester", max_items=4
        )
        self.assertTrue(package.items)
        self.assertLessEqual(len(package.items), 4)
        semantic_items = [item for item in package.items if item.semantic]
        self.assertTrue(semantic_items)
        for item in semantic_items:
            self.assertEqual(item.semantic["object_type"], "module")
            self.assertIn("评分", item.semantic["reason"])
        app_item = next(item for item in package.items if item.path == "app.py")
        self.assertEqual(app_item.semantic["object_id"], self.module.object_id)

    def test_context_engine_expands_calls_and_tests(self) -> None:
        calls_package = self._engine().assemble(
            self.project.project_id, "谁调用兴趣评分？", agent="tester", max_items=8
        )
        caller = next((item for item in calls_package.items if item.path == "caller.py"), None)
        self.assertIsNotNone(caller)
        self.assertIn("关联", caller.reason)

        tests_package = self._engine().assemble(
            self.project.project_id, "兴趣评分的测试在哪里？", agent="tester", max_items=8
        )
        test_item = next((item for item in tests_package.items if item.path == "test_app.py"), None)
        self.assertIsNotNone(test_item)
        self.assertIn("测试", test_item.reason)

    def test_context_engine_without_semantic_is_backward_compatible(self) -> None:
        gateway = ContextGateway(
            self.index,
            ContextBudget(max_read_operations=8, max_single_file_tokens=4000, max_request_count=30),
        )
        package = ContextEngine(gateway).assemble(
            self.project.project_id, "interest score", agent="tester", max_items=4
        )
        self.assertTrue(package.items)
        self.assertTrue(all(item.semantic is None for item in package.items))

    def test_ai_cannot_create_or_revise_problem(self) -> None:
        with self.assertRaises(PermissionError):
            self.semantic.create_problem("P", "definition", human="AI")
        with self.assertRaises(PermissionError):
            self.semantic.revise("problem", self.problem.object_id, {"definition": "new"}, "AI", "agent", "reason")


if __name__ == "__main__":
    unittest.main()
