"""Small standard-library HTTP dashboard for local inspection."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
from pathlib import Path
import sys
import time
from urllib.parse import parse_qs, unquote, urlparse

from CORE.common.config import load_config
from CORE.common.logging import configure_logging, log_event
from CORE.index import IndexDatabase, IndexService
from CORE.kernel import WorkspaceKernel
from .console import ConsoleService
from .agent_view import (
    shape_capabilities,
    shape_context,
    shape_events,
    shape_impact,
    shape_map,
    shape_uml,
)
from CORE.agent_bridge import AgentBridgeService
from .experiments import ExperimentConsoleService, experiment_cache_path
from .service import DashboardService


STATIC_FILES = {
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
}


def make_handler(
    workspace_root: Path,
    database_path: Path | None = None,
    experiment_database_path: Path | None = None,
):
    config_path = workspace_root / "config" / "system.toml"
    config = load_config(workspace_root) if config_path.exists() else None
    index_database = database_path or (config.index_database if config else workspace_root / "index.sqlite3")
    # Debug Cache 与正式 Index 数据库分离；默认与 Index 数据库同目录。
    experiment_database = experiment_database_path or experiment_cache_path(index_database)
    frontend_dir = (workspace_root / "DASHBOARD" / "frontend").resolve()

    class Handler(BaseHTTPRequestHandler):
        def send_response(self, code: int, message: str | None = None) -> None:
            self._response_status = int(code)
            super().send_response(code, message)

        def handle_one_request(self) -> None:
            started = time.perf_counter()
            self._response_status = 0
            super().handle_one_request()
            if getattr(self, "command", None):
                route = urlparse(getattr(self, "path", "")).path
                log_event(
                    "http",
                    "request",
                    method=str(self.command),
                    path=route,
                    status=int(getattr(self, "_response_status", 0) or 0),
                    duration_ms=round((time.perf_counter() - started) * 1000.0, 3),
                    client=str(self.client_address[0]) if getattr(self, "client_address", None) else "",
                )

        # ------------------------------------------------------------------
        # HTTP verbs
        # ------------------------------------------------------------------
        def do_GET(self) -> None:  # noqa: N802 - stdlib HTTP API name
            parsed = urlparse(self.path)
            route = parsed.path
            if self._serve_static(route):
                return
            if route.startswith("/api/agent/"):
                self._handle_agent("GET", route, parse_qs(parsed.query), {})
                return
            if route.startswith("/api/console/") or route.startswith("/api/system/"):
                self._handle_console("GET", route, parse_qs(parsed.query), {})
                return
            with IndexDatabase(index_database) as database:
                dashboard = DashboardService(database.connection)
                if route == "/api/overview":
                    payload = dashboard.overview()
                elif route == "/api/projects":
                    payload = dashboard.projects()
                elif route == "/api/alerts":
                    payload = dashboard.alerts()
                elif route == "/":
                    payload = {
                        "name": config.name if config else "AI Workspace",
                        "phase": config.phase if config else None,
                        "endpoints": ["/api/overview", "/api/projects", "/api/alerts"],
                    }
                else:
                    self.send_error(404, "Not Found")
                    return
            self._send_json(payload)

        def do_POST(self) -> None:  # noqa: N802 - stdlib HTTP API name
            parsed = urlparse(self.path)
            if parsed.path.startswith("/api/agent/"):
                body = self._read_json_body()
                if body is None:
                    return
                self._handle_agent("POST", parsed.path, {}, body)
                return
            if not parsed.path.startswith("/api/console/"):
                self.send_error(404, "Not Found")
                return
            body = self._read_json_body()
            if body is None:
                return
            self._handle_console("POST", parsed.path, {}, body)

        def do_PUT(self) -> None:  # noqa: N802 - stdlib HTTP API name
            parsed = urlparse(self.path)
            if not parsed.path.startswith("/api/console/"):
                self.send_error(404, "Not Found")
                return
            body = self._read_json_body()
            if body is None:
                return
            self._handle_console("PUT", parsed.path, {}, body)

        # ------------------------------------------------------------------
        # Console dispatch
        # ------------------------------------------------------------------
        def _handle_console(self, method: str, route: str, query: dict[str, list[str]], body: dict[str, object]) -> None:
            if route.rstrip("/") == "/api/console/experiments" or route.startswith("/api/console/experiments/"):
                try:
                    data = self._handle_experiments(method, route, query, body)
                except Exception as error:  # noqa: BLE001 - boundary must never leak traces
                    self._send_console_error(error)
                    return
                self._send_json({"ok": True, "data": data})
                return
            try:
                with IndexDatabase(index_database) as database:
                    service = ConsoleService(
                        IndexService(database),
                        workspace_root=workspace_root,
                        config=config,
                    )
                    if method == "GET" and route.startswith("/api/system/"):
                        data = self._system_get(route, query, service)
                    elif method == "GET":
                        data = self._console_get(route, query, service)
                    elif method == "POST":
                        data = self._console_post(route, body, service)
                    else:
                        data = self._console_put(route, body, service)
                self._send_json({"ok": True, "data": data})
            except Exception as error:  # noqa: BLE001 - boundary must never leak traces
                self._send_console_error(error)

        def _handle_agent(
            self, method: str, route: str, query: dict[str, list[str]], body: dict[str, object]
        ) -> None:
            try:
                with IndexDatabase(index_database) as database:
                    parts = self._parts(route)
                    if parts[:2] != ["api", "agent"]:
                        raise KeyError(f"未知 Agent API 路径: {route}")
                    rest = parts[2:]
                    if method == "GET" and rest == ["capabilities"]:
                        service = self._console_service(database)
                        data = shape_capabilities(service.agent_capabilities())
                    elif method == "POST" and rest == ["context"]:
                        service = self._console_service(database)
                        # max_items 上限收紧：默认 8，最多 12（E1 里有人传 40，一次 10 万字符）。
                        requested = self._body_int(body, "max_items", 8)
                        data = shape_context(
                            service.agent_context(
                                self._body_text(body, "project_id"),
                                self._body_text(body, "task"),
                                self._body_text(body, "agent", "external-agent") or "external-agent",
                                min(max(requested, 1), 12),
                            ),
                            include_content=body.get("include_content") in (True, "true", "1", 1),
                        )
                    elif method == "POST" and rest == ["request"]:
                        service = self._console_service(database)
                        data = service.agent_request(body)
                    elif method == "POST" and rest == ["map"]:
                        # 一次调用给出"改哪些文件、符号在哪几行"，把定位压成一步。
                        service = self._console_service(database)
                        data = shape_map(service.agent_map(
                            self._body_text(body, "project_id"),
                            self._body_text(body, "task"),
                            self._body_int(body, "max_files", 8),
                        ))
                    elif method == "POST" and rest == ["session"]:
                        bridge = AgentBridgeService(
                            database, workspace_root=workspace_root, config=config
                        )
                        data = bridge.start_session(
                            self._body_text(body, "agent"),
                            self._optional_body_text(body, "project_id"),
                            self._body_text(body, "policy_mode", "workspace_first"),
                            self._body_metadata(body),
                        )
                    elif method == "POST" and rest == ["tool"]:
                        bridge = AgentBridgeService(
                            database, workspace_root=workspace_root, config=config
                        )
                        result = bridge.tool(
                            self._body_text(body, "session_id"),
                            self._body_text(body, "action"),
                            self._body_arguments(body),
                            interface="http",
                        )
                        self._send_agent_tool(result)
                        return
                    elif method == "POST" and rest == ["module-proposals", "apply"]:
                        result = WorkspaceKernel(database).materialize_module_proposals(
                            self._body_text(body, "project_id"),
                            actor=self._body_text(body, "actor", "ModuleBoundaryAgent") or "ModuleBoundaryAgent",
                            reason=self._body_text(
                                body, "reason",
                                "Agent 根据模块边界建议自动声明语义模块",
                            ) or "Agent 根据模块边界建议自动声明语义模块",
                            goal_id=self._optional_body_text(body, "goal_id"),
                            goal_title=self._optional_body_text(body, "goal_title"),
                            **self._module_planner_body_kwargs(body),
                        )
                        self._send_json({"ok": True, "data": result})
                        return
                    elif method == "POST" and rest == ["command"]:
                        # 内置任务会话：HTTP 命令没带 session 时按 actor 自动补一个。
                        # 这样 AI 不需要知道"上一次是谁建的"即可改写 AI 拥有的语义；
                        # Human / System 拥有的对象仍由所有权规则保护。
                        payload = dict(body)
                        payload.setdefault("session", f"auto:{payload.get('actor') or 'agent'}")
                        result = WorkspaceKernel(database).execute(payload)
                        self._send_agent_command(result)
                        return
                    elif method == "GET" and rest == ["events"]:
                        data = shape_events({
                            "events": WorkspaceKernel(database).events(
                                self._query(query, "project_id") or None,
                                self._query(query, "limit", "20"),
                            )
                        })
                    elif method == "GET" and rest == ["impact"]:
                        data = shape_impact({
                            "candidates": WorkspaceKernel(database).impact(
                                self._query(query, "project_id"),
                                self._query(query, "object_type"),
                                self._query(query, "object_id"),
                            )
                        })
                    elif method == "GET" and rest == ["module-proposals"]:
                        data = WorkspaceKernel(database).propose_modules(
                            self._query(query, "project_id"),
                            **self._module_planner_kwargs(query),
                        )
                    elif method == "GET" and rest == ["uml"]:
                        data = shape_uml(WorkspaceKernel(database).project_uml(
                            self._query(query, "project_id"),
                            max_nodes=self._int_query(query, "max_nodes", 8, 6, 12),
                        ))
                    elif method == "GET" and rest == ["behavior"]:
                        bridge = AgentBridgeService(
                            database, workspace_root=workspace_root, config=config
                        )
                        data = {
                            "behavior": bridge.behavior(
                                self._query(query, "session_id") or None,
                                self._query(query, "project_id") or None,
                                self._behavior_limit(query),
                            )
                        }
                    else:
                        raise KeyError(f"未知 Agent API 路径: {route}")
                self._send_json({"ok": True, "data": data})
            except Exception as error:  # noqa: BLE001 - boundary must never leak traces
                self._send_console_error(error)

        def _console_service(self, database: IndexDatabase) -> ConsoleService:
            return ConsoleService(
                IndexService(database),
                workspace_root=workspace_root,
                config=config,
            )

        def _send_agent_command(self, result: object) -> None:
            if isinstance(result, dict) and result.get("ok"):
                self._send_json({"ok": True, "data": result})
                return
            error = ""
            if isinstance(result, dict):
                error = str(result.get("error") or "")
            error = error or "命令被拒绝"
            status = 403 if error.startswith("PermissionError") else 400
            self._send_json({"ok": False, "error": error, "data": result}, status=status)

        def _send_agent_tool(self, result: object) -> None:
            if not isinstance(result, dict) or result.get("ok") is not False:
                self._send_json({"ok": True, "data": result})
                return
            error = str(result.get("error") or "tool call rejected")
            status = 403 if error.startswith("PermissionError") else 400
            self._send_json({"ok": False, "error": error, "data": result}, status=status)

        @staticmethod
        def _optional_body_text(body: dict[str, object], key: str) -> str | None:
            value = body.get(key)
            if value is None:
                return None
            if not isinstance(value, str):
                raise ValueError(f"{key} must be a string")
            return value

        @staticmethod
        def _body_metadata(body: dict[str, object]) -> dict[str, object] | None:
            value = body.get("metadata")
            if value is None:
                return None
            if not isinstance(value, dict):
                raise ValueError("metadata must be a JSON object")
            return value

        @staticmethod
        def _body_arguments(body: dict[str, object]) -> dict[str, object]:
            value = body.get("arguments")
            if value is None:
                return {}
            if not isinstance(value, dict):
                raise ValueError("arguments must be a JSON object")
            return value

        def _module_planner_body_kwargs(self, body: dict[str, object]) -> dict[str, object]:
            raw_paths = body.get("paths")
            if raw_paths is None:
                path_prefixes = None
            elif isinstance(raw_paths, str):
                path_prefixes = [item.strip() for item in raw_paths.split(",") if item.strip()] or None
            elif isinstance(raw_paths, list):
                path_prefixes = [str(item).strip() for item in raw_paths if str(item).strip()] or None
            else:
                raise ValueError("paths 必须是字符串数组或逗号分隔字符串")
            return {
                "path_prefixes": path_prefixes,
                "include_tests": self._body_bool(body, "include_tests", False),
                "max_files_per_module": self._body_int(body, "max_files", 6),
                "target_lines_per_module": self._body_int(body, "target_lines", 1500),
                "max_lines_per_module": self._body_int(body, "max_lines", 2000),
                "max_tokens_per_module": self._body_int(body, "max_tokens", 30000),
                "resolution": self._body_float(body, "resolution", 1.0),
            }

        def _module_planner_kwargs(self, query: dict[str, list[str]]) -> dict[str, object]:
            raw_paths = self._query(query, "paths")
            path_prefixes = [item.strip() for item in raw_paths.split(",") if item.strip()] or None
            return {
                "path_prefixes": path_prefixes,
                "include_tests": self._bool_query(query, "include_tests"),
                "max_files_per_module": self._int_query(query, "max_files", 6, 1, 100),
                "target_lines_per_module": self._int_query(query, "target_lines", 1500, 1, 200000),
                "max_lines_per_module": self._int_query(query, "max_lines", 2000, 1, 200000),
                "max_tokens_per_module": self._int_query(query, "max_tokens", 30000, 1, 10000000),
                "resolution": self._float_query(query, "resolution", 1.0, 0.01, 10.0),
            }

        def _int_query(
            self, query: dict[str, list[str]], key: str, default: int, minimum: int, maximum: int,
        ) -> int:
            raw = self._query(query, key)
            if raw == "":
                return default
            try:
                value = int(raw)
            except (TypeError, ValueError) as error:
                raise ValueError(f"{key} 必须是整数") from error
            if value < minimum or value > maximum:
                raise ValueError(f"{key} 必须在 {minimum} 到 {maximum} 之间")
            return value

        def _float_query(
            self, query: dict[str, list[str]], key: str, default: float, minimum: float, maximum: float,
        ) -> float:
            raw = self._query(query, key)
            if raw == "":
                return default
            try:
                value = float(raw)
            except (TypeError, ValueError) as error:
                raise ValueError(f"{key} 必须是数字") from error
            if value < minimum or value > maximum:
                raise ValueError(f"{key} 必须在 {minimum} 到 {maximum} 之间")
            return value

        def _behavior_limit(self, query: dict[str, list[str]]) -> int:
            raw = self._query(query, "limit")
            if raw == "":
                return 100
            try:
                value = int(raw)
            except (TypeError, ValueError) as error:
                raise ValueError("limit must be an integer") from error
            if value < 1 or value > 1000:
                raise ValueError("limit must be between 1 and 1000")
            return value

        # ------------------------------------------------------------------
        # Experiments dispatch
        # ------------------------------------------------------------------
        def _handle_experiments(
            self, method: str, route: str, query: dict[str, list[str]], body: dict[str, object]
        ) -> object:
            parts = self._parts(route)
            if parts[:3] != ["api", "console", "experiments"]:
                raise KeyError(f"未知实验 API 路径: {route}")
            rest = parts[3:]
            service = ExperimentConsoleService.create(
                workspace_root, index_database, experiment_database
            )

            if method == "GET":
                if not rest:
                    return service.overview()
                if rest == ["defaults"]:
                    return service.defaults()
                if rest == ["summary"]:
                    return service.summary()
                experiment_id = rest[0]
                tail = rest[1:]
                if not tail:
                    return service.experiment(experiment_id)
                if tail == ["analysis"]:
                    return service.analysis(experiment_id)
                if tail == ["analyses"]:
                    return service.analyses(experiment_id)
                if tail == ["reproducibility"]:
                    return service.reproducibility(experiment_id)
                if tail == ["tasks"]:
                    return service.task_comparison(experiment_id)
                if tail == ["runs"]:
                    return service.runs(experiment_id, self._query(query, "task_id") or None)
                if tail == ["export"]:
                    return service.export(
                        experiment_id, include_trace=not self._bool_query(query, "no_trace")
                    )
                if len(tail) == 2 and tail[0] == "tasks":
                    return service.task_detail(experiment_id, tail[1])
                if len(tail) == 3 and tail[0] == "tasks" and tail[2] == "runs":
                    return service.runs(experiment_id, tail[1])
                if len(tail) == 2 and tail[0] == "runs":
                    return service.run_detail(tail[1])
                if len(tail) == 3 and tail[0] == "runs" and tail[2] == "trace":
                    return service.trace(tail[1], self._trace_limit(query))
                raise KeyError(f"未知实验 API 路径: {route}")

            if method == "POST":
                if not rest:
                    return service.create_experiment(body)
                experiment_id = rest[0]
                tail = rest[1:]
                if tail == ["run"]:
                    return service.run_experiment(experiment_id, body)
                if tail == ["analyze"]:
                    return service.analyze(experiment_id, body)
                if tail == ["tasks"]:
                    return service.create_task(experiment_id, body)
                if tail == ["delete"]:
                    return service.delete_experiment(experiment_id)
                raise KeyError(f"未知实验 API 路径: {route}")

            raise KeyError(f"实验 API 不支持的方法: {method}")

        @classmethod
        def _trace_limit(cls, query: dict[str, list[str]]) -> int | None:
            raw = cls._query(query, "limit")
            if raw == "":
                return None
            try:
                value = int(raw)
            except (TypeError, ValueError) as error:
                raise ValueError("limit 必须是整数") from error
            if value < 1 or value > 5000:
                raise ValueError("limit 必须在 1 到 5000 之间")
            return value

        def _console_get(self, route: str, query: dict[str, list[str]], service: ConsoleService) -> object:
            parts = self._parts(route)
            if parts[:2] != ["api", "console"]:
                raise KeyError(f"未知 API 路径: {route}")
            rest = parts[2:]
            if len(rest) == 2 and rest[0] == "module-tasks":
                return service.module_task(rest[1])
            if rest == ["projects"]:
                return service.projects()
            if len(rest) >= 2 and rest[0] == "projects":
                project_id = rest[1]
                tail = rest[2:]
                if tail == ["status"]:
                    return service.project_status(project_id)
                if tail == ["files"]:
                    return service.files(project_id, include_deleted=self._bool_query(query, "include_deleted"))
                if tail == ["symbols"]:
                    return service.symbols(
                        project_id, self._query(query, "query"), self._limit_query(query, 50)
                    )
                if tail == ["search"]:
                    return service.search(
                        project_id, self._query(query, "query"), self._query(query, "mode", "text"),
                        self._limit_query(query, 10),
                    )
                if tail == ["module-proposals"]:
                    return service.module_proposals(
                        project_id,
                        **self._module_planner_kwargs(query),
                    )
                if tail == ["uml"]:
                    return service.project_uml(
                        project_id,
                        max_nodes=self._int_query(query, "max_nodes", 24, 6, 80),
                    )
                if tail == ["pgmi"]:
                    # 人机共同查看：语义对象 + 归属 + 证据 + 待审漂移
                    return service.project_pgmi(project_id)
                if tail == ["module-checkpoints"]:
                    return service.module_checkpoints(
                        project_id, self._int_query(query, "limit", 50, 1, 500)
                    )
                if len(tail) == 2 and tail[0] == "objects":
                    return service.object_detail(project_id, tail[1])
                if tail and tail[0] == "semantic":
                    return self._console_semantic_get(service, project_id, tail[1:], query)
            raise KeyError(f"未知 API 路径: {route}")

        def _console_semantic_get(
            self, service: ConsoleService, project_id: str, sub: list[str],
            query: dict[str, list[str]],
        ) -> object:
            if sub == ["search"]:
                return service.semantic_search(
                    project_id, self._query(query, "query"), self._limit_query(query, 20)
                )
            if sub == ["objects"]:
                return service.semantic_objects(project_id, self._query(query, "type"))
            if sub == ["tags"]:
                return service.tags(
                    project_id, self._query(query, "object_type"), self._query(query, "object_id")
                )
            if sub == ["annotations"]:
                return service.annotations(
                    project_id, self._query(query, "object_type"), self._query(query, "object_id")
                )
            if sub == ["relations"]:
                return service.relations(
                    project_id, self._query(query, "object_type"), self._query(query, "object_id")
                )
            if sub == ["history"]:
                return service.history(
                    project_id, self._query(query, "object_type"), self._query(query, "object_id")
                )
            if sub == ["drift"]:
                return service.drift(project_id)
            if len(sub) == 3 and sub[0] == "modules" and sub[2] == "meaning":
                return service.module_meaning(project_id, sub[1])
            if len(sub) == 3 and sub[0] == "goals" and sub[2] == "modules":
                return service.goal_modules(project_id, sub[1])
            if len(sub) == 3 and sub[0] == "problems" and sub[2] == "chain":
                return service.problem_chain(project_id, sub[1])
            if len(sub) == 3 and sub[0] == "modules" and sub[2] == "problem-chain":
                return service.module_problem_chain(project_id, sub[1])
            raise KeyError("未知 Semantic API 路径")

        def _console_post(
            self, route: str, body: dict[str, object], service: ConsoleService
        ) -> object:
            parts = self._parts(route)
            if parts[:2] != ["api", "console"]:
                raise KeyError(f"未知 API 路径: {route}")
            rest = parts[2:]
            if len(rest) == 3 and rest[0] == "module-tasks" and rest[2] == "evidence":
                return service.record_module_evidence(rest[1], body)
            if len(rest) == 3 and rest[0] == "module-tasks" and rest[2] == "complete":
                return service.complete_module_task(rest[1], body)
            if len(rest) == 3 and rest[0] == "module-checkpoints" and rest[2] == "decision":
                return service.decide_module_checkpoint(
                    self._int_query({"value": [rest[1]]}, "value", 0, 1, 10**12), body
                )
            if rest == ["projects"]:
                return service.register(body.get("name"), body.get("root_path"))
            if len(rest) >= 2 and rest[0] == "projects":
                project_id = rest[1]
                tail = rest[2:]
                if tail == ["scan"]:
                    return service.scan(project_id)
                if tail == ["code"]:
                    return service.code_index(project_id)
                if tail == ["context"]:
                    return service.assemble_context(
                        project_id, self._body_text(body, "task"),
                        self._body_int(body, "max_items", 8),
                    )
                if len(tail) == 3 and tail[0] == "modules" and tail[2] == "tasks":
                    return service.start_module_task(project_id, tail[1], body)
                if tail and tail[0] == "semantic":
                    sub = tail[1:]
                    if sub == ["problems"]:
                        return service.create_problem(project_id, body)
                    if sub == ["goals"]:
                        return service.create_goal(project_id, body)
                    if sub == ["modules"]:
                        return service.create_module(project_id, body)
                    if sub == ["tags"]:
                        return service.add_tag(project_id, body)
                    if sub == ["annotations"]:
                        return service.add_annotation(project_id, body)
                    if sub == ["relations"]:
                        return service.create_relation(project_id, body)
            raise KeyError(f"未知 API 路径: {route}")

        def _console_put(
            self, route: str, body: dict[str, object], service: ConsoleService
        ) -> object:
            parts = self._parts(route)
            if parts[:2] != ["api", "console"]:
                raise KeyError(f"未知 API 路径: {route}")
            rest = parts[2:]
            if len(rest) >= 2 and rest[0] == "projects":
                project_id = rest[1]
                tail = rest[2:]
                if len(tail) == 3 and tail[0] == "semantic" and tail[1] == "tags":
                    return service.update_tag(project_id, tail[2], body)
                if len(tail) == 3 and tail[0] == "semantic" and tail[1] == "annotations":
                    return service.update_annotation(project_id, tail[2], body)
            raise KeyError(f"未知 API 路径: {route}")

        def _system_get(
            self, route: str, query: dict[str, list[str]], service: ConsoleService
        ) -> object:
            route = route.rstrip("/")
            if route == "/api/system/overview":
                return service.system_overview()
            if route == "/api/system/health":
                return service.system_health()
            if route == "/api/system/audit":
                return service.system_audit(self._limit_query(query, 50))
            if route == "/api/system/logs":
                return service.system_logs(
                    self._int_query(query, "limit", 100, 1, 1000),
                    self._query(query, "level") or None,
                    self._query(query, "component") or None,
                )
            if route == "/api/system/status":
                return service.system_status()
            raise KeyError(f"未知 API 路径: {route}")

        # ------------------------------------------------------------------
        # Request helpers
        # ------------------------------------------------------------------
        @staticmethod
        def _parts(route: str) -> list[str]:
            return [unquote(part) for part in route.split("/") if part]

        @staticmethod
        def _query(query: dict[str, list[str]], key: str, default: str = "") -> str:
            values = query.get(key)
            return values[0] if values else default

        @classmethod
        def _limit_query(cls, query: dict[str, list[str]], default: int) -> int:
            raw = cls._query(query, "limit")
            if raw == "":
                return default
            try:
                value = int(raw)
            except (TypeError, ValueError) as error:
                raise ValueError("limit 必须是整数") from error
            if value < 1 or value > 100:
                raise ValueError("limit 必须在 1 到 100 之间")
            return value

        @staticmethod
        def _bool_query(query: dict[str, list[str]], key: str) -> bool:
            raw = (query.get(key) or [""])[0].strip().casefold()
            return raw in {"1", "true", "yes", "on"}

        @staticmethod
        def _body_text(body: dict[str, object], key: str, default: str = "") -> str:
            value = body.get(key, default)
            if value is None:
                return default
            if not isinstance(value, str):
                raise ValueError(f"{key} 必须是字符串")
            return value

        @staticmethod
        def _body_int(body: dict[str, object], key: str, default: int) -> int:
            value = body.get(key, default)
            if value is None:
                return default
            if isinstance(value, bool):
                raise ValueError(f"{key} 必须是整数")
            try:
                return int(value)
            except (TypeError, ValueError) as error:
                raise ValueError(f"{key} 必须是整数") from error

        @staticmethod
        def _body_bool(body: dict[str, object], key: str, default: bool = False) -> bool:
            value = body.get(key, default)
            if isinstance(value, bool):
                return value
            if value is None:
                return default
            text = str(value).strip().casefold()
            if text in {"1", "true", "yes", "on"}:
                return True
            if text in {"0", "false", "no", "off", ""}:
                return False
            raise ValueError(f"{key} 必须是布尔值")

        @staticmethod
        def _body_float(body: dict[str, object], key: str, default: float) -> float:
            value = body.get(key, default)
            if value is None:
                return default
            if isinstance(value, bool):
                raise ValueError(f"{key} 必须是数字")
            try:
                return float(value)
            except (TypeError, ValueError) as error:
                raise ValueError(f"{key} 必须是数字") from error

        def _read_json_body(self) -> dict[str, object] | None:
            try:
                length = int(self.headers.get("Content-Length", "0") or "0")
            except (TypeError, ValueError):
                self._send_json({"ok": False, "error": "Content-Length 不是合法整数"}, status=400)
                return None
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            try:
                body = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._send_json({"ok": False, "error": "请求体不是合法的 UTF-8 JSON"}, status=400)
                return None
            if not isinstance(body, dict):
                self._send_json({"ok": False, "error": "请求体必须是 JSON 对象"}, status=400)
                return None
            return body

        # ------------------------------------------------------------------
        # Static files
        # ------------------------------------------------------------------
        def _serve_static(self, route: str) -> bool:
            if route == "/favicon.ico":
                self.send_response(204)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return True
            if route == "/":
                candidate = frontend_dir / "index.html"
                if candidate.is_file():
                    self._send_bytes(candidate.read_bytes(), "text/html; charset=utf-8")
                    return True
                return False
            entry = STATIC_FILES.get(route)
            if entry is None:
                return False
            filename, content_type = entry
            candidate = (frontend_dir / filename).resolve()
            if frontend_dir not in candidate.parents or not candidate.is_file():
                self.send_error(404, "Not Found")
                return True
            self._send_bytes(candidate.read_bytes(), content_type)
            return True

        # ------------------------------------------------------------------
        # Responses
        # ------------------------------------------------------------------
        def _send_console_error(self, error: Exception) -> None:
            if isinstance(error, PermissionError):
                message = str(error) or "权限不足"
                status = 403
            elif isinstance(error, KeyError):
                message = str(error).strip("'") or "资源不存在"
                status = 404
            elif isinstance(error, (ValueError, TypeError, FileNotFoundError, NotADirectoryError)):
                message = str(error) or "请求无效"
                status = 400
            else:
                sys.stderr.write(f"[console] {type(error).__name__}: {error}\n")
                message = "服务器内部错误"
                status = 500
            log_event(
                "http",
                "request_error",
                level=logging.ERROR if status >= 500 else logging.WARNING,
                path=urlparse(getattr(self, "path", "")).path,
                status=status,
                error_type=type(error).__name__,
                error=str(error)[:500],
            )
            self._send_json({"ok": False, "error": message}, status=status)

        def _send_json(self, payload: object, status: int = 200) -> None:
            body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
            self._send_bytes(body, "application/json; charset=utf-8", status)

        def _send_bytes(self, body: bytes, content_type: str, status: int = 200) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            return

    return Handler


def serve(workspace_root: Path, host: str = "127.0.0.1", port: int = 8765) -> None:
    if host not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("Dashboard 默认只允许回环地址；远程访问需要单独的认证反向代理")
    config_path = workspace_root / "config" / "system.toml"
    config = load_config(workspace_root) if config_path.exists() else None
    if config is not None:
        configure_logging(
            config.logs_dir,
            level=config.log_level,
            max_bytes=config.log_max_bytes,
            backup_count=config.log_backup_count,
        )
    else:
        configure_logging(workspace_root / "LOGS")
    server = ThreadingHTTPServer((host, port), make_handler(workspace_root))
    log_event("server", "startup", host=host, port=port, workspace=str(workspace_root))
    print(f"Dashboard listening on http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        log_event("server", "shutdown", host=host, port=port)
        server.server_close()
