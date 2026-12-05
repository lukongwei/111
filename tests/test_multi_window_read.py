"""一次读取多段窗口（`windows`）的契约与预算行为。

背景：E2 实测「只读窗口」指导生效后，Agent 改成一段一段地取，步数 +32%。
这里补上"一次请求取多段"，并要求预算按总量记账、越界给出明确错误。
"""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from CORE.gateway import ContextGateway
from CORE.index import IndexDatabase, IndexService
from CORE.protocol import ContextBudget, GatewayRequest


class MultiWindowReadTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name) / "project"
        root.mkdir()
        self.content = "\n".join(f"line-{index:02d}" for index in range(1, 41))
        (root / "a.py").write_text(self.content + "\n", encoding="utf-8")
        (root / "b.py").write_text("x = 1\n", encoding="utf-8")
        self.database = IndexDatabase(Path(self._tmp.name) / "index.sqlite3")
        self.index = IndexService(self.database)
        self.project = self.index.register_project("p", root)
        self.index.scan_project(self.project.project_id)
        self.index.index_code(self.project.project_id)
        self.file_id = self.database.connection.execute(
            "SELECT file_id FROM files WHERE project_id = ? AND current_path = 'a.py'",
            (self.project.project_id,),
        ).fetchone()["file_id"]

    def tearDown(self) -> None:
        self.database.close()
        self._tmp.cleanup()

    def gateway(self, **budget) -> ContextGateway:
        return ContextGateway(self.index, budget=ContextBudget(**budget))

    def read(self, gateway: ContextGateway, request: dict) -> dict:
        payload = {"op": "read", "project_id": self.project.project_id, "agent": "test"}
        if "targets" not in request:
            payload["id"] = self.file_id
        payload.update(request)
        response = gateway.handle(GatewayRequest.from_dict(payload))
        self.assertTrue(response.ok, response.error)
        return response.data

    def test_windows_return_each_segment_separately(self) -> None:
        data = self.read(self.gateway(), {"windows": [
            {"start_line": 1, "end_line": 3},
            {"start_line": 20, "end_line": 22},
        ]})
        self.assertEqual(data["kind"], "lines")
        self.assertEqual(len(data["windows"]), 2)
        self.assertEqual(data["windows"][0]["content"].splitlines(),
                         ["line-01", "line-02", "line-03"])
        self.assertEqual(data["windows"][1]["content"].splitlines(),
                         ["line-20", "line-21", "line-22"])
        self.assertEqual(data["total_lines"], 40)

    def test_windows_charge_once_for_total_tokens(self) -> None:
        gateway = self.gateway()
        data = self.read(gateway, {"windows": [
            {"start_line": 1, "end_line": 10},
            {"start_line": 11, "end_line": 20},
        ]})
        total_chars = sum(len(window["content"]) for window in data["windows"])
        self.assertEqual(data["tokens"], max(1, (total_chars + 3) // 4))

    def test_windows_reject_out_of_range_and_bad_shapes(self) -> None:
        gateway = self.gateway()
        with self.assertRaises(Exception):
            self.read(gateway, {"windows": [{"start_line": 41, "end_line": 45}]})
        with self.assertRaises(ValueError):
            GatewayRequest.from_dict({"op": "read", "project_id": "P-1", "windows": []})
        with self.assertRaises(ValueError):
            GatewayRequest.from_dict({"op": "read", "project_id": "P-1",
                                      "windows": [{"start_line": 5, "end_line": 1}]})
        with self.assertRaises(ValueError):
            GatewayRequest.from_dict({"op": "read", "project_id": "P-1",
                                      "start_line": 1,
                                      "windows": [{"start_line": 1, "end_line": 2}]})
        with self.assertRaises(ValueError):
            GatewayRequest.from_dict({"op": "read", "project_id": "P-1",
                                      "windows": [{"start_line": 1, "end_line": 2, "x": 1}]})
        with self.assertRaises(ValueError):
            GatewayRequest.from_dict({"op": "read", "project_id": "P-1",
                                      "windows": [{"start_line": 1, "end_line": 2}] * 9})

    def test_windows_respect_total_budget(self) -> None:
        gateway = self.gateway(max_total_tokens=60, max_single_file_tokens=4000)
        with self.assertRaises(Exception):
            self.read(gateway, {"windows": [
                {"start_line": 1, "end_line": 40},
            ]})

    def test_targets_read_multiple_objects_in_one_request(self) -> None:
        other_id = self.database.connection.execute(
            "SELECT file_id FROM files WHERE project_id = ? AND current_path = 'b.py'",
            (self.project.project_id,),
        ).fetchone()["file_id"]
        data = self.read(self.gateway(), {"targets": [
            {"id": self.file_id, "start_line": 2, "end_line": 3},
            {"id": other_id},
        ]})
        self.assertEqual(data["kind"], "batch")
        self.assertEqual(len(data["items"]), 2)
        self.assertEqual(data["items"][0]["content"].splitlines(), ["line-02", "line-03"])
        self.assertEqual(data["items"][1]["content"].strip(), "x = 1")

    def test_targets_support_per_object_windows(self) -> None:
        data = self.read(self.gateway(), {"targets": [
            {"id": self.file_id, "windows": [
                {"start_line": 1, "end_line": 2},
                {"start_line": 30, "end_line": 31},
            ]},
        ]})
        windows = data["items"][0]["windows"]
        self.assertEqual(len(windows), 2)
        self.assertEqual(windows[1]["content"].splitlines(), ["line-30", "line-31"])

    def test_targets_reject_conflicts_and_bad_shapes(self) -> None:
        with self.assertRaises(ValueError):
            GatewayRequest.from_dict({"op": "read", "project_id": "P-1", "id": "F-1",
                                      "targets": [{"id": "F-2"}]})
        with self.assertRaises(ValueError):
            GatewayRequest.from_dict({"op": "read", "project_id": "P-1", "targets": []})
        with self.assertRaises(ValueError):
            GatewayRequest.from_dict({"op": "read", "project_id": "P-1", "targets": [{"start_line": 1}]})
        with self.assertRaises(ValueError):
            GatewayRequest.from_dict({"op": "read", "project_id": "P-1",
                                      "targets": [{"id": "F-1", "extra": 1}]})
        with self.assertRaises(ValueError):
            GatewayRequest.from_dict({"op": "read", "project_id": "P-1",
                                      "targets": [{"id": "F-1"}] * 9})


if __name__ == "__main__":
    unittest.main()
