"""实验系统 HTTP API 契约与 GUI 静态资源测试。"""

from __future__ import annotations

from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import shutil
import tempfile
from threading import Thread
import unittest

from DASHBOARD.backend.server import make_handler

from tests._experiment_fixtures import build_target_project, reference_plan, task_prompt


ROOT = Path(__file__).resolve().parents[1]

CONFIG_TEMPLATE = """[workspace]
name = "experiment-test"
phase = 10

[paths]
projects = "PROJECTS"
logs = "LOGS"
tasks = "TASKS"
index_database = "index.sqlite3"

[runtime]
allow_direct_filesystem_access = false
gateway_required = true
"""


class ExperimentApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "config").mkdir()
        (self.root / "config" / "system.toml").write_text(CONFIG_TEMPLATE, encoding="utf-8")
        build_target_project(self.root / "target")
        frontend = self.root / "DASHBOARD" / "frontend"
        frontend.mkdir(parents=True)
        for name in ("index.html", "styles.css", "app.js"):
            shutil.copy2(ROOT / "DASHBOARD" / "frontend" / name, frontend / name)

        self.database_path = self.root / "index.sqlite3"
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.root, self.database_path))
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=120)

    def tearDown(self) -> None:
        self.connection.close()
        self.server.shutdown()
        self.server.server_close()
        self.temp.cleanup()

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
        self.assertTrue(payload.get("ok"), payload)
        return payload["data"]

    def create_experiment(self, experiment_id: str = "EXP-API") -> dict:
        return self.ok("POST", "/api/console/experiments", {
            "experiment_id": experiment_id,
            "name": "api 实验",
            "description": "HTTP 契约测试",
            "repository": "target",
            "model": "reference-replay-agent",
            "model_parameters": {"temperature": 0},
            "repeat_count": 1,
            "seed": 11,
        })

    def create_task(self, experiment_id: str = "EXP-API") -> dict:
        return self.ok("POST", f"/api/console/experiments/{experiment_id}/tasks", {
            "task_id": "T001",
            "title": "修复 clamp",
            "prompt": task_prompt(),
            "acceptance_criteria": "python -m unittest discover -s tests 通过",
            "category": "bugfix",
            "difficulty": "easy",
            "reference_plan": reference_plan(),
        })

    # ------------------------------------------------------------------
    def test_defaults_and_empty_experiment_list(self) -> None:
        data = self.ok("GET", "/api/console/experiments")
        self.assertEqual(data["experiments"], [])
        defaults = data["defaults"]
        self.assertEqual(defaults["default_model"], "reference-replay-agent")
        self.assertEqual(defaults["workspace_modes"], ["off", "on", "both"])
        self.assertEqual(defaults["debug_modes"], ["on", "off"])
        self.assertTrue(defaults["reference_fixture"])
        self.assertTrue(defaults["todo"])
        self.assertEqual(data["summary"]["experiment_count"], 0)
        self.assertTrue(data["summary"]["cache_path"].endswith("experiments.sqlite3"))

    def test_debug_cache_is_separate_from_index_database(self) -> None:
        data = self.ok("GET", "/api/console/experiments")
        self.assertNotEqual(data["summary"]["cache_path"], data["summary"]["index_database"])
        self.assertTrue((self.root / "experiments.sqlite3").exists())

    def test_full_experiment_flow(self) -> None:
        experiment = self.create_experiment()
        self.assertEqual(experiment["experiment_id"], "EXP-API")
        self.assertEqual(experiment["status"], "draft")
        self.assertEqual(experiment["counts"]["tasks"], 0)

        task = self.create_task()
        self.assertEqual(task["task_id"], "T001")
        self.assertTrue(task["has_reference_plan"])
        self.assertEqual(len(task["prompt_hash"]), 64)

        summary = self.ok("POST", "/api/console/experiments/EXP-API/run", {
            "workspace_mode": "both", "debug_mode": "on", "repeat_count": 2, "seed": 3,
        })
        self.assertEqual(summary["run_count"], 4)
        self.assertEqual(summary["executor"], "reference-replay-agent")
        self.assertEqual(summary["analysis"]["pair_count"], 2)

        detail = self.ok("GET", "/api/console/experiments/EXP-API")
        self.assertEqual(detail["status"], "completed")
        self.assertEqual(detail["counts"], {
            "tasks": 1, "runs": 4, "trace_events": detail["counts"]["trace_events"], "analyses": 1,
        })
        self.assertGreater(detail["counts"]["trace_events"], 0)
        self.assertIsNotNone(detail["latest_analysis"])

        analysis = self.ok("GET", "/api/console/experiments/EXP-API/analysis")
        self.assertEqual(analysis["pair_count"], 2)
        self.assertIn("metrics", analysis["layer1"])
        self.assertIn("total_tokens", analysis["layer1"]["metrics"])
        self.assertTrue(analysis["layer1"]["derived"])
        self.assertIn("chain", analysis["layer2"])
        self.assertTrue(analysis["trace_fingerprint"])
        self.assertIn(analysis["verdict"], {
            "cost_reduction", "no_significant_change", "cost_regression",
            "efficiency_gain_with_success_regression",
        })

        comparison = self.ok("GET", "/api/console/experiments/EXP-API/tasks")
        self.assertEqual(len(comparison["tasks"]), 1)
        self.assertEqual(comparison["tasks"][0]["task_id"], "T001")
        self.assertEqual(comparison["tasks"][0]["pair_count"], 2)
        self.assertEqual(len(comparison["task_cards"]), 1)

        runs = self.ok("GET", "/api/console/experiments/EXP-API/runs")["runs"]
        self.assertEqual(len(runs), 4)
        baseline = [run for run in runs if run["condition"] == "baseline"]
        workspace = [run for run in runs if run["condition"] == "workspace"]
        self.assertEqual(len(baseline), 2)
        self.assertEqual(len(workspace), 2)
        for run in runs:
            self.assertTrue(run["success"], run["failure_reason"])
            self.assertEqual(run["test_result"], "passed")
            self.assertEqual(run["changed_files"], ["src/app.py"])
        self.assertIn("workspace_context", workspace[0]["workspace_config"]["tools"])
        self.assertNotIn("workspace_context", baseline[0]["workspace_config"]["tools"])

        run_detail = self.ok("GET", f"/api/console/experiments/EXP-API/runs/{workspace[0]['run_id']}")
        self.assertEqual(run_detail["condition"], "workspace")
        self.assertEqual(run_detail["prompt_hash"], task["prompt_hash"])

        trace = self.ok(
            "GET", f"/api/console/experiments/EXP-API/runs/{workspace[0]['run_id']}/trace"
        )
        self.assertGreater(trace["event_count"], 0)
        event_types = [event["event_type"] for event in trace["events"]]
        self.assertEqual(event_types[0], "RunStarted")
        self.assertEqual(event_types[-1], "RunFinished")
        self.assertIn("ContextRequested", event_types)
        for event in trace["events"]:
            for key in ("event_id", "run_id", "timestamp", "event_type", "source", "payload"):
                self.assertIn(key, event)

        limited = self.ok(
            "GET",
            f"/api/console/experiments/EXP-API/runs/{workspace[0]['run_id']}/trace?limit=3",
        )
        self.assertEqual(limited["event_count"], 3)

        task_detail = self.ok("GET", "/api/console/experiments/EXP-API/tasks/T001")
        self.assertEqual(task_detail["task"]["prompt"], task_prompt())
        self.assertEqual(len(task_detail["runs"]), 4)
        self.assertEqual(len(task_detail["prompt_hashes"]), 1)
        self.assertIsNotNone(task_detail["comparison"])

        reproducibility = self.ok("GET", "/api/console/experiments/EXP-API/reproducibility")
        self.assertTrue(reproducibility["verified"], reproducibility["checks"])

        exported = self.ok("GET", "/api/console/experiments/EXP-API/export")
        self.assertEqual(len(exported["runs"]), 4)
        self.assertTrue(exported["trace_events"])
        self.assertTrue(exported["trace_fingerprint"])

        analyses = self.ok("GET", "/api/console/experiments/EXP-API/analyses")["analyses"]
        self.assertEqual(len(analyses), 1)

        removed = self.ok("POST", "/api/console/experiments/EXP-API/delete", {})
        self.assertEqual(removed["deleted"]["runs"], 4)
        self.assertEqual(self.ok("GET", "/api/console/experiments")["experiments"], [])
        self.assertFalse((self.root / "target" / "src" / "app.py").read_text(
            encoding="utf-8"
        ).endswith("min(value, LIMIT)\n"))

    def test_single_condition_and_debug_off(self) -> None:
        self.create_experiment("EXP-OFF")
        self.create_task("EXP-OFF")
        self.ok("POST", "/api/console/experiments/EXP-OFF/run", {
            "workspace_mode": "off", "debug_mode": "off", "repeat_count": 1,
        })
        detail = self.ok("GET", "/api/console/experiments/EXP-OFF")
        runs = self.ok("GET", "/api/console/experiments/EXP-OFF/runs")["runs"]
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0]["condition"], "baseline")
        self.assertTrue(runs[0]["success"], runs[0]["failure_reason"])
        self.assertFalse(runs[0]["debug_config"]["enabled"])
        trace = self.ok("GET", f"/api/console/experiments/EXP-OFF/runs/{runs[0]['run_id']}/trace")
        self.assertEqual(trace["event_count"], 0)
        self.assertFalse(trace["debug_enabled"])
        self.assertEqual(detail["latest_analysis"]["status"], "insufficient_data")
        self.assertEqual(
            detail["latest_analysis"]["verdict"], "insufficient_data"
        )

    def test_workspace_on_only(self) -> None:
        self.create_experiment("EXP-ON")
        self.create_task("EXP-ON")
        summary = self.ok("POST", "/api/console/experiments/EXP-ON/run", {
            "workspace_mode": "on", "debug_mode": "on", "repeat_count": 1,
        })
        self.assertEqual(summary["conditions"], ["workspace"])
        runs = self.ok("GET", "/api/console/experiments/EXP-ON/runs")["runs"]
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0]["condition"], "workspace")
        self.assertTrue(runs[0]["success"])

    def test_validation_and_error_statuses(self) -> None:
        status, payload = self.request("POST", "/api/console/experiments", {"name": ""})
        self.assertEqual(status, 400)
        self.assertFalse(payload["ok"])

        self.create_experiment("EXP-DUP")
        status, payload = self.request("POST", "/api/console/experiments", {
            "experiment_id": "EXP-DUP", "name": "duplicate",
        })
        self.assertEqual(status, 400)
        self.assertIn("已存在", payload["error"])

        status, payload = self.request("GET", "/api/console/experiments/EXP-404")
        self.assertEqual(status, 404)

        self.create_task("EXP-DUP")
        status, payload = self.request("POST", "/api/console/experiments/EXP-DUP/run", {
            "workspace_mode": "sometimes",
        })
        self.assertEqual(status, 400)
        self.assertIn("workspace_mode", payload["error"])

        status, payload = self.request("POST", "/api/console/experiments/EXP-DUP/run", {
            "workspace_mode": "off", "debug_mode": "maybe",
        })
        self.assertEqual(status, 400)
        self.assertIn("debug_mode", payload["error"])

        status, payload = self.request("POST", "/api/console/experiments/EXP-DUP/run", {
            "workspace_mode": "off", "repeat_count": 0,
        })
        self.assertEqual(status, 400)

        status, payload = self.request("GET", "/api/console/experiments/EXP-DUP/nope")
        self.assertEqual(status, 404)

        status, payload = self.request("POST", "/api/console/experiments/EXP-DUP/tasks", {
            "title": "no prompt",
        })
        self.assertEqual(status, 400)

    def test_experiment_without_task_cannot_run(self) -> None:
        self.create_experiment("EXP-NOTASK")
        status, payload = self.request("POST", "/api/console/experiments/EXP-NOTASK/run", {
            "workspace_mode": "off",
        })
        self.assertEqual(status, 400)
        self.assertIn("Task Card", payload["error"])

    def test_reanalyze_with_custom_parameters(self) -> None:
        self.create_experiment("EXP-RE")
        self.create_task("EXP-RE")
        self.ok("POST", "/api/console/experiments/EXP-RE/run", {
            "workspace_mode": "both", "debug_mode": "on", "repeat_count": 1,
        })
        analysis = self.ok("POST", "/api/console/experiments/EXP-RE/analyze", {
            "resamples": 500, "confidence": 0.9, "statistic": "median",
        })
        self.assertEqual(analysis["resamples"], 500)
        self.assertEqual(analysis["confidence_level"], 0.9)
        self.assertEqual(analysis["layer1"]["statistic"], "median")
        stored = self.ok("GET", "/api/console/experiments/EXP-RE/analyses")["analyses"]
        self.assertEqual(len(stored), 2)  # 自动分析 + 手动重分析，历史只追加

    def test_trace_route_ignores_other_experiment_prefix(self) -> None:
        self.create_experiment("EXP-A")
        self.create_task("EXP-A")
        self.ok("POST", "/api/console/experiments/EXP-A/run", {
            "workspace_mode": "off", "debug_mode": "on", "repeat_count": 1,
        })
        run_id = self.ok("GET", "/api/console/experiments/EXP-A/runs")["runs"][0]["run_id"]
        trace = self.ok("GET", f"/api/console/experiments/EXP-OTHER/runs/{run_id}/trace")
        self.assertGreater(trace["event_count"], 0)

    def test_static_assets_expose_experiments_page(self) -> None:
        self.connection.request("GET", "/")
        response = self.connection.getresponse()
        html = response.read().decode("utf-8")
        self.assertEqual(response.status, 200)
        self.assertIn('id="page-experiments"', html)
        self.assertIn('data-page="experiments"', html)
        self.assertIn('data-experiment-tab="run"', html)
        self.assertIn('data-action="set-workspace-mode"', html)
        self.assertIn('data-mode="off"', html)
        self.assertIn('data-mode="on"', html)
        self.assertIn('data-action="set-debug-mode"', html)
        self.assertIn('id="taskPrompt"', html)
        self.assertIn('id="taskTraceCompareArea"', html)
        self.assertIn('id="activeExperimentSelect"', html)

        self.connection.request("GET", "/app.js")
        response = self.connection.getresponse()
        script = response.read().decode("utf-8")
        self.assertIn("async function runExperiment", script)
        self.assertIn("function renderRunTimeline", script)
        self.assertIn("function timelineHtml", script)
        self.assertIn("async function compareTaskTraces", script)
        self.assertIn("compare-task-traces", script)
        self.assertIn("/api/console/experiments", script)

        self.connection.request("GET", "/styles.css")
        response = self.connection.getresponse()
        styles = response.read().decode("utf-8")
        self.assertIn(".segmented", styles)
        self.assertIn(".trace-compare", styles)

    def test_index_database_has_no_experiment_tables(self) -> None:
        """Debug 数据必须与正式工程状态分离。"""

        self.create_experiment("EXP-SEP")
        self.create_task("EXP-SEP")
        self.ok("POST", "/api/console/experiments/EXP-SEP/run", {
            "workspace_mode": "off", "debug_mode": "on", "repeat_count": 1,
        })
        import sqlite3

        connection = sqlite3.connect(self.database_path)
        try:
            tables = {
                row[0] for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
        finally:
            connection.close()
        for forbidden in ("experiments", "tasks", "runs", "trace_events", "analysis_results"):
            self.assertNotIn(forbidden, tables)
        self.assertIn("files", tables)
        self.assertIn("semantic_goals", tables)


if __name__ == "__main__":
    unittest.main()
