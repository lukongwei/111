"""任务级会话与工作集：独立预算、用量归属、同一段内容只下发一次。"""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from CORE.gateway import ContextGateway
from CORE.gateway import service as gateway_service
from CORE.index import IndexDatabase, IndexService
from CORE.protocol import ContextBudget, GatewayRequest


class TaskSessionTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "project"
        self.root.mkdir()
        self.file = self.root / "a.py"
        self.file.write_text("\n".join(f"line-{i:02d}" for i in range(1, 21)) + "\n", encoding="utf-8")
        self.database = IndexDatabase(Path(self._tmp.name) / "index.sqlite3")
        self.index = IndexService(self.database)
        self.project = self.index.register_project("p", self.root)
        self.index.scan_project(self.project.project_id)
        self.index.index_code(self.project.project_id)
        self.file_id = self.database.connection.execute(
            "SELECT file_id FROM files WHERE project_id = ? AND current_path = 'a.py'",
            (self.project.project_id,),
        ).fetchone()["file_id"]
        self._original_budget = gateway_service.TASK_BUDGET

    def tearDown(self) -> None:
        gateway_service.TASK_BUDGET = self._original_budget
        try:
            self.database.close()
        finally:
            self._tmp.cleanup()

    def read(self, gateway, extra: dict | None = None) -> dict:
        payload = {"op": "read", "project_id": self.project.project_id, "id": self.file_id,
                   "agent": "test"}
        payload.update(extra or {})
        response = gateway.handle(GatewayRequest.from_dict(payload))
        self.assertTrue(response.ok, response.error)
        return response.data

    def test_same_task_gets_stub_second_time(self) -> None:
        gateway = ContextGateway(self.index)
        first = self.read(gateway, {"session": "run-01", "start_line": 1, "end_line": 5})
        self.assertIn("content", first)
        second = self.read(gateway, {"session": "run-01", "start_line": 1, "end_line": 5})
        self.assertEqual(second["kind"], "already_delivered")
        self.assertNotIn("content", second)
        self.assertEqual(second["range"], "1-5")
        self.assertEqual(second["delivered_at_seq"], 1)

    def test_different_tasks_are_isolated(self) -> None:
        first = self.read(ContextGateway(self.index), {"session": "run-a", "start_line": 1, "end_line": 5})
        second = self.read(ContextGateway(self.index), {"session": "run-b", "start_line": 1, "end_line": 5})
        self.assertIn("content", first)
        self.assertIn("content", second)

    def test_without_session_behaves_like_console(self) -> None:
        data = self.read(ContextGateway(self.index), {"start_line": 1, "end_line": 5})
        self.assertIn("content", data)
        self.assertNotEqual(data.get("kind"), "already_delivered")

    def test_content_change_is_delivered_again(self) -> None:
        gateway = ContextGateway(self.index)
        self.read(gateway, {"session": "run-01", "start_line": 1, "end_line": 5})
        self.file.write_text("\n".join(f"changed-{i:02d}" for i in range(1, 21)) + "\n", encoding="utf-8")
        self.index.scan_project(self.project.project_id)
        again = self.read(ContextGateway(self.index), {"session": "run-01", "start_line": 1, "end_line": 5})
        self.assertIn("content", again)
        self.assertIn("changed-01", again["content"])

    def test_task_session_has_its_own_budget(self) -> None:
        gateway_service.TASK_BUDGET = ContextBudget(
            max_total_tokens=10_000, max_files=10, max_read_operations=1,
            max_single_file_tokens=10_000, max_request_count=10,
        )
        gateway = ContextGateway(self.index)
        self.read(gateway, {"session": "tight", "start_line": 1, "end_line": 2})
        with self.assertRaises(Exception):
            self.read(gateway, {"session": "tight", "start_line": 3, "end_line": 4})

    def test_task_usage_is_attributed_per_session(self) -> None:
        gateway = ContextGateway(self.index)
        self.read(gateway, {"session": "attr", "start_line": 1, "end_line": 2})
        rows = self.database.connection.execute(
            "SELECT session_id, read_count FROM gateway_usage WHERE session_id LIKE 'task:%'"
        ).fetchall()
        self.assertTrue(any(row["session_id"] == "task:attr" and row["read_count"] >= 1 for row in rows))


if __name__ == "__main__":
    unittest.main()
