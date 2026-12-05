"""Agent Bridge service and HTTP contract tests."""

from __future__ import annotations

from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
from threading import Thread
import unittest

from CORE.agent_bridge import AgentBridgeService, POLICY_MODES
from CORE.index import IndexDatabase, IndexService
from CORE.kernel import WorkspaceKernel
from DASHBOARD.backend.server import make_handler


APP_SOURCE = """def interest_score(value):
    return value * 2


def helper(value):
    return interest_score(value)
"""


class BridgeTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temp.name)
        self.project_root = self.workspace / "project"
        self.project_root.mkdir()
        (self.project_root / "app.py").write_text(APP_SOURCE, encoding="utf-8")
        self.database_path = self.workspace / "index.sqlite3"
        self.db = IndexDatabase(self.database_path)
        self.index = IndexService(self.db)
        self.project = self.index.register_project("bridge-project", self.project_root)
        self.index.scan_project(self.project.project_id)
        self.index.index_code(self.project.project_id)
        self.bridge = AgentBridgeService(self.db)

    def tearDown(self) -> None:
        self.db.close()
        self.temp.cleanup()

    def start(self, agent: str = "agent-1", policy_mode: str = "workspace_first", **kwargs) -> dict:
        return self.bridge.start_session(agent, self.project.project_id, policy_mode, **kwargs)

    def create_goal(self, session_id: str, actor: str = "alice", title: str = "Goal A") -> dict:
        return self.bridge.tool(
            session_id,
            "command",
            {
                "actor": actor,
                "operation": "create_goal",
                "parameters": {"title": title, "description": f"{title} description"},
                "reason": "bridge test",
                "project_id": self.project.project_id,
            },
        )


