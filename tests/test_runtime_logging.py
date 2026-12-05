"""Tests for structured runtime logging and its read-only API."""

from __future__ import annotations

from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
from threading import Thread
import unittest

from CORE.common.logging import (
    configure_logging,
    log_event,
    log_path,
    read_recent_events,
    reset_logging,
)
from DASHBOARD.backend.server import make_handler


class RuntimeLoggingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.logs_dir = self.root / "LOGS"
        reset_logging()
        configure_logging(self.logs_dir, force=True)

    def tearDown(self) -> None:
        reset_logging()
        self.temp.cleanup()

    def test_jsonl_event_is_written_and_sensitive_fields_are_redacted(self) -> None:
        log_event("test_component", "sample_event", project_id="P-1", token="secret-token", count=2)

        path = log_path(self.logs_dir)
        self.assertTrue(path.is_file())
        payload = json.loads(path.read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual(payload["level"], "INFO")
        self.assertEqual(payload["component"], "test_component")
        self.assertEqual(payload["event"], "sample_event")
        self.assertEqual(payload["fields"]["project_id"], "P-1")
        self.assertEqual(payload["fields"]["token"], "***")
        self.assertEqual(payload["fields"]["count"], 2)

    def test_recent_events_support_level_and_component_filters(self) -> None:
        log_event("http", "first", status=200)
        log_event("kernel", "second", command_id="CMD-1")
        log_event("http", "third", status=500, level=40)

        http_events = read_recent_events(self.logs_dir, limit=10, component="http")
        self.assertEqual([item["event"] for item in http_events], ["third", "first"])
        error_events = read_recent_events(self.logs_dir, limit=10, level="ERROR")
        self.assertEqual([item["event"] for item in error_events], ["third"])

    def test_system_logs_api_returns_runtime_events(self) -> None:
        database_path = self.root / "index.sqlite3"
        server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.root, database_path))
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        connection = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
        try:
            log_event("api_test", "visible_event", project_id="P-1")
            connection.request("GET", "/api/system/logs?limit=20&component=api_test")
            response = connection.getresponse()
            payload = json.loads(response.read().decode("utf-8"))
            self.assertEqual(response.status, 200, payload)
            self.assertTrue(payload["ok"], payload)
            logs = payload["data"]["logs"]
            self.assertTrue(any(item["event"] == "visible_event" for item in logs))
            self.assertTrue(all(item["component"] == "api_test" for item in logs))

            connection.request("GET", "/api/system/status")
            status_response = connection.getresponse()
            status_response.read()
            self.assertEqual(status_response.status, 200)

            connection.request("GET", "/api/system/logs?limit=20&component=http")
            http_response = connection.getresponse()
            http_payload = json.loads(http_response.read().decode("utf-8"))
            self.assertEqual(http_response.status, 200, http_payload)
            http_logs = http_payload["data"]["logs"]
            self.assertTrue(
                any(item.get("event") == "request" and item.get("fields", {}).get("path") == "/api/system/status" for item in http_logs)
            )
        finally:
            connection.close()
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
