"""Closed-loop module task and policy enforcement tests."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from CORE.context import ContextEngine
from CORE.experiments import AgentToolbox, Debugger, ToolboxConfig
from CORE.experiments.tools import WORKSPACE_TOOLS
from CORE.gateway import ContextGateway
from CORE.index import IndexDatabase, IndexService
from CORE.kernel import WorkspaceKernel
from CORE.kernel.module_workflow import ModuleWorkflowService
from CORE.semantic import SemanticService


class ModuleWorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.project_root = self.root / "project"
        self.project_root.mkdir()
        (self.project_root / "a.py").write_text(
            "def run():\n    return 1\n", encoding="utf-8"
        )
        (self.project_root / "b.py").write_text(
            "from a import run\n\ndef helper():\n    return run()\n", encoding="utf-8"
        )
        self.db = IndexDatabase(self.root / "index.sqlite3")
        self.index = IndexService(self.db)
        self.project = self.index.register_project("workflow", self.project_root)
        self.index.scan_project(self.project.project_id)
        self.index.index_code(self.project.project_id)
        self.semantic = SemanticService(self.db)
        self.goal = self.semantic.create_goal(
            "Goal", "Module goal", provenance="AI", created_by="tester",
            project_id=self.project.project_id,
        )
        self.module = self.semantic.create_module(
            "Workflow Module", "Keep run behavior correct", self.goal.object_id,
            "module rationale", "task", "gap", "response",
            provenance="AI", created_by="tester", project_id=self.project.project_id,
        )
        files = {item.current_path: item for item in self.index.list_files(self.project.project_id)}
        self.a_file = files["a.py"]
        self.implementation = self.semantic.create_implementation(
            "file", self.a_file.file_id, "A implementation",
            project_id=self.project.project_id, created_by="tester",
        )
        self.semantic.relate(
            "module", self.module.object_id, "realized_by", "implementation",
            self.implementation.object_id, "bind", "task", "gap", "response",
            provenance="AI", created_by="tester",
        )
        gateway = ContextGateway(self.index)
        self.workflow = ModuleWorkflowService(
            self.db, index=self.index, semantic=self.semantic,
            gateway=gateway, context=ContextEngine(gateway, semantic=self.semantic),
        )

    def tearDown(self) -> None:
        self.db.close()
        self.temp.cleanup()

    def test_module_context_is_seeded_by_explicit_module_files(self) -> None:
        task = self.workflow.start_task(
            self.project.project_id,
            self.module.object_id,
            "tester",
            "完全无关的任务文本",
            max_items=4,
        )
        item_paths = {item.get("path") for item in task["context"]["items"]}
        self.assertIn("a.py", item_paths)
        self.assertEqual(task["status"], "open")
        self.assertTrue(task["semantic_hash_before"])
        self.assertTrue(task["baseline"])

    def test_complete_task_detects_drift_and_creates_review_checkpoint(self) -> None:
        task = self.workflow.start_task(
            self.project.project_id,
            self.module.object_id,
            "tester",
            "change run behavior",
        )
        before_hash = task["baseline"][0]["hash"]
        (self.project_root / "a.py").write_text(
            "def run():\n    return 2\n", encoding="utf-8"
        )
        recorded = WorkspaceKernel(self.db).execute({
            "actor": "tester",
            "actor_kind": "AI",
            "operation": "record_file_change",
            "project_id": self.project.project_id,
            "reason": "agent changed file",
            "parameters": {"path": "a.py"},
        })
        self.assertTrue(recorded["ok"], recorded)
        evidence = self.workflow.record_evidence(
            task["task_id"], "file_changed", file_path="a.py",
            before_hash=before_hash, after_hash="changed",
            test_result="passed", payload={"source": "test-agent"},
        )
        self.assertEqual(evidence["evidence_type"], "file_changed")

        checkpoint = self.workflow.complete_task(
            task["task_id"], "tester", "agent evidence captured"
        )
        self.assertTrue(checkpoint["drift_detected"])
        self.assertEqual(checkpoint["status"], "review_required")
        self.assertEqual(checkpoint["changed_files"][0]["path"], "a.py")
        drift_count = self.db.connection.execute(
            "SELECT COUNT(*) FROM semantic_drift WHERE state = 'review_required'"
        ).fetchone()[0]
        self.assertGreaterEqual(drift_count, 1)

        decision = self.workflow.decide_checkpoint(
            checkpoint["checkpoint_id"], "reviewer", "accepted", "intent confirmed"
        )
        self.assertEqual(decision["decision"], "accepted")
        row = self.db.connection.execute(
            "SELECT status FROM module_checkpoints WHERE checkpoint_id = ?",
            (checkpoint["checkpoint_id"],),
        ).fetchone()
        self.assertEqual(row["status"], "accepted")
        drift_state = self.db.connection.execute(
            "SELECT state FROM semantic_drift ORDER BY drift_id DESC LIMIT 1"
        ).fetchone()[0]
        self.assertEqual(drift_state, "accepted")

    def test_workspace_only_toolbox_hard_blocks_direct_tools(self) -> None:
        toolbox = AgentToolbox(
            ToolboxConfig(
                work_root=self.project_root,
                workspace_enabled=True,
                policy_mode="workspace_only",
                run_id="policy-test",
            ),
            Debugger("policy-test"),
            index=self.index,
            semantic=self.semantic,
        )
        self.assertEqual(set(toolbox.available_tools()), set(WORKSPACE_TOOLS))
        result = toolbox.call("read_file", {"path": "a.py"})
        self.assertFalse(result.ok)
        self.assertIn("workspace_only", result.error)


if __name__ == "__main__":
    unittest.main()