class AgentBridgeServiceTests(BridgeTestCase):
    def test_start_session_persists_policy_metadata_and_defaults(self) -> None:
        session = self.start("agent-alpha", "workspace_only", metadata={"purpose": "test"})
        self.assertEqual(session["agent"], "agent-alpha")
        self.assertEqual(session["project_id"], self.project.project_id)
        self.assertEqual(session["policy_mode"], "workspace_only")
        self.assertEqual(session["metadata"], {"purpose": "test"})
        self.assertTrue(session["session_id"].startswith("AS-"))
        self.assertTrue(session["created_at"])
        self.assertTrue(session["updated_at"])

        row = self.db.connection.execute(
            "SELECT agent, project_id, policy_mode, metadata FROM agent_sessions "
            "WHERE session_id = ?",
            (session["session_id"],),
        ).fetchone()
        self.assertEqual(row["agent"], "agent-alpha")
        self.assertEqual(row["policy_mode"], "workspace_only")
        self.assertEqual(json.loads(row["metadata"]), {"purpose": "test"})

        default_session = self.bridge.start_session("agent-beta", self.project.project_id)
        self.assertEqual(default_session["policy_mode"], "workspace_first")
        self.assertEqual(default_session["metadata"], {})

        with self.assertRaises(ValueError):
            self.bridge.start_session("agent-gamma", policy_mode="root_shell")
        with self.assertRaises(ValueError):
            self.bridge.start_session("agent-gamma", metadata=["not", "an", "object"])

    def test_context_tool_returns_package_and_logs_behavior(self) -> None:
        session = self.start()
        result = self.bridge.tool(
            session["session_id"],
            "context",
            {"task": "interest_score", "max_items": 4},
        )
        self.assertEqual(result["project_id"], self.project.project_id)
        self.assertTrue(result["items"])
        self.assertGreaterEqual(result["total_tokens"], 0)
        for item in result["items"]:
            self.assertIn("score", item)
            self.assertIn("reason", item)

        rows = self.bridge.behavior(session_id=session["session_id"])
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["action"], "context")
        self.assertEqual(row["status"], "ok")
        self.assertEqual(row["interface"], "http")
        self.assertEqual(row["policy_mode"], "workspace_first")
        self.assertEqual(row["agent"], "agent-1")
        self.assertEqual(row["project_id"], self.project.project_id)
        self.assertEqual(row["arguments"], {"task": "interest_score", "max_items": 4})
        self.assertIsNone(row["error"])
        self.assertIsNone(row["workspace_command_id"])
        self.assertGreaterEqual(row["duration_ms"], 0)
        self.assertLessEqual(len(row["result_summary"]), 600)

    def test_command_tool_wraps_kernel_and_logs_command_id(self) -> None:
        session = self.start()
        result = self.create_goal(session["session_id"], title="Bridged goal")
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["status"], "accepted")
        self.assertEqual(result["operation"], "create_goal")
        self.assertEqual(result["event"]["event_type"], "GoalCreated")
        self.assertTrue(result["command_id"])

        command = self.db.connection.execute(
            "SELECT * FROM workspace_commands WHERE command_id = ?",
            (result["command_id"],),
        ).fetchone()
        self.assertIsNotNone(command)
        self.assertEqual(command["status"], "accepted")

        rows = self.bridge.behavior(session_id=session["session_id"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["action"], "command")
        self.assertEqual(rows[0]["status"], "ok")
        self.assertEqual(rows[0]["workspace_command_id"], result["command_id"])
        self.assertIn("GoalCreated", rows[0]["result_summary"])

    def test_unsupported_action_is_rejected_but_logged(self) -> None:
        session = self.start()
        result = self.bridge.tool(session["session_id"], "delete_everything", {"force": True})
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "unsupported action: delete_everything")

        rows = self.bridge.behavior(session_id=session["session_id"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["action"], "delete_everything")
        self.assertEqual(rows[0]["status"], "rejected")
        self.assertIn("unsupported action", rows[0]["error"])
        self.assertEqual(rows[0]["arguments"], {"force": True})

    def test_action_error_is_logged_and_reraised(self) -> None:
        session = self.start("agent-error", "workspace_only")
        with self.assertRaises(ValueError):
            self.bridge.tool(session["session_id"], "context", {})

        rows = self.bridge.behavior(session_id=session["session_id"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["action"], "context")
        self.assertEqual(rows[0]["status"], "error")
        self.assertEqual(rows[0]["policy_mode"], "workspace_only")
        self.assertIn("task is required", rows[0]["error"])

    def test_events_and_impact_actions_delegate_to_kernel(self) -> None:
        session = self.start()
        goal = self.create_goal(session["session_id"])

        events = self.bridge.tool(
            session["session_id"], "events", {"project_id": self.project.project_id, "limit": 5}
        )
        event_types = [event["event_type"] for event in events["events"]]
        self.assertIn("GoalCreated", event_types)

        impact = self.bridge.tool(
            session["session_id"],
            "impact",
            {
                "object_type": "goal",
                "object_id": goal["target"],
            },
        )
        self.assertIn("candidates", impact)
        # create_goal + events + impact are all logged.
        self.assertEqual(len(self.bridge.behavior(session_id=session["session_id"])), 3)

    def test_request_action_defaults_to_session_project(self) -> None:
        session = self.start()
        result = self.bridge.tool(
            session["session_id"],
            "request",
            {"op": "search", "query": "interest_score", "mode": "text", "limit": 5},
        )
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["op"], "search")

    def test_behavior_query_filters_and_orders_newest_first(self) -> None:
        first = self.start("agent-one")
        second = self.start("agent-two")
        self.bridge.tool(first["session_id"], "capabilities", {})
        self.bridge.tool(second["session_id"], "capabilities", {})

        first_rows = self.bridge.behavior(session_id=first["session_id"])
        self.assertEqual(len(first_rows), 1)
        self.assertEqual(first_rows[0]["session_id"], first["session_id"])

        all_rows = self.bridge.behavior(project_id=self.project.project_id)
        self.assertEqual(len(all_rows), 2)
        self.assertEqual(all_rows[0]["session_id"], second["session_id"])
        self.assertGreater(all_rows[0]["behavior_id"], all_rows[1]["behavior_id"])

    def test_secrets_are_redacted_and_missing_session_raises(self) -> None:
        session = self.start()
        self.bridge.tool(
            session["session_id"],
            "capabilities",
            {"api_key": "plain-text-key", "nested": {"password": "hunter2"}, "safe": "value"},
        )
        row = self.bridge.behavior(session_id=session["session_id"])[0]
        self.assertEqual(row["arguments"]["api_key"], "[REDACTED]")
        self.assertEqual(row["arguments"]["nested"]["password"], "[REDACTED]")
        self.assertEqual(row["arguments"]["safe"], "value")

        with self.assertRaises(KeyError):
            self.bridge.tool("AS-does-not-exist", "capabilities", {})


class AgentBridgeApiTests(BridgeTestCase):
    def setUp(self) -> None:
        super().setUp()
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
        super().tearDown()

    def request(self, method: str, path: str, body: object | None = None):
        payload = None
        headers: dict[str, str] = {}
        if body is not None:
            payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"
        self.connection.request(method, path, payload, headers)
        response = self.connection.getresponse()
        raw = response.read()
        return response.status, json.loads(raw.decode("utf-8"))

    def ok(self, method: str, path: str, body: object | None = None):
        status, payload = self.request(method, path, body)
        self.assertEqual(status, 200, payload)
        self.assertTrue(payload["ok"], payload)
        return payload["data"]

    def test_session_tool_and_behavior_endpoints(self) -> None:
        session = self.ok(
            "POST",
            "/api/agent/session",
            {
                "agent": "http-agent",
                "project_id": self.project.project_id,
                "policy_mode": "direct_allowed",
                "metadata": {"transport": "http"},
            },
        )
        self.assertEqual(session["policy_mode"], "direct_allowed")
        self.assertEqual(session["metadata"], {"transport": "http"})

        context = self.ok(
            "POST",
            "/api/agent/tool",
            {
                "session_id": session["session_id"],
                "action": "context",
                "arguments": {"task": "interest_score", "max_items": 3},
            },
        )
        self.assertTrue(context["items"])

        command = self.ok(
            "POST",
            "/api/agent/tool",
            {
                "session_id": session["session_id"],
                "action": "command",
                "arguments": {
                    "actor": "alice",
                    "operation": "create_goal",
                    "parameters": {"title": "HTTP goal", "description": "from http"},
                    "reason": "http bridge test",
                    "project_id": self.project.project_id,
                },
            },
        )
        self.assertTrue(command["ok"])
        self.assertTrue(command["command_id"])

        behavior = self.ok(
            "GET", f"/api/agent/behavior?session_id={session['session_id']}&limit=10"
        )["behavior"]
        self.assertEqual(len(behavior), 2)
        self.assertEqual(behavior[0]["action"], "command")
        self.assertEqual(behavior[0]["workspace_command_id"], command["command_id"])
        self.assertEqual(behavior[1]["action"], "context")

    def test_bridge_session_missing_and_unsupported_action_http_errors(self) -> None:
        status, payload = self.request(
            "POST", "/api/agent/tool", {"session_id": "AS-missing", "action": "capabilities"}
        )
        self.assertEqual(status, 404, payload)
        self.assertFalse(payload["ok"])

        session = self.ok("POST", "/api/agent/session", {"agent": "http-agent"})
        status, payload = self.request(
            "POST",
            "/api/agent/tool",
            {"session_id": session["session_id"], "action": "drop_database", "arguments": {}},
        )
        self.assertEqual(status, 400, payload)
        self.assertFalse(payload["ok"])
        self.assertIn("unsupported action", payload["error"])
        self.assertFalse(payload["data"]["ok"])

        behavior = self.ok(
            "GET", f"/api/agent/behavior?session_id={session['session_id']}"
        )["behavior"]
        self.assertEqual(behavior[0]["status"], "rejected")

    def test_capabilities_advertises_agent_bridge(self) -> None:
        data = self.ok("GET", "/api/agent/capabilities")
        for endpoint in (
            "POST /api/agent/session",
            "POST /api/agent/tool",
            "GET /api/agent/behavior",
        ):
            self.assertIn(endpoint, data["endpoints"])
        self.assertEqual(tuple(data["policy_modes"]), POLICY_MODES)
        self.assertEqual(tuple(data["agent_bridge"]["policy_modes"]), POLICY_MODES)
        self.assertIn("context", data["agent_bridge"]["actions"])

    def test_policy_modes_are_hard_enforced_for_direct_actions(self) -> None:
        workspace_only = self.start("agent-only", "workspace_only")
        with self.assertRaises(PermissionError):
            self.bridge.tool(workspace_only["session_id"], "read_file", {"path": "app.py"})

        workspace_first = self.start("agent-first", "workspace_first")
        with self.assertRaises(PermissionError):
            self.bridge.tool(workspace_first["session_id"], "read_file", {"path": "app.py"})
        fallback = self.bridge.tool(
            workspace_first["session_id"],
            "read_file",
            {"path": "app.py", "workspace_unavailable": True},
        )
        self.assertFalse(fallback["ok"])
        self.assertIn("unsupported action", fallback["error"])

        direct_allowed = self.start("agent-direct", "direct_allowed")
        direct_result = self.bridge.tool(
            direct_allowed["session_id"], "read_file", {"path": "app.py"}
        )
        self.assertFalse(direct_result["ok"])
        self.assertIn("unsupported action", direct_result["error"])

        with self.assertRaises(PermissionError):
            self.bridge.tool(
                workspace_only["session_id"],
                "capabilities",
                {"policy_mode": "direct_allowed"},
            )

    def test_behavior_endpoint_validates_limit(self) -> None:
        status, payload = self.request("GET", "/api/agent/behavior?limit=abc")
        self.assertEqual(status, 400, payload)
        self.assertFalse(payload["ok"])


if __name__ == "__main__":
    unittest.main()