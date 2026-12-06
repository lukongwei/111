"""Workspace Kernel Phase 1 tests."""

from pathlib import Path
import tempfile
import unittest

from CORE.index import IndexDatabase, IndexService
from CORE.kernel import WorkspaceKernel
from CORE.semantic import SemanticService


APP_SOURCE = """import b
from b import helper


def run():
    return helper()
"""

B_SOURCE = """def helper():
    return 42
"""

TEST_SOURCE = """from b import helper


def test_helper():
    assert helper() == 42
"""


class WorkspaceKernelTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.project_root = self.root / "project"
        self.project_root.mkdir()
        (self.project_root / "a.py").write_text(APP_SOURCE, encoding="utf-8")
        (self.project_root / "b.py").write_text(B_SOURCE, encoding="utf-8")
        (self.project_root / "test_b.py").write_text(TEST_SOURCE, encoding="utf-8")
        self.database_path = self.root / "index.sqlite3"
        self.db = IndexDatabase(self.database_path)
        self.index = IndexService(self.db)
        self.project = self.index.register_project("kernel-project", self.project_root)
        self.index.scan_project(self.project.project_id)
        self.index.index_code(self.project.project_id)
        self.kernel = WorkspaceKernel(self.db)

    def tearDown(self) -> None:
        try:
            self.db.close()
        finally:
            self.temp.cleanup()

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _execute(self, actor: str, operation: str, parameters: dict, project_id: str | None = None, reason: str = "test reason", session: str | None = None) -> dict:
        payload = {
            "actor": actor,
            "operation": operation,
            "parameters": parameters,
            "reason": reason,
        }
        if project_id is not None:
            payload["project_id"] = project_id
        if session is not None:
            payload["session"] = session
        return self.kernel.execute(payload)

    def _create_goal(self, actor: str = "alice", title: str = "Goal A", project_id: str | None = None) -> str:
        project = project_id if project_id is not None else self.project.project_id
        result = self._execute(
            actor, "create_goal", {"title": title, "description": f"{title} description"}, project,
        )
        self.assertTrue(result["ok"], result["error"])
        return str(result["target"])

    def _create_module(self, goal_id: str, actor: str = "alice", name: str = "Module A", project_id: str | None = None) -> str:
        project = project_id if project_id is not None else self.project.project_id
        result = self._execute(
            actor,
            "create_module",
            {
                "name": name,
                "function": f"{name} function",
                "goal_id": goal_id,
                "rationale": f"{name} rationale",
                "trigger": "trigger",
                "gap": "gap",
                "response": "response",
            },
            project,
        )
        self.assertTrue(result["ok"], result["error"])
        return str(result["target"])

    def _create_implementation(self, reference_type: str, reference_id: str, actor: str = "alice") -> str:
        result = self._execute(
            actor,
            "create_implementation",
            {
                "reference_type": reference_type,
                "reference_id": reference_id,
                "observed_meaning": f"observed {reference_id}",
            },
            self.project.project_id,
        )
        self.assertTrue(result["ok"], result["error"])
        return str(result["target"])

    def _bind(self, module_id: str, implementation_id: str, actor: str = "alice") -> dict:
        return self._execute(
            actor,
            "bind_implementation",
            {
                "module_id": module_id,
                "implementation_id": implementation_id,
                "rationale": "binding rationale",
                "trigger": "trigger",
                "gap": "gap",
                "response": "response",
            },
            self.project.project_id,
        )

    def _file_id(self, relative_path: str) -> str:
        return next(
            file.file_id for file in self.index.list_files(self.project.project_id)
            if file.current_path == relative_path
        )

    # ------------------------------------------------------------------
    # Goal / Module events
    # ------------------------------------------------------------------

    def test_create_goal_records_event_and_persists_goal(self) -> None:
        result = self._execute(
            "alice",
            "create_goal",
            {"title": "Traceable goal", "description": "Keep the kernel deterministic"},
            self.project.project_id,
        )
        self.assertTrue(result["ok"], result["error"])
        self.assertEqual(result["status"], "accepted")
        self.assertEqual(result["operation"], "create_goal")
        goal_id = result["target"]
        self.assertTrue(goal_id)
        self.assertIsNotNone(result["event"])
        self.assertEqual(result["event"]["event_type"], "GoalCreated")
        self.assertEqual(result["event"]["object_id"], goal_id)
        self.assertEqual(result["data"]["title"], "Traceable goal")

        row = self.db.connection.execute(
            "SELECT * FROM semantic_goals WHERE goal_id = ?", (goal_id,),
        ).fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row["title"], "Traceable goal")
        self.assertEqual(row["state"], "active")
        self.assertEqual(row["created_by"], "alice")

        command = self.db.connection.execute(
            "SELECT * FROM workspace_commands WHERE command_id = ?", (result["command_id"],),
        ).fetchone()
        self.assertEqual(command["status"], "accepted")
        self.assertEqual(command["operation"], "create_goal")

        events = self.kernel.events(project_id=self.project.project_id)
        self.assertIn("GoalCreated", [event["event_type"] for event in events])
        kernel_owner = self.kernel.ownership("goal", goal_id)
        self.assertIsNotNone(kernel_owner)
        self.assertEqual(kernel_owner["owner"], "alice")

    def test_create_module_records_event_and_binds_goal(self) -> None:
        goal_id = self._create_goal()
        result = self._execute(
            "alice",
            "create_module",
            {
                "name": "Kernel Module",
                "function": "Dispatch commands",
                "goal_id": goal_id,
                "rationale": "the goal needs a module",
                "trigger": "commands exist",
                "gap": "raw semantic writes are not auditable",
                "response": "wrap writes in commands",
            },
            self.project.project_id,
        )
        self.assertTrue(result["ok"], result["error"])
        module_id = result["target"]
        self.assertEqual(result["event"]["event_type"], "ModuleCreated")
        self.assertEqual(result["data"]["name"], "Kernel Module")

        row = self.db.connection.execute(
            "SELECT * FROM semantic_modules WHERE module_id = ?", (module_id,),
        ).fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row["state"], "active")
        relations = self.db.connection.execute(
            "SELECT * FROM semantic_relations WHERE source_type = 'module' AND source_id = ? "
            "AND relation_type = 'implements' AND target_id = ?",
            (module_id, goal_id),
        ).fetchall()
        self.assertEqual(len(relations), 1)
        self.assertEqual(self.kernel.ownership("module", module_id)["owner"], "alice")

    # ------------------------------------------------------------------
    # Ownership
    # ------------------------------------------------------------------

    def test_cross_owner_update_is_rejected_and_audited(self) -> None:
        goal_id = self._create_goal()
        before = self.db.connection.execute(
            "SELECT title FROM semantic_goals WHERE goal_id = ?", (goal_id,),
        ).fetchone()["title"]

        rejected = self._execute(
            "bob", "update_goal", {"goal_id": goal_id, "title": "hijacked"}, self.project.project_id,
        )
        self.assertFalse(rejected["ok"])
        self.assertEqual(rejected["status"], "rejected")
        self.assertIsNone(rejected["event"])
        self.assertIn("PermissionError", rejected["error"])
        self.assertIn("does not own", rejected["error"])
        after = self.db.connection.execute(
            "SELECT title FROM semantic_goals WHERE goal_id = ?", (goal_id,),
        ).fetchone()["title"]
        self.assertEqual(before, after)

        command = self.db.connection.execute(
            "SELECT * FROM workspace_commands WHERE command_id = ?", (rejected["command_id"],),
        ).fetchone()
        self.assertEqual(command["status"], "rejected")
        self.assertIsNotNone(command["error"])
        self.assertNotIn(
            "GoalUpdated", [event["event_type"] for event in self.kernel.events(project_id=self.project.project_id)],
        )

        owner_update = self._execute(
            "alice", "update_goal", {"goal_id": goal_id, "title": "owned update"}, self.project.project_id,
        )
        self.assertTrue(owner_update["ok"], owner_update["error"])
        self.assertEqual(owner_update["event"]["event_type"], "GoalUpdated")

    def test_ai_can_take_over_ai_owned_object_within_task_session(self) -> None:
        goal_id = self._create_goal()  # alice 创建
        takeover = self._execute(
            "bob", "update_goal",
            {"goal_id": goal_id, "title": "session takeover"},
            self.project.project_id, session="task-1",
        )
        self.assertTrue(takeover["ok"], takeover["error"])
        self.assertEqual(takeover["event"]["event_type"], "GoalUpdated")
        title = self.db.connection.execute(
            "SELECT title FROM semantic_goals WHERE goal_id = ?", (goal_id,),
        ).fetchone()["title"]
        self.assertEqual(title, "session takeover")

    def test_human_owned_object_is_protected_even_in_task_session(self) -> None:
        created = self._execute(
            "human:alice", "create_goal",
            {"title": "Human goal", "description": "owned by human"},
            self.project.project_id,
        )
        self.assertTrue(created["ok"], created["error"])
        rejected = self._execute(
            "bob", "update_goal",
            {"goal_id": created["target"], "title": "hijacked"},
            self.project.project_id, session="task-1",
        )
        self.assertFalse(rejected["ok"])
        self.assertIn("does not own", rejected["error"])

    def test_unowned_object_may_be_updated(self) -> None:
        semantic = SemanticService(self.db)
        goal = semantic.create_goal("Unowned goal", "created outside kernel", created_by="system")
        result = self._execute(
            "bob", "update_goal", {"goal_id": goal.object_id, "title": "bob update"}, self.project.project_id,
        )
        self.assertTrue(result["ok"], result["error"])
        self.assertEqual(result["event"]["event_type"], "GoalUpdated")
        self.assertIsNone(self.kernel.ownership("goal", goal.object_id))

    def test_change_ownership_requires_owner_or_human(self) -> None:
        goal_id = self._create_goal()
        rejected = self._execute(
            "bob", "change_ownership",
            {"object_type": "goal", "object_id": goal_id, "new_owner": "bob"},
            self.project.project_id,
        )
        self.assertFalse(rejected["ok"])
        self.assertIsNone(rejected["event"])
        self.assertEqual(self.kernel.ownership("goal", goal_id)["owner"], "alice")

        accepted = self._execute(
            "alice", "change_ownership",
            {"object_type": "goal", "object_id": goal_id, "new_owner": "bob"},
            self.project.project_id,
        )
        self.assertTrue(accepted["ok"], accepted["error"])
        self.assertEqual(accepted["event"]["event_type"], "OwnershipChanged")
        self.assertEqual(self.kernel.ownership("goal", goal_id)["owner"], "bob")

        human = self._execute(
            "Human", "change_ownership",
            {"object_type": "goal", "object_id": goal_id, "new_owner": "carol"},
            self.project.project_id,
        )
        self.assertTrue(human["ok"], human["error"])
        self.assertEqual(self.kernel.ownership("goal", goal_id)["owner"], "carol")

    def test_update_delete_and_relation_commands_are_audited(self) -> None:
        goal_id = self._create_goal(title="Lifecycle goal")
        module_id = self._create_module(goal_id, name="Lifecycle module")

        updated = self._execute(
            "alice", "update_module",
            {"module_id": module_id, "changes": {"function": "updated function"}},
            self.project.project_id,
        )
        self.assertTrue(updated["ok"], updated["error"])
        self.assertEqual(updated["event"]["event_type"], "ModuleUpdated")
        self.assertEqual(
            self.db.connection.execute(
                "SELECT function FROM semantic_modules WHERE module_id = ?", (module_id,),
            ).fetchone()[0],
            "updated function",
        )

        deprecated = self._execute(
            "alice", "delete_module", {"module_id": module_id}, self.project.project_id,
        )
        self.assertTrue(deprecated["ok"], deprecated["error"])
        self.assertEqual(deprecated["event"]["event_type"], "ModuleDeprecated")
        self.assertEqual(deprecated["data"]["state"], "deprecated")

        second_goal = self._create_goal(title="Conflict goal")
        relation = self._execute(
            "alice", "create_relation",
            {
                "source_type": "goal",
                "source_id": goal_id,
                "relation_type": "conflict",
                "target_type": "goal",
                "target_id": second_goal,
                "rationale": "goals conflict",
                "trigger": "conflict observed",
                "gap": "one goal must adapt",
                "response": "record conflict relation",
            },
            self.project.project_id,
        )
        self.assertTrue(relation["ok"], relation["error"])
        self.assertEqual(relation["event"]["event_type"], "RelationCreated")
        self.assertEqual(relation["data"]["relation_type"], "conflict")

        deleted = self._execute(
            "alice", "delete_goal", {"goal_id": second_goal}, self.project.project_id,
        )
        self.assertTrue(deleted["ok"], deleted["error"])
        self.assertEqual(deleted["event"]["event_type"], "GoalDeprecated")
        self.assertEqual(
            self.db.connection.execute(
                "SELECT state FROM semantic_goals WHERE goal_id = ?", (second_goal,),
            ).fetchone()[0],
            "deprecated",
        )

    # ------------------------------------------------------------------
    # Impact
    # ------------------------------------------------------------------

    def test_impact_returns_related_module_candidate_without_writing(self) -> None:
        goal_id = self._create_goal()
        module_a = self._create_module(goal_id, name="Module A")
        module_b = self._create_module(goal_id, name="Module B")
        file_a = self._file_id("a.py")
        file_b = self._file_id("b.py")
        implementation_a = self._create_implementation("file", file_a)
        implementation_b = self._create_implementation("file", file_b)
        self.assertTrue(self._bind(module_a, implementation_a)["ok"])
        self.assertTrue(self._bind(module_b, implementation_b)["ok"])

        commands_before = self.db.connection.execute("SELECT COUNT(*) FROM workspace_commands").fetchone()[0]
        events_before = self.db.connection.execute("SELECT COUNT(*) FROM workspace_events").fetchone()[0]
        changes_before = self.db.connection.total_changes

        candidates = self.kernel.impact(self.project.project_id, "module", module_a)

        self.assertEqual(self.db.connection.total_changes, changes_before)
        self.assertEqual(
            self.db.connection.execute("SELECT COUNT(*) FROM workspace_commands").fetchone()[0],
            commands_before,
        )
        self.assertEqual(
            self.db.connection.execute("SELECT COUNT(*) FROM workspace_events").fetchone()[0],
            events_before,
        )
        candidate_ids = [candidate["object_id"] for candidate in candidates]
        self.assertIn(module_b, candidate_ids)
        self.assertNotIn(module_a, candidate_ids)
        candidate = next(item for item in candidates if item["object_id"] == module_b)
        self.assertEqual(candidate["object_type"], "module")
        self.assertGreater(candidate["score"], 0.0)
        self.assertTrue(candidate["relation_types"])
        self.assertTrue(candidate["evidence"])

    # ------------------------------------------------------------------
    # Rebuild and persistence
    # ------------------------------------------------------------------

    def test_derived_symbols_and_relations_rebuild_consistently(self) -> None:
        before_symbols = {
            (row["symbol_id"], row["qualified_name"], row["kind"])
            for row in self.db.connection.execute(
                "SELECT symbol_id, qualified_name, kind FROM symbols WHERE project_id = ?",
                (self.project.project_id,),
            ).fetchall()
        }
        before_relations = {
            (row["source_type"], row["source_id"], row["relation_type"], row["target_type"], row["target_id"])
            for row in self.db.connection.execute(
                "SELECT source_type, source_id, relation_type, target_type, target_id "
                "FROM relations WHERE project_id = ?",
                (self.project.project_id,),
            ).fetchall()
        }
        self.assertTrue(before_symbols)
        self.assertTrue(before_relations)

        with self.db.transaction():
            self.db.connection.execute("DELETE FROM relations WHERE project_id = ?", (self.project.project_id,))
            self.db.connection.execute("DELETE FROM symbols WHERE project_id = ?", (self.project.project_id,))
        self.assertEqual(
            self.db.connection.execute(
                "SELECT COUNT(*) FROM symbols WHERE project_id = ?", (self.project.project_id,),
            ).fetchone()[0],
            0,
        )
        self.assertEqual(
            self.db.connection.execute(
                "SELECT COUNT(*) FROM relations WHERE project_id = ?", (self.project.project_id,),
            ).fetchone()[0],
            0,
        )

        self.index.index_code(self.project.project_id)

        after_symbols = {
            (row["symbol_id"], row["qualified_name"], row["kind"])
            for row in self.db.connection.execute(
                "SELECT symbol_id, qualified_name, kind FROM symbols WHERE project_id = ?",
                (self.project.project_id,),
            ).fetchall()
        }
        after_relations = {
            (row["source_type"], row["source_id"], row["relation_type"], row["target_type"], row["target_id"])
            for row in self.db.connection.execute(
                "SELECT source_type, source_id, relation_type, target_type, target_id "
                "FROM relations WHERE project_id = ?",
                (self.project.project_id,),
            ).fetchall()
        }
        self.assertEqual(before_symbols, after_symbols)
        self.assertEqual(before_relations, after_relations)
        self.assertEqual(len(before_symbols), len(after_symbols))
        self.assertEqual(len(before_relations), len(after_relations))

    def test_close_and_reopen_keeps_current_state_and_history(self) -> None:
        goal_id = self._create_goal(title="Persistent goal")
        module_id = self._create_module(goal_id, name="Persistent module")
        command_count = self.db.connection.execute(
            "SELECT COUNT(*) FROM workspace_commands WHERE project_id = ?", (self.project.project_id,),
        ).fetchone()[0]
        event_count = self.db.connection.execute(
            "SELECT COUNT(*) FROM workspace_events WHERE project_id = ?", (self.project.project_id,),
        ).fetchone()[0]
        self.db.close()

        self.db = IndexDatabase(self.database_path)
        reopened = WorkspaceKernel(self.db)
        version = self.db.connection.execute(
            "SELECT value FROM metadata WHERE key = 'schema_version'"
        ).fetchone()[0]
        self.assertEqual(version, "9")
        goal = self.db.connection.execute(
            "SELECT * FROM semantic_goals WHERE goal_id = ?", (goal_id,),
        ).fetchone()
        self.assertIsNotNone(goal)
        self.assertEqual(goal["title"], "Persistent goal")
        self.assertEqual(goal["state"], "active")
        module = self.db.connection.execute(
            "SELECT * FROM semantic_modules WHERE module_id = ?", (module_id,),
        ).fetchone()
        self.assertEqual(module["state"], "active")
        self.assertEqual(reopened.ownership("goal", goal_id)["owner"], "alice")
        self.assertEqual(reopened.ownership("module", module_id)["owner"], "alice")
        events = reopened.events(project_id=self.project.project_id, limit=50)
        event_types = [event["event_type"] for event in events]
        self.assertIn("GoalCreated", event_types)
        self.assertIn("ModuleCreated", event_types)
        self.assertEqual(
            self.db.connection.execute(
                "SELECT COUNT(*) FROM workspace_commands WHERE project_id = ?", (self.project.project_id,),
            ).fetchone()[0],
            command_count,
        )
        self.assertEqual(
            self.db.connection.execute(
                "SELECT COUNT(*) FROM workspace_events WHERE project_id = ?", (self.project.project_id,),
            ).fetchone()[0],
            event_count,
        )


    def test_record_file_change_reconciles_direct_file_creation(self) -> None:
        path = self.project_root / "new_module.py"
        path.write_text("def new_function():\n    return 123\n", encoding="utf-8")
        result = self._execute(
            "alice",
            "record_file_change",
            {"path": "new_module.py"},
            self.project.project_id,
        )
        self.assertTrue(result["ok"], result["error"])
        self.assertEqual(result["event"]["event_type"], "FileRecorded")
        self.assertEqual(result["event"]["payload"]["action"], "created")
        row = self.db.connection.execute(
            "SELECT file_id, content_hash FROM files WHERE project_id = ? AND current_path = ?",
            (self.project.project_id, "new_module.py"),
        ).fetchone()
        self.assertIsNotNone(row)
        self.assertTrue(row["content_hash"])
        symbols = self.db.connection.execute(
            "SELECT name FROM symbols WHERE project_id = ? AND file_id = ?",
            (self.project.project_id, row["file_id"]),
        ).fetchall()
        self.assertIn("new_function", {item["name"] for item in symbols})

        path.write_text("def new_function():\n    return 456\n", encoding="utf-8")
        updated = self._execute(
            "alice",
            "record_file_change",
            {"path": "new_module.py"},
            self.project.project_id,
        )
        self.assertTrue(updated["ok"], updated["error"])
        self.assertEqual(updated["event"]["payload"]["action"], "updated")
        self.assertNotEqual(updated["event"]["payload"]["content_hash"], row["content_hash"])
        event_types = [event["event_type"] for event in self.kernel.events(self.project.project_id)]
        self.assertIn("FileRecorded", event_types)

if __name__ == "__main__":
    unittest.main()
