"""HTTP contract tests for the Workspace Console JSON API."""

from __future__ import annotations

from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
from threading import Thread
import unittest

from CORE.index import IndexDatabase
from CORE.semantic import SemanticService
from DASHBOARD.backend.server import make_handler


class ConsoleApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.project_root = self.root / "tiny"
        self.project_root.mkdir()
        (self.project_root / "app.py").write_text(
            "def locate_context(task, limit=8):\n"
            '    """Return a minimal context for a task."""\n'
            "    return build_context(task, limit)\n"
            "\n"
            "\n"
            "def build_context(task, limit):\n"
            "    return [task, limit]\n",
            encoding="utf-8",
        )
        (self.project_root / "util.py").write_text("import math\n", encoding="utf-8")
        (self.project_root / "test_app.py").write_text(
            "from app import locate_context\n"
            "\n"
            "\n"
            "def test_locate_context():\n"
            "    return locate_context('x')\n",
            encoding="utf-8",
        )

        frontend = self.root / "DASHBOARD" / "frontend"
        frontend.mkdir(parents=True)
        (frontend / "index.html").write_text(
            "<!doctype html><html><head><title>console</title></head></html>", encoding="utf-8"
        )
        (frontend / "styles.css").write_text("body{font-family:sans-serif}", encoding="utf-8")
        (frontend / "app.js").write_text("console.log('console');", encoding="utf-8")

        self.database_path = self.root / "index.sqlite3"
        self.server = ThreadingHTTPServer(
            ("127.0.0.1", 0), make_handler(self.root, self.database_path)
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
    def request(self, method: str, path: str, body: object | None = None, raw_body: bytes | None = None):
        payload = raw_body
        headers: dict[str, str] = {}
        if body is not None:
            payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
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

    def register_and_index(self) -> str:
        data = self.ok("POST", "/api/console/projects", {
            "name": "tiny", "root_path": str(self.project_root),
        })
        project_id = data["project"]["project_id"]
        self.ok("POST", f"/api/console/projects/{project_id}/scan")
        self.ok("POST", f"/api/console/projects/{project_id}/code")
        return project_id

    def create_semantic_chain(self, project_id: str) -> dict[str, str]:
        goal = self.ok("POST", f"/api/console/projects/{project_id}/semantic/goals", {
            "title": "locate_context",
            "description": "Select the minimal context needed for a task",
            "provenance": "AI",
            "actor": "tester",
        })["object"]
        module = self.ok("POST", f"/api/console/projects/{project_id}/semantic/modules", {
            "name": "ContextIndex",
            "function": "Resolve semantic meaning to indexed files",
            "primary_goal_id": goal["goal_id"],
            "rationale": "meaning must reach the code browser",
            "trigger": "task needs context",
            "gap": "raw files are expensive",
            "response": "deterministic semantic lookup",
            "provenance": "AI",
            "actor": "tester",
        })["object"]
        files = self.ok("GET", f"/api/console/projects/{project_id}/files")["files"]
        app_file = next(item for item in files if item["current_path"] == "app.py")
        with IndexDatabase(self.database_path) as database:
            semantic = SemanticService(database)
            implementation = semantic.create_implementation(
                "file", app_file["file_id"], "locate_context implementation",
                project_id=project_id, created_by="tester",
            )
            semantic.relate(
                "module", module["module_id"], "realized_by", "implementation",
                implementation.object_id,
                "module meaning is realized in this file",
                "task needs context",
                "meaning is not visible in raw files",
                "indexed implementation",
                provenance="AI", created_by="tester",
            )
        return {
            "goal_id": goal["goal_id"],
            "module_id": module["module_id"],
            "file_id": app_file["file_id"],
            "implementation_id": implementation.object_id,
        }

    # ------------------------------------------------------------------
    # Tests
    # ------------------------------------------------------------------
    def test_pgmi_view_bundles_provenance_evidence_and_drift(self) -> None:
        project_id = self.register_and_index()
        chain = self.create_semantic_chain(project_id)
        data = self.ok("GET", f"/api/console/projects/{project_id}/pgmi")
        self.assertEqual(data["project_id"], project_id)
        self.assertEqual(len(data["modules"]), 1)
        module = data["modules"][0]
        self.assertEqual(module["module_id"], chain["module_id"])
        self.assertEqual(module["provenance"], "AI")
        self.assertEqual(module["goal_ids"], [chain["goal_id"]])
        self.assertIn("owner", module)
        self.assertIn("tags", module)
        self.assertIn("annotations", module)
        self.assertEqual(len(module["implementations"]), 1)
        evidence = module["implementations"][0]
        self.assertEqual(evidence["path"], "app.py")
        self.assertEqual(evidence["file_status"], "active")
        self.assertTrue(evidence["content_hash"])
        self.assertEqual(data["summary"]["unbound_implementations"], 0)
        self.assertEqual(data["summary"]["by_provenance"].get("AI"), 2)

    def test_project_scan_code_search_and_object_detail(self) -> None:
        project_id = self.register_and_index()

        projects = self.ok("GET", "/api/console/projects")["projects"]
        self.assertTrue(any(item["project_id"] == project_id for item in projects))

        status = self.ok("GET", f"/api/console/projects/{project_id}/status")
        self.assertEqual(status["status"]["index_status"], "completed")
        self.assertGreaterEqual(status["counts"]["files"], 3)
        self.assertGreaterEqual(status["counts"]["symbols"], 1)
        self.assertGreaterEqual(status["counts"]["relations"], 1)

        files = self.ok("GET", f"/api/console/projects/{project_id}/files")["files"]
        self.assertTrue(any(item["current_path"] == "app.py" for item in files))

        symbols = self.ok(
            "GET", f"/api/console/projects/{project_id}/symbols?query=locate_context"
        )["symbols"]
        self.assertTrue(any(item["name"] == "locate_context" for item in symbols))

        results = self.ok(
            "GET", f"/api/console/projects/{project_id}/search?query=locate_context&mode=text"
        )["results"]
        self.assertTrue(results)
        self.assertTrue(any(item["path"] == "app.py" for item in results))

        app_file = next(item for item in files if item["current_path"] == "app.py")
        detail = self.ok(
            "GET", f"/api/console/projects/{project_id}/objects/{app_file['file_id']}"
        )
        self.assertEqual(detail["object"]["kind"], "file")
        for field in ("size", "content_hash", "language", "status"):
            self.assertIn(field, detail["object"])
        self.assertIn("locate_context", detail["content"]["content"])
        self.assertIsNone(detail["semantic"])

    def test_semantic_goal_module_tag_annotation_and_composites(self) -> None:
        project_id = self.register_and_index()
        chain = self.create_semantic_chain(project_id)

        hits = self.ok(
            "GET", f"/api/console/projects/{project_id}/semantic/search?query=locate_context"
        )["results"]
        self.assertTrue(any(item["object_id"] == chain["goal_id"] for item in hits))

        objects = self.ok(
            "GET", f"/api/console/projects/{project_id}/semantic/objects?type=goal"
        )["objects"]
        self.assertTrue(any(item["object_id"] == chain["goal_id"] for item in objects))

        tag = self.ok("POST", f"/api/console/projects/{project_id}/semantic/tags", {
            "object_type": "module",
            "object_id": chain["module_id"],
            "tag": "core",
            "rationale": "critical path",
            "provenance": "AI",
            "actor": "tester",
        })["tag"]
        self.assertEqual(tag["tag"], "core")
        self.assertEqual(tag["actor"], "tester")

        updated_tag = self.ok(
            "PUT", f"/api/console/projects/{project_id}/semantic/tags/{tag['tag_id']}", {
                "tag": "core-v2",
                "rationale": "rename after review",
                "provenance": "Human",
                "actor": "human",
            }
        )["tag"]
        self.assertEqual(updated_tag["tag"], "core-v2")
        tags = self.ok(
            "GET",
            f"/api/console/projects/{project_id}/semantic/tags"
            f"?object_type=module&object_id={chain['module_id']}",
        )["tags"]
        self.assertTrue(any(item["tag"] == "core-v2" for item in tags))

        annotation = self.ok(
            "POST", f"/api/console/projects/{project_id}/semantic/annotations", {
                "object_type": "module",
                "object_id": chain["module_id"],
                "meaning": "indexed meaning",
                "engineering_problem": "information is hard to locate",
                "engineering_goal": "make information locatable",
                "mathematical_problem": "minimize context cost",
                "origin_type": "Manual",
                "trigger": "task needs context",
                "gap": "raw files are expensive",
                "response": "deterministic semantic lookup",
                "provenance": "AI",
                "actor": "tester",
            }
        )
        self.assertIsNotNone(annotation["annotation"])
        self.assertEqual(annotation["annotation"]["actor"], "tester")
        annotation_id = annotation["annotation_id"]
        updated_annotation = self.ok(
            "PUT",
            f"/api/console/projects/{project_id}/semantic/annotations/{annotation_id}", {
                "meaning": "updated meaning",
                "rationale": "refine after review",
                "provenance": "AI",
                "actor": "tester",
            },
        )["annotation"]
        self.assertEqual(updated_annotation["meaning"], "updated meaning")

        meaning = self.ok(
            "GET", f"/api/console/projects/{project_id}/semantic/modules/{chain['module_id']}/meaning"
        )
        self.assertEqual(meaning["module"]["module_id"], chain["module_id"])
        self.assertIn("problem_chain", meaning)

        goal_modules = self.ok(
            "GET", f"/api/console/projects/{project_id}/semantic/goals/{chain['goal_id']}/modules"
        )
        self.assertTrue(any(item["module_id"] == chain["module_id"] for item in goal_modules["modules"]))

        relations = self.ok(
            "GET",
            f"/api/console/projects/{project_id}/semantic/relations"
            f"?object_type=module&object_id={chain['module_id']}",
        )["relations"]
        self.assertTrue(relations)
        history = self.ok(
            "GET",
            f"/api/console/projects/{project_id}/semantic/history"
            f"?object_type=goal&object_id={chain['goal_id']}",
        )["history"]
        self.assertTrue(history)
        drift = self.ok("GET", f"/api/console/projects/{project_id}/semantic/drift")["drift"]
        self.assertEqual(drift, [])

        problem = self.ok("POST", f"/api/console/projects/{project_id}/semantic/problems", {
            "title": "locate_context_problem",
            "definition": "Selecting context is expensive",
            "formalization": "minimize tokens",
            "constraints": "must stay deterministic",
            "human": "Human",
        })["object"]
        self.ok("POST", f"/api/console/projects/{project_id}/semantic/relations", {
            "source_type": "problem",
            "source_id": problem["problem_id"],
            "relation_type": "derives",
            "target_type": "goal",
            "target_id": chain["goal_id"],
            "rationale": "the goal addresses the problem",
            "trigger": "context selection is expensive",
            "gap": "no explicit goal",
            "response": "record a goal",
            "provenance": "AI",
            "actor": "tester",
        })
        problem_chain = self.ok(
            "GET",
            f"/api/console/projects/{project_id}/semantic/problems/{problem['problem_id']}/chain",
        )
        for key in ("problem", "goals", "modules", "implementations"):
            self.assertIn(key, problem_chain)
        module_chain = self.ok(
            "GET",
            f"/api/console/projects/{project_id}/semantic/modules/{chain['module_id']}/problem-chain",
        )
        for key in ("module", "primary_goal", "goals", "problems", "implementations"):
            self.assertIn(key, module_chain)
        self.assertTrue(problem_chain["goals"])

    def test_context_build_includes_semantic_expansion(self) -> None:
        project_id = self.register_and_index()
        chain = self.create_semantic_chain(project_id)

        data = self.ok("POST", f"/api/console/projects/{project_id}/context", {
            "task": "locate_context",
            "max_items": 5,
        })
        self.assertEqual(data["project_id"], project_id)
        self.assertEqual(data["task"], "locate_context")
        self.assertTrue(data["items"])
        for item in data["items"]:
            self.assertIn("semantic", item)
        self.assertTrue(
            any(item.get("semantic") for item in data["items"]),
            "context build must surface semantic expansion",
        )
        self.assertGreaterEqual(data["total_tokens"], 0)

        detail = self.ok(
            "GET", f"/api/console/projects/{project_id}/objects/{chain['file_id']}"
        )
        self.assertIsNotNone(detail["semantic"])
        self.assertTrue(detail["semantic"]["implementations"])

    def test_module_proposals_endpoint_returns_read_only_plan(self) -> None:
        project_id = self.register_and_index()

        data = self.ok(
            "GET",
            f"/api/console/projects/{project_id}/module-proposals?max_files=2&max_lines=2000",
        )

        self.assertTrue(data["read_only"])
        self.assertEqual(data["project_id"], project_id)
        self.assertGreaterEqual(data["summary"]["node_count"], 2)
        self.assertGreaterEqual(data["summary"]["module_count"], 1)
        for module in data["modules"]:
            self.assertIn("suggested_name", module)
            self.assertIn("rationale", module)
            self.assertIn("files", module)

    def test_project_uml_view_models_are_chinese_and_path_aware(self) -> None:
        project_id = self.register_and_index()
        self.create_semantic_chain(project_id)

        data = self.ok("GET", f"/api/console/projects/{project_id}/uml?max_nodes=12")
        self.assertEqual(data["project"]["project_id"], project_id)
        self.assertEqual(len(data["diagrams"]), 4)
        self.assertTrue(data["purpose"])
        self.assertTrue(data["reading_guide"])
        by_id = {diagram["id"]: diagram for diagram in data["diagrams"]}
        for diagram in data["diagrams"]:
            self.assertTrue(diagram["title"])
            self.assertTrue(diagram["purpose"])
            self.assertTrue(diagram["math_hint"])
            for node in diagram["nodes"]:
                self.assertTrue(node["purpose"])
                self.assertIn("kind_label", node)
                self.assertIsInstance(node["paths"], list)

        semantic = by_id["semantic"]
        self.assertTrue(any(node["kind"] == "module" for node in semantic["nodes"]))
        self.assertTrue(any(node["kind"] == "implementation" for node in semantic["nodes"]))
        self.assertTrue(any("app.py" in path for node in semantic["nodes"] for path in node["paths"]))

        files = by_id["files"]
        self.assertTrue(files["nodes"])
        self.assertTrue(any(node["paths"] for node in files["nodes"]))
        self.assertTrue(any(edge["relation_label"] for edge in files["edges"]))

    def test_module_task_api_closes_context_evidence_checkpoint_loop(self) -> None:
        project_id = self.register_and_index()
        chain = self.create_semantic_chain(project_id)

        started = self.ok(
            "POST",
            f"/api/console/projects/{project_id}/modules/{chain['module_id']}/tasks",
            {
                "actor": "workflow-tester",
                "task_text": "检查这个模块并保持现有行为",
                "max_items": 4,
            },
        )["task"]
        task_id = started["task_id"]
        self.assertEqual(started["status"], "open")
        self.assertTrue(started["context"]["items"])
        self.assertTrue(started["semantic_hash_before"])

        detail = self.ok("GET", f"/api/console/module-tasks/{task_id}")["task"]
        self.assertEqual(detail["task_id"], task_id)

        evidence = self.ok(
            "POST",
            f"/api/console/module-tasks/{task_id}/evidence",
            {
                "evidence_type": "inspection",
                "test_result": "not_run",
                "payload": {"note": "no code change"},
            },
        )["evidence"]
        self.assertEqual(evidence["evidence_type"], "inspection")

        checkpoint = self.ok(
            "POST",
            f"/api/console/module-tasks/{task_id}/complete",
            {"actor": "workflow-tester", "evidence_summary": "no code change"},
        )["checkpoint"]
        self.assertFalse(checkpoint["drift_detected"])
        self.assertEqual(checkpoint["status"], "accepted")

        decided = self.ok(
            "POST",
            f"/api/console/module-checkpoints/{checkpoint['checkpoint_id']}/decision",
            {
                "actor": "reviewer",
                "decision": "accepted",
                "reason": "review complete",
            },
        )["checkpoint"]
        self.assertEqual(decided["decision"], "accepted")

        checkpoints = self.ok(
            "GET", f"/api/console/projects/{project_id}/module-checkpoints?limit=10"
        )["checkpoints"]
        self.assertTrue(any(item["checkpoint_id"] == checkpoint["checkpoint_id"] for item in checkpoints))

    def test_system_endpoints_and_static_assets(self) -> None:
        project_id = self.register_and_index()

        overview = self.ok("GET", "/api/system/overview")
        self.assertEqual(overview["projects"], 1)
        self.assertGreaterEqual(overview["files"]["active"], 3)
        for key in ("database", "symbols", "relations", "semantic", "audit", "scans", "gateway"):
            self.assertIn(key, overview)

        health = self.ok("GET", "/api/system/health")
        self.assertIn("issues", health)
        self.assertIn("counts", health)

        self.ok(
            "GET", f"/api/console/projects/{project_id}/search?query=locate_context&mode=text"
        )
        audit = self.ok("GET", "/api/system/audit?limit=5")
        for key in ("operations", "tokens", "decisions", "changes"):
            self.assertIn(key, audit)
        self.assertTrue(audit["operations"])

        system_status = self.ok("GET", "/api/system/status")
        self.assertIn("workspace", system_status)
        self.assertIn("database", system_status)
        self.assertTrue(any(item["project_id"] == project_id for item in system_status["projects"]))

        for path, content_type in (
            ("/", "text/html"),
            ("/styles.css", "text/css"),
            ("/app.js", "javascript"),
        ):
            self.connection.request("GET", path)
            response = self.connection.getresponse()
            body = response.read()
            self.assertEqual(response.status, 200, path)
            self.assertIn(content_type, response.getheader("Content-Type", ""))
            self.assertTrue(body)
        self.connection.request("GET", "/favicon.ico")
        favicon = self.connection.getresponse()
        favicon.read()
        self.assertEqual(favicon.status, 204)

    def test_legacy_dashboard_endpoints_remain_raw(self) -> None:
        self.register_and_index()
        status, overview = self.request("GET", "/api/overview")
        self.assertEqual(status, 200)
        self.assertNotIn("ok", overview)
        self.assertIn("projects", overview)
        status, alerts = self.request("GET", "/api/alerts")
        self.assertEqual(status, 200)
        self.assertIsInstance(alerts, list)

    def test_error_paths_return_ok_false_without_traces(self) -> None:
        status, payload = self.request("GET", "/api/console/projects/P-999999/status")
        self.assertEqual(status, 404)
        self.assertFalse(payload["ok"])
        self.assertIn("error", payload)
        self.assertNotIn("Traceback", json.dumps(payload, ensure_ascii=False))

        status, payload = self.request("POST", "/api/console/projects", {"name": "broken"})
        self.assertEqual(status, 400)
        self.assertFalse(payload["ok"])

        status, payload = self.request("POST", "/api/console/projects", raw_body=b"{not json")
        self.assertEqual(status, 400)
        self.assertFalse(payload["ok"])

        project_id = self.register_and_index()
        status, payload = self.request(
            "GET", f"/api/console/projects/{project_id}/semantic/objects?type=wrong"
        )
        self.assertEqual(status, 400)
        self.assertFalse(payload["ok"])

        status, payload = self.request(
            "PUT",
            f"/api/console/projects/{project_id}/semantic/tags/not-an-int",
            {"tag": "x", "rationale": "r", "provenance": "AI", "actor": "tester"},
        )
        self.assertEqual(status, 400)
        self.assertFalse(payload["ok"])

        status, payload = self.request("GET", "/api/console/unknown")
        self.assertEqual(status, 404)
        self.assertFalse(payload["ok"])


if __name__ == "__main__":
    unittest.main()
