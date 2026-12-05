"""White-box hardening tests for recent workflow, drift, policy and UML paths."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from CORE.agent_bridge import AgentBridgeService
from CORE.common.logging import configure_logging, log_event, read_recent_events, reset_logging
from CORE.context import ContextEngine
from CORE.gateway import ContextGateway
from CORE.index import IndexDatabase, IndexService
from CORE.kernel import WorkspaceKernel
from CORE.kernel.module_workflow import ModuleWorkflowService
from CORE.kernel.project_uml import ProjectUmlService
from CORE.semantic import SemanticService


class WhiteBoxHardeningTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.project_root = self.root / "project"
        self.project_root.mkdir()
        (self.project_root / "a.py").write_text("def run():\n    return 1\n", encoding="utf-8")
        (self.project_root / "b.py").write_text(
            "from a import run\n\ndef helper():\n    return run()\n", encoding="utf-8"
        )
        self.db = IndexDatabase(self.root / "index.sqlite3")
        self.index = IndexService(self.db)
        self.project = self.index.register_project("whitebox", self.project_root)
        self.index.scan_project(self.project.project_id)
        self.index.index_code(self.project.project_id)
        self.semantic = SemanticService(self.db)
        self.files = {item.current_path: item for item in self.index.list_files(self.project.project_id)}

    def tearDown(self) -> None:
        self.db.close()
        self.temp.cleanup()

    def _semantic_module(self):
        goal = self.semantic.create_goal(
            "Goal", "meaning", provenance="AI", created_by="tester",
            project_id=self.project.project_id,
        )
        module = self.semantic.create_module(
            "Module", "original meaning", goal.object_id,
            "rationale", "trigger", "gap", "response",
            provenance="AI", created_by="tester", project_id=self.project.project_id,
        )
        implementation = self.semantic.create_implementation(
            "file", self.files["a.py"].file_id, "implementation",
            project_id=self.project.project_id, created_by="tester",
        )
        self.semantic.relate(
            "module", module.object_id, "realized_by", "implementation",
            implementation.object_id, "bind", "trigger", "gap", "response",
            provenance="AI", created_by="tester",
        )
        return goal, module, implementation

    def _workflow(self) -> ModuleWorkflowService:
        gateway = ContextGateway(self.index)
        return ModuleWorkflowService(
            self.db, index=self.index, semantic=self.semantic,
            gateway=gateway, context=ContextEngine(gateway, semantic=self.semantic),
        )

    def test_all_skipped_materialization_creates_no_new_goal(self) -> None:
        _, module, _ = self._semantic_module()
        before_goals = self.db.connection.execute(
            "SELECT COUNT(*) FROM semantic_goals"
        ).fetchone()[0]
        result = WorkspaceKernel(self.db).materialize_module_proposals(
            self.project.project_id,
            actor="AutoArchitect",
            reason="all proposals overlap existing module",
            path_prefixes=["a.py", "b.py"],
            max_files_per_module=4,
        )
        after_goals = self.db.connection.execute(
            "SELECT COUNT(*) FROM semantic_goals"
        ).fetchone()[0]
        self.assertEqual(result["declared_count"], 0)
        self.assertIsNone(result["created_goal"])
        self.assertIsNone(result["goal_id"])
        self.assertEqual(before_goals, after_goals)

    def test_unrecorded_file_deletion_is_detected_as_drift(self) -> None:
        _, module, _ = self._semantic_module()
        workflow = self._workflow()
        task = workflow.start_task(
            self.project.project_id, module.object_id, "tester", "delete a.py"
        )
        (self.project_root / "a.py").unlink()
        checkpoint = workflow.complete_task(task["task_id"], "tester", "deleted file")
        self.assertTrue(checkpoint["code_changed"])
        self.assertTrue(checkpoint["drift_detected"])
        self.assertIn("a.py", [item["path"] for item in checkpoint["changed_files"]])

    def test_semantic_revision_prevents_drift_for_intentional_change(self) -> None:
        _, module, _ = self._semantic_module()
        workflow = self._workflow()
        task = workflow.start_task(
            self.project.project_id, module.object_id, "tester", "change behavior intentionally"
        )
        (self.project_root / "a.py").write_text("def run():\n    return 2\n", encoding="utf-8")
        self.semantic.revise(
            "module", module.object_id, {"function": "intentional new meaning"},
            provenance="AI", actor="tester", rationale="intent changed",
        )
        checkpoint = workflow.complete_task(task["task_id"], "tester", "intent updated")
        self.assertTrue(checkpoint["code_changed"])
        self.assertTrue(checkpoint["semantic_changed"])
        self.assertFalse(checkpoint["drift_detected"])
        self.assertEqual(checkpoint["status"], "accepted")

    def test_rejected_checkpoint_marks_task_rejected(self) -> None:
        _, module, _ = self._semantic_module()
        workflow = self._workflow()
        task = workflow.start_task(self.project.project_id, module.object_id, "tester", "task")
        (self.project_root / "a.py").write_text("def run():\n    return 3\n", encoding="utf-8")
        checkpoint = workflow.complete_task(task["task_id"], "tester", "drift")
        workflow.decide_checkpoint(checkpoint["checkpoint_id"], "reviewer", "rejected", "wrong intent")
        status = self.db.connection.execute(
            "SELECT status FROM module_tasks WHERE task_id = ?", (task["task_id"],)
        ).fetchone()[0]
        self.assertEqual(status, "rejected")

    def test_policy_denial_is_audited(self) -> None:
        bridge = AgentBridgeService(self.db)
        session = bridge.start_session("policy", self.project.project_id, "workspace_only")
        with self.assertRaises(PermissionError):
            bridge.tool(session["session_id"], "read_file", {"path": "a.py"})
        row = self.db.connection.execute(
            "SELECT status, error FROM agent_behavior_log WHERE session_id = ? ORDER BY rowid DESC LIMIT 1",
            (session["session_id"],),
        ).fetchone()
        self.assertEqual(row["status"], "error")
        self.assertIn("workspace_only", row["error"])

    def test_empty_explicit_context_has_no_items(self) -> None:
        gateway = ContextGateway(self.index)
        engine = ContextEngine(gateway, semantic=self.semantic)
        package = engine.assemble_for_files(
            self.project.project_id, [], "empty seed", max_items=4
        )
        self.assertEqual(package.items, [])
        self.assertEqual(package.total_tokens, 0)

    def test_uml_falls_back_to_planner_when_semantic_modules_absent(self) -> None:
        result = ProjectUmlService(self.db, index=self.index, semantic=self.semantic).build(
            self.project.project_id, max_nodes=8
        )
        by_id = {item["id"]: item for item in result["diagrams"]}
        self.assertTrue(by_id["modules"]["nodes"])
        self.assertTrue(by_id["files"]["nodes"])
        self.assertTrue(any(node["paths"] for node in by_id["files"]["nodes"]))

    def test_rotated_log_read_returns_newest_events_first(self) -> None:
        reset_logging()
        logs_dir = self.root / "LOGS"
        try:
            configure_logging(logs_dir, force=True)
            log_event("rotate", "oldest")
            reset_logging()
            current = logs_dir / "runtime" / "application.jsonl"
            rotated = current.with_name(current.name + ".1")
            current.rename(rotated)
            configure_logging(logs_dir, force=True)
            log_event("rotate", "newest")
            events = read_recent_events(logs_dir, limit=5, component="rotate")
        finally:
            reset_logging()
        self.assertEqual([item["event"] for item in events[:2]], ["newest", "oldest"])


if __name__ == "__main__":
    unittest.main()
