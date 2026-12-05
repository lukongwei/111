"""Agent-facing HTTP API contract tests."""

from __future__ import annotations

from http.client import HTTPConnection
import json
from pathlib import Path
import tempfile
from threading import Thread
import unittest
from http.server import ThreadingHTTPServer

from CORE.index import IndexDatabase, IndexService
from DASHBOARD.backend.server import make_handler


ROOT = Path(__file__).resolve().parents[1]


class AgentApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temp.name)
        self.project_root = self.workspace / "project"
        self.project_root.mkdir()
        (self.project_root / "app.py").write_text(
            "def interest_score():\n    return 'interest score'\n",
            encoding="utf-8",
        )
        self.database_path = self.workspace / "index.sqlite3"
        with IndexDatabase(self.database_path) as database:
            index = IndexService(database)
            self.project = index.register_project("agent-project", self.project_root)
            index.scan_project(self.project.project_id)
            index.index_code(self.project.project_id)
        self.server = ThreadingHTTPServer(
            ("127.0.0.1", 0), make_handler(ROOT, self.database_path)
        )
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)

    def tearDown(self) -> None:
        self.connection.close()
        self.server.shutdown()
        self.server.server_close()
        self.temp.cleanup()

    def request(self, method: str, path: str, body: dict[str, object] | None = None):
        payload = json.dumps(body or {}, ensure_ascii=False).encode("utf-8")
        headers = {"Content-Type": "application/json; charset=utf-8"} if body is not None else {}
        self.connection.request(method, path, body=payload if body is not None else None, headers=headers)
        response = self.connection.getresponse()
        return response.status, json.loads(response.read().decode("utf-8"))

    def test_capabilities_endpoint(self) -> None:
        status, payload = self.request("GET", "/api/agent/capabilities")
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        self.assertIn("gateway_operations", payload["data"])
        self.assertIn("POST /api/agent/context", payload["data"]["endpoints"])

    def test_agent_context_returns_package(self) -> None:
        status, payload = self.request("POST", "/api/agent/context", {
            "project_id": self.project.project_id,
            "task": "interest score",
            "agent": "test-agent",
            "max_items": 5,
        })
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        package = payload["data"]
        self.assertEqual(package["project_id"], self.project.project_id)
        self.assertEqual(package["task"], "interest score")
        self.assertGreaterEqual(len(package["items"]), 1)
        self.assertGreater(package["total_tokens"], 0)
        for item in package["items"]:
            self.assertIn("score", item)
            self.assertIn("reason", item)
            self.assertIn("semantic", item)

    def test_agent_gateway_request_and_validation(self) -> None:
        status, payload = self.request("POST", "/api/agent/request", {
            "op": "search",
            "project_id": self.project.project_id,
            "agent": "test-agent",
            "query": "interest score",
            "mode": "text",
            "limit": 5,
        })
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        self.assertGreaterEqual(len(payload["data"]), 1)

        status, bad = self.request("POST", "/api/agent/request", {
            "op": "search",
            "project_id": self.project.project_id,
            "query": "x",
            "unknown_field": True,
        })
        self.assertEqual(status, 400)
        self.assertFalse(bad["ok"])
        self.assertIn("未知", bad["error"])

    def test_agent_context_rejects_missing_task(self) -> None:
        status, payload = self.request("POST", "/api/agent/context", {
            "project_id": self.project.project_id,
            "task": "",
        })
        self.assertEqual(status, 400)
        self.assertFalse(payload["ok"])

    def test_agent_map_returns_file_map_in_one_call(self) -> None:
        status, payload = self.request("POST", "/api/agent/map", {
            "project_id": self.project.project_id,
            "task": "interest score",
            "max_files": 4,
        })
        self.assertEqual(status, 200)
        data = payload["data"]
        self.assertEqual(data["project_id"], self.project.project_id)
        self.assertGreaterEqual(len(data["files"]), 1)
        first = data["files"][0]
        self.assertIn("path", first)
        self.assertIn("why", first)
        self.assertIn("symbols", first)
        self.assertIn("_budget", data)
        self.assertLessEqual(data["_budget"]["chars"], data["_budget"]["cap"] + 200)


if __name__ == "__main__":
    unittest.main()
