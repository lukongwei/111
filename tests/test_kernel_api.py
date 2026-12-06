"""HTTP contract tests for the Workspace Kernel Agent API.

The tests exercise the stdlib HTTP server exactly as an external agent would:
they start a ``ThreadingHTTPServer`` over a temporary database and talk to the
Kernel command / event / impact endpoints with ``HTTPConnection``.
"""

from __future__ import annotations

from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
from threading import Thread
import unittest

from CORE.index import IndexDatabase
from CORE.kernel import COMMAND_OPERATIONS
from DASHBOARD.backend.server import make_handler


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


class KernelApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temp.name)
        self.project_root = self.workspace / "tiny"
        self.project_root.mkdir()
        (self.project_root / "a.py").write_text(APP_SOURCE, encoding="utf-8")
        (self.project_root / "b.py").write_text(B_SOURCE, encoding="utf-8")
        (self.project_root / "test_b.py").write_text(TEST_SOURCE, encoding="utf-8")

        self.database_path = self.workspace / "index.sqlite3"
        self.server = ThreadingHTTPServer(
            ("127.0.0.1", 0), make_handler(self.workspace, self.database_path)
        )
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)

    def tearDown(self) -> None:
        self.connection.close()
        self.server.shutdown()
        self.server.server_close()
        self.temp.cleanup()

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def request(self, method: str, path: str, body: object | None = None):
        payload = None
        headers: dict[str, str] = {}
        if body is not None:
            payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"
        self.connection.request(method, path, payload, headers)
        response = self.connection.getresponse()
        raw = response.read()
        try:
            decoded: object = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            decoded = raw
        return response.status, decoded

    def ok(self, method: str, path: str, body: object | None = None):
        status, payload = self.request(method, path, body)
        self.assertEqual(status, 200, payload)
        self.assertIsInstance(payload, dict)
        self.assertTrue(payload.get("ok"), payload)
        return payload["data"]

    def setup_project(self) -> str:
        data = self.ok(
            "POST",
            "/api/console/projects",
            {"name": "tiny", "root_path": str(self.project_root)},
        )
        project_id = data["project"]["project_id"]
        self.ok("POST", f"/api/console/projects/{project_id}/scan")
        self.ok("POST", f"/api/console/projects/{project_id}/code")
        return project_id

    def command(
        self,
        actor: str,
        operation: str,
        parameters: dict[str, object],
        project_id: str | None = None,
        reason: str = "test reason",
    ):
        body: dict[str, object] = {
            "actor": actor,
            "operation": operation,
            "parameters": parameters,
            "reason": reason,
        }
        if project_id is not None:
            body["project_id"] = project_id
        return self.request("POST", "/api/agent/command", body)

    def accepted_command(self, actor, operation, parameters, project_id=None, reason="test reason"):
        status, payload = self.command(actor, operation, parameters, project_id, reason)
        self.assertEqual(status, 200, payload)
        self.assertIsInstance(payload, dict)
        self.assertTrue(payload.get("ok"), payload)
        result = payload["data"]
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["status"], "accepted")
        return result

    def create_goal(self, project_id: str, actor: str = "alice", title: str = "Goal A") -> dict:
        return self.accepted_command(
            actor,
            "create_goal",
            {"title": title, "description": f"{title} description"},
            project_id,
        )

    def create_module(
        self, project_id: str, goal_id: str, actor: str = "alice", name: str = "Module A"
    ) -> dict:
        return self.accepted_command(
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
            project_id,
        )

    def file_id(self, project_id: str, relative_path: str) -> str:
        files = self.ok("GET", f"/api/console/projects/{project_id}/files")["files"]
        return next(item["file_id"] for item in files if item["current_path"] == relative_path)

    def bind(self, project_id: str, module_id: str, implementation_id: str, actor: str = "alice"):
        return self.accepted_command(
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
            project_id,
        )

    # ------------------------------------------------------------------
    # Command / event endpoints
    # ------------------------------------------------------------------
    def test_create_goal_and_module_commands_record_events(self) -> None:
        project_id = self.setup_project()

        goal = self.create_goal(project_id)
        self.assertEqual(goal["event"]["event_type"], "GoalCreated")
        goal_id = goal["target"]
        self.assertEqual(goal["data"]["title"], "Goal A")
        self.assertIsNotNone(goal["command_id"])

        module = self.create_module(project_id, goal_id)
        self.assertEqual(module["event"]["event_type"], "ModuleCreated")
        module_id = module["target"]
        self.assertEqual(module["data"]["name"], "Module A")
        self.assertEqual(module["event"]["payload"]["goal_id"], goal_id)

        events = self.ok("GET", f"/api/agent/events?project_id={project_id}&limit=10")["events"]
        event_types = [event["event_type"] for event in events]
        self.assertIn("GoalCreated", event_types)
        self.assertIn("ModuleCreated", event_types)

        goal_event = next(event for event in events if event["event_type"] == "GoalCreated")
        self.assertEqual(goal_event["command_id"], goal["command_id"])
        self.assertEqual(goal_event["actor"], "alice")
        self.assertEqual(goal_event["object_id"], goal_id)
        self.assertEqual(goal_event["payload"]["goal_id"], goal_id)

        module_event = next(event for event in events if event["event_type"] == "ModuleCreated")
        self.assertEqual(module_event["command_id"], module["command_id"])
        self.assertEqual(module_event["object_id"], module_id)

        limited = self.ok("GET", f"/api/agent/events?project_id={project_id}&limit=1")["events"]
        self.assertEqual(len(limited), 1)
        self.assertEqual(limited[0]["event_type"], "ModuleCreated")

    def test_ai_can_take_over_ai_owned_goal_over_http(self) -> None:
        """HTTP 端点自动补 session：AI 改另一个 AI 拥有的对象不再 403。"""

        project_id = self.setup_project()
        goal = self.create_goal(project_id, actor="alice")
        updated = self.accepted_command(
            "bob", "update_goal", {"goal_id": goal["target"], "title": "bob update"}, project_id,
        )
        self.assertEqual(updated["event"]["event_type"], "GoalUpdated")
        self.assertEqual(updated["data"]["title"], "bob update")

    def test_cross_owner_rejection_returns_403_with_command_metadata(self) -> None:
        project_id = self.setup_project()
        goal = self.create_goal(project_id, actor="human:alice")
        goal_id = goal["target"]

        status, payload = self.command(
            "bob", "update_goal", {"goal_id": goal_id, "title": "hijacked"}, project_id
        )
        self.assertEqual(status, 403, payload)
        self.assertFalse(payload["ok"])
        self.assertIn("PermissionError", payload["error"])
        result = payload["data"]
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], "rejected")
        self.assertIsNotNone(result["command_id"])
        self.assertIsNone(result["event"])

        # The rejected attempt is persisted for audit, but no GoalUpdated event exists.
        with IndexDatabase(self.database_path) as database:
            row = database.connection.execute(
                "SELECT status, error FROM workspace_commands WHERE command_id = ?",
                (result["command_id"],),
            ).fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row["status"], "rejected")
        self.assertIn("PermissionError", row["error"])

        event_types = [
            event["event_type"]
            for event in self.ok("GET", f"/api/agent/events?project_id={project_id}")["events"]
        ]
        self.assertNotIn("GoalUpdated", event_types)

        # The real owner can still update.
        updated = self.accepted_command(
            "human:alice", "update_goal", {"goal_id": goal_id, "title": "owned update"}, project_id
        )
        self.assertEqual(updated["event"]["event_type"], "GoalUpdated")

    # ------------------------------------------------------------------
    # Impact endpoint
    # ------------------------------------------------------------------
    def test_impact_endpoint_returns_derived_candidates(self) -> None:
        project_id = self.setup_project()
        goal_id = self.create_goal(project_id)["target"]
        module_a = self.create_module(project_id, goal_id, name="Module A")["target"]
        module_b = self.create_module(project_id, goal_id, name="Module B")["target"]

        file_a = self.file_id(project_id, "a.py")
        file_b = self.file_id(project_id, "b.py")

        implementation_a = self.accepted_command(
            "alice",
            "create_implementation",
            {
                "reference_type": "file",
                "reference_id": file_a,
                "observed_meaning": "module A implementation",
            },
            project_id,
        )["target"]
        implementation_b = self.accepted_command(
            "alice",
            "create_implementation",
            {
                "reference_type": "file",
                "reference_id": file_b,
                "observed_meaning": "module B implementation",
            },
            project_id,
        )["target"]

        self.bind(project_id, module_a, implementation_a)
        self.bind(project_id, module_b, implementation_b)

        with IndexDatabase(self.database_path) as database:
            commands_before = database.connection.execute(
                "SELECT COUNT(*) FROM workspace_commands"
            ).fetchone()[0]

        url = (
            f"/api/agent/impact?project_id={project_id}"
            f"&object_type=module&object_id={module_a}"
        )
        candidates = self.ok("GET", url)["candidates"]

        with IndexDatabase(self.database_path) as database:
            commands_after = database.connection.execute(
                "SELECT COUNT(*) FROM workspace_commands"
            ).fetchone()[0]
        self.assertEqual(commands_before, commands_after, "impact must be read-only")

        candidate_ids = [candidate["object_id"] for candidate in candidates]
        self.assertIn(module_b, candidate_ids)
        self.assertNotIn(module_a, candidate_ids)

        candidate = next(item for item in candidates if item["object_id"] == module_b)
        self.assertEqual(candidate["object_type"], "module")
        self.assertEqual(candidate["module_id"], module_b)
        self.assertGreater(candidate["score"], 0.0)
        self.assertTrue(candidate["relation_types"])
        self.assertTrue(candidate["evidence"])
        self.assertTrue(candidate["related_files"])

    def test_module_proposals_endpoint_is_read_only(self) -> None:
        project_id = self.setup_project()

        with IndexDatabase(self.database_path) as database:
            commands_before = database.connection.execute(
                "SELECT COUNT(*) FROM workspace_commands"
            ).fetchone()[0]

        data = self.ok(
            "GET",
            f"/api/agent/module-proposals?project_id={project_id}&max_files=2&max_lines=2000",
        )

        self.assertTrue(data["read_only"])
        self.assertEqual(data["project_id"], project_id)
        self.assertGreaterEqual(data["summary"]["node_count"], 2)
        self.assertGreaterEqual(data["summary"]["module_count"], 1)
        self.assertTrue(data["modules"])
        self.assertEqual(data["apply_hint"]["operation"], "declare_modules")

        with IndexDatabase(self.database_path) as database:
            commands_after = database.connection.execute(
                "SELECT COUNT(*) FROM workspace_commands"
            ).fetchone()[0]
        self.assertEqual(commands_before, commands_after, "module proposals must not write commands")

    def test_module_proposals_can_be_materialized_by_agent(self) -> None:
        project_id = self.setup_project()

        with IndexDatabase(self.database_path) as database:
            commands_before = database.connection.execute(
                "SELECT COUNT(*) FROM workspace_commands"
            ).fetchone()[0]

        status, payload = self.request(
            "POST",
            "/api/agent/module-proposals/apply",
            {
                "project_id": project_id,
                "actor": "AutoArchitect",
                "reason": "Agent applies deterministic module boundaries",
                "goal_title": "Module boundary auto-plan",
                "paths": ["a.py", "b.py"],
                "max_files": 4,
                "max_lines": 2000,
            },
        )
        self.assertEqual(status, 200, payload)
        self.assertTrue(payload["ok"], payload)
        result = payload["data"]
        self.assertTrue(result["ok"])
        self.assertTrue(result["goal_id"])
        self.assertGreaterEqual(result["declared_count"], 1)
        self.assertIsNotNone(result["declaration"])
        self.assertIsNotNone(result["derived_relations"])

        with IndexDatabase(self.database_path) as database:
            module_count = database.connection.execute(
                "SELECT COUNT(*) FROM semantic_modules"
            ).fetchone()[0]
            implementation_count = database.connection.execute(
                "SELECT COUNT(*) FROM semantic_implementations"
            ).fetchone()[0]
            commands_after = database.connection.execute(
                "SELECT COUNT(*) FROM workspace_commands"
            ).fetchone()[0]
        self.assertEqual(module_count, result["declared_count"])
        self.assertGreaterEqual(implementation_count, result["declared_count"])
        self.assertGreater(commands_after, commands_before)

        status, second = self.request(
            "POST",
            "/api/agent/module-proposals/apply",
            {
                "project_id": project_id,
                "actor": "AutoArchitect",
                "reason": "Repeat apply must not duplicate modules",
                "paths": ["a.py", "b.py"],
                "max_files": 4,
                "max_lines": 2000,
            },
        )
        self.assertEqual(status, 200, second)
        self.assertTrue(second["ok"], second)
        self.assertEqual(second["data"]["declared_count"], 0)
        self.assertGreaterEqual(second["data"]["skipped_existing_count"], 1)
        with IndexDatabase(self.database_path) as database:
            module_count_after_second = database.connection.execute(
                "SELECT COUNT(*) FROM semantic_modules"
            ).fetchone()[0]
        self.assertEqual(module_count_after_second, module_count)

    def test_project_uml_endpoint_returns_chinese_view_models(self) -> None:
        project_id = self.setup_project()
        data = self.ok("GET", f"/api/agent/uml?project_id={project_id}&max_nodes=12")
        self.assertEqual(data["project"]["project_id"], project_id)
        self.assertEqual(len(data["diagrams"]), 4)
        self.assertTrue(data["purpose"])
        for diagram in data["diagrams"]:
            self.assertTrue(diagram["title"])
            self.assertTrue(diagram["math_hint"])
            for node in diagram["nodes"]:
                self.assertTrue(node["purpose"])
                self.assertIn("paths", node)

    def test_auto_materialization_skips_existing_module_files_without_modifying_them(self) -> None:
        project_id = self.setup_project()
        goal = self.create_goal(project_id, actor="Alice", title="Existing goal")
        module = self.create_module(
            project_id, goal["target"], actor="Alice", name="Existing module"
        )
        a_file_id = self.file_id(project_id, "a.py")
        implementation = self.accepted_command(
            "Alice",
            "create_implementation",
            {
                "reference_type": "file",
                "reference_id": a_file_id,
                "observed_meaning": "Existing implementation",
            },
            project_id,
        )
        self.bind(project_id, module["target"], implementation["target"], actor="Alice")

        with IndexDatabase(self.database_path) as database:
            before_module = dict(database.connection.execute(
                "SELECT module_id, name, function, primary_goal_id, state, updated_at "
                "FROM semantic_modules WHERE module_id = ?",
                (module["target"],),
            ).fetchone())
            before_implementations = {
                str(row[0]) for row in database.connection.execute(
                    "SELECT si.implementation_id FROM semantic_relations sr "
                    "JOIN semantic_implementations si ON si.implementation_id = sr.target_id "
                    "WHERE sr.source_type = 'module' AND sr.source_id = ? "
                    "AND sr.relation_type = 'realized_by' AND sr.state = 'active'",
                    (module["target"],),
                ).fetchall()
            }

        status, payload = self.request(
            "POST",
            "/api/agent/module-proposals/apply",
            {
                "project_id": project_id,
                "actor": "AutoArchitect",
                "reason": "Generated modules must not overlap existing modules",
                "paths": ["a.py", "b.py"],
                "max_files": 4,
                "max_lines": 2000,
            },
        )
        self.assertEqual(status, 200, payload)
        result = payload["data"]
        self.assertEqual(result["declared_count"], 0)
        self.assertGreaterEqual(result["skipped_existing_count"], 1)
        skipped = result["skipped_existing"][0]
        self.assertEqual(skipped["duplicate_of"], module["target"])
        self.assertGreaterEqual(skipped["overlap_file_count"], 1)

        with IndexDatabase(self.database_path) as database:
            after_module = dict(database.connection.execute(
                "SELECT module_id, name, function, primary_goal_id, state, updated_at "
                "FROM semantic_modules WHERE module_id = ?",
                (module["target"],),
            ).fetchone())
            after_implementations = {
                str(row[0]) for row in database.connection.execute(
                    "SELECT si.implementation_id FROM semantic_relations sr "
                    "JOIN semantic_implementations si ON si.implementation_id = sr.target_id "
                    "WHERE sr.source_type = 'module' AND sr.source_id = ? "
                    "AND sr.relation_type = 'realized_by' AND sr.state = 'active'",
                    (module["target"],),
                ).fetchall()
            }
        self.assertEqual(before_module, after_module)
        self.assertEqual(before_implementations, after_implementations)

    def test_impact_endpoint_validates_required_parameters(self) -> None:
        status, payload = self.request(
            "GET", "/api/agent/impact?project_id=&object_type=module&object_id=M-1"
        )
        self.assertEqual(status, 400, payload)
        self.assertFalse(payload["ok"])

    # ------------------------------------------------------------------
    # Capabilities
    # ------------------------------------------------------------------
    def test_capabilities_lists_kernel_endpoints_and_operations(self) -> None:
        data = self.ok("GET", "/api/agent/capabilities")
        endpoints = data["endpoints"]
        for endpoint in (
            "POST /api/agent/command",
            "GET /api/agent/events",
            "GET /api/agent/impact",
            "GET /api/agent/module-proposals",
            "GET /api/agent/uml",
        ):
            self.assertIn(endpoint, endpoints)
        # Existing agent contract must remain advertised.
        self.assertIn("POST /api/agent/context", endpoints)
        self.assertIn("POST /api/agent/request", endpoints)

        operations = data.get("kernel_operations") or data.get("command_operations")
        self.assertEqual(list(operations), list(COMMAND_OPERATIONS))


if __name__ == "__main__":
    unittest.main()