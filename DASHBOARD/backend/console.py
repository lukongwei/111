"""Workspace Console application service.

This module adapts the existing Index, Gateway, Semantic Layer and Context
Engine to a small browser-facing API. It does not read project files directly
for the UI: file content, search and context are obtained through
ContextGateway / ContextEngine, and every semantic operation is delegated to
SemanticService.
"""

from __future__ import annotations

from dataclasses import asdict
import inspect
from pathlib import Path
import re
import threading
from typing import Any

from CORE.common.logging import log_path, read_recent_events
from CORE.context import ContextEngine
from CORE.gateway import ContextGateway
from CORE.index import IndexService
from CORE.kernel import (
    COMMAND_ENVELOPE,
    COMMAND_OPERATIONS,
    COMMAND_SPECS,
    ModulePlanner,
    ModulePlannerConfig,
    ModuleWorkflowService,
    ProjectUmlService,
)
from CORE.maintenance import MaintenanceService
from CORE.protocol import ContextBudget, GatewayRequest, SUPPORTED_OPERATIONS
from CORE.semantic import SemanticService


OBJECT_TYPES = ("problem", "goal", "module", "implementation")

# The persistent Gateway session budget cannot be widened once registered, so
# the console registers its own dedicated session instead of sharing the
# process-default one. Budget checks remain fully enforced by ContextGateway.
CONSOLE_SESSION_ID = "workspace-console"
CONSOLE_BUDGET = ContextBudget(
    max_total_tokens=1_000_000,
    max_files=500,
    max_read_operations=5000,
    max_single_file_tokens=50_000,
    max_request_count=20_000,
)

_AUDIT_TABLES = {
    "operations": ("operation_log", "operation_id"),
    "tokens": ("token_audit", "audit_id"),
    "decisions": ("decision_log", "decision_id"),
    "changes": ("change_log", "change_id"),
}

_SEMANTIC_TABLES = {
    "problems": "semantic_problems",
    "goals": "semantic_goals",
    "modules": "semantic_modules",
    "implementations": "semantic_implementations",
    "relations": "semantic_relations",
    "annotations": "semantic_annotations",
    "history": "semantic_history",
    "drift": "semantic_drift",
    "tags": "semantic_tags",
}


class ConsoleGateway(ContextGateway):
    """ContextGateway bound to the console's own generous session budget."""

    def __init__(self, index: IndexService) -> None:
        # Register/validate the shared default session first (no widening), then
        # register the dedicated console session.
        super().__init__(index)
        self.session_id = CONSOLE_SESSION_ID
        self.budget = CONSOLE_BUDGET
        self._register_budget()


#: Agent 端点的推荐流程：把"最少步数"的路径写进能力说明，而不是让黑箱去猜。
#: 背景（E3 实测）：能力说明只列 op 名字时，Agent 一个文件一次 read，12 个文件 12 步；
#: `targets` 一次可带 8 个对象，本可压到 2 步。
AGENT_RECOMMENDED_FLOW = [
    "GET /api/agent/capabilities",
    "POST /api/agent/map  一次拿到要改的文件与符号行号",
    "POST /api/agent/request  op=read + targets（一次最多 8 个对象，每对象最多 8 段窗口）",
    "改代码 → git commit；提交后同步由 post-commit 钩子完成，不需要手工记账",
]

#: 可直接照抄的请求形状。只放最省步数的两条，控制体积。
AGENT_REQUEST_EXAMPLES = {
    "read_batch": {
        "op": "read",
        "project_id": "P-000001",
        "targets": [
            {"id": "F-000001", "windows": [{"start_line": 10, "end_line": 60}]},
            {"id": "F-000002", "start_line": 1, "end_line": 80},
        ],
        "note": "targets 最多 8 个对象；每个对象 windows 最多 8 段；不给行号时按经济窗口整读",
    },
    "map": {
        "method": "POST /api/agent/map",
        "body": {"project_id": "P-000001", "task": "给借阅增加续借能力", "max_files": 8},
        "note": "返回 files[]：路径 + 符号行号，是定位的唯一一次调用",
    },
}


class ConsoleService:
    """Expose the existing Workspace capabilities as UI-sized operations."""

    def __init__(
        self,
        index: IndexService,
        semantic: SemanticService | None = None,
        workspace_root: Path | str | None = None,
        config: Any = None,
    ) -> None:
        self.index = index
        self.semantic = semantic if semantic is not None else SemanticService(index.database)
        self.gateway = ConsoleGateway(index)
        self.workspace_root = Path(workspace_root) if workspace_root is not None else None
        self.config = config
        self.context = ContextEngine(self.gateway, semantic=self.semantic)
        self.module_planner = ModulePlanner(index.database, index=self.index, semantic=self.semantic)
        self.uml_service = ProjectUmlService(
            index.database, index=self.index, semantic=self.semantic, planner=self.module_planner
        )
        self.module_workflow = ModuleWorkflowService(
            index.database, index=self.index, semantic=self.semantic,
            gateway=self.gateway, context=self.context,
        )

    # ------------------------------------------------------------------
    # Projects and code browser
    # ------------------------------------------------------------------
    def projects(self) -> dict[str, object]:
        rows = self.index.database.connection.execute(
            "SELECT project_id, name, root_path, created_at, updated_at "
            "FROM projects ORDER BY project_id"
        ).fetchall()
        return {"projects": [self._project_view(row) for row in rows]}

    def register(self, name: object, root_path: object) -> dict[str, object]:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("项目名称不能为空")
        if not isinstance(root_path, str) or not root_path.strip():
            raise ValueError("项目根路径不能为空")
        try:
            project = self.index.register_project(name, Path(root_path))
        except FileNotFoundError as error:
            raise ValueError("项目根路径不存在或不是目录") from error
        except NotADirectoryError as error:
            raise ValueError("项目根路径不是目录") from error
        view = self._project_view(project)
        return {"project": view, "status": view["status"]}

    def project_status(self, project_id: str) -> dict[str, object]:
        return {"status": self._status(project_id), "counts": self._counts(project_id)}

    def scan(self, project_id: str) -> dict[str, object]:
        result = self.index.scan_project(project_id)
        return {"scan": asdict(result), "status": self._status(project_id)}

    def code_index(self, project_id: str) -> dict[str, object]:
        result = self.index.index_code(project_id)
        return {
            "index": result,
            "status": self._status(project_id),
            "counts": self._counts(project_id),
        }

    def files(self, project_id: str, include_deleted: bool = False) -> dict[str, object]:
        records = self.index.list_files(project_id, include_deleted=include_deleted)
        return {"files": [self._as_dict(record) for record in records]}

    def symbols(self, project_id: str, query: str = "", limit: int = 50) -> dict[str, object]:
        rows = self.index.list_symbols(project_id, query or None)
        return {"symbols": rows[: max(0, limit)]}

    def search(self, project_id: str, query: str, mode: str, limit: int) -> dict[str, object]:
        if not query.strip():
            raise ValueError("query 不能为空")
        results = self._require(self.gateway.handle(GatewayRequest(
            op="search", project_id=project_id, agent="workspace-console",
            query=query, mode=mode, limit=limit,
        )))
        return {"results": results}

    def project_uml(self, project_id: str, max_nodes: int = 24) -> dict[str, object]:
        return self.uml_service.build(project_id, max_nodes=max_nodes)

    def start_module_task(
        self, project_id: str, module_id: str, body: dict[str, object],
    ) -> dict[str, object]:
        task_text = self._text(body, "task_text", self._text(body, "task"), required=True)
        max_items = self._int(body.get("max_items", 8), "max_items")
        if max_items < 1 or max_items > 50:
            raise ValueError("max_items 必须在 1 到 50 之间")
        return {"task": self.module_workflow.start_task(
            project_id, module_id, self._actor(body), task_text, max_items=max_items,
        )}

    def module_task(self, task_id: str) -> dict[str, object]:
        return {"task": self.module_workflow.get_task(task_id)}

    def record_module_evidence(
        self, task_id: str, body: dict[str, object],
    ) -> dict[str, object]:
        payload = body.get("payload", {})
        if not isinstance(payload, dict):
            raise ValueError("payload 必须是 JSON 对象")
        return {"evidence": self.module_workflow.record_evidence(
            task_id,
            self._text(body, "evidence_type", required=True),
            file_path=self._text(body, "file_path") or None,
            before_hash=self._text(body, "before_hash") or None,
            after_hash=self._text(body, "after_hash") or None,
            test_result=self._text(body, "test_result", "not_run") or "not_run",
            payload=payload,
        )}

    def complete_module_task(
        self, task_id: str, body: dict[str, object],
    ) -> dict[str, object]:
        return {"checkpoint": self.module_workflow.complete_task(
            task_id,
            self._actor(body),
            evidence_summary=self._text(body, "evidence_summary"),
        )}

    def module_checkpoints(self, project_id: str, limit: int = 50) -> dict[str, object]:
        return {"checkpoints": self.module_workflow.list_checkpoints(
            project_id=project_id, limit=limit,
        )}

    def decide_module_checkpoint(
        self, checkpoint_id: int, body: dict[str, object],
    ) -> dict[str, object]:
        return {"checkpoint": self.module_workflow.decide_checkpoint(
            checkpoint_id,
            self._actor(body),
            self._text(body, "decision", required=True),
            self._text(body, "reason", required=True),
        )}

    def module_proposals(
        self,
        project_id: str,
        *,
        path_prefixes: list[str] | None = None,
        include_tests: bool = False,
        max_files_per_module: int = 6,
        target_lines_per_module: int = 1500,
        max_lines_per_module: int = 2000,
        max_tokens_per_module: int = 30000,
        resolution: float = 1.0,
    ) -> dict[str, object]:
        return self.module_planner.propose(
            project_id,
            path_prefixes=path_prefixes,
            include_tests=include_tests,
            config=ModulePlannerConfig(
                max_files_per_module=max_files_per_module,
                target_lines_per_module=target_lines_per_module,
                max_lines_per_module=max_lines_per_module,
                max_tokens_per_module=max_tokens_per_module,
                resolution=resolution,
            ),
        )

    def object_detail(self, project_id: str, object_id: str) -> dict[str, object]:
        described = self._require(self.gateway.handle(GatewayRequest(
            op="describe", project_id=project_id, agent="workspace-console", id=object_id,
        )))
        relations = self._require(self.gateway.handle(GatewayRequest(
            op="relate", project_id=project_id, agent="workspace-console", id=object_id,
        )))
        detail: dict[str, object] = {"object": described, "relations": relations}
        if self._is_file_descriptor(described):
            file_id = str(described["file_id"])
            detail["symbols"] = [
                symbol for symbol in self.index.list_symbols(project_id)
                if symbol["file_id"] == file_id
            ]
        else:
            detail["symbols"] = [described]
        detail["content"] = self._require(self.gateway.handle(GatewayRequest(
            op="read", project_id=project_id, agent="workspace-console", id=object_id,
        )))
        detail["semantic"] = self._object_semantic(project_id, object_id, described)
        return detail

    # ------------------------------------------------------------------
    # Semantic layer
    # ------------------------------------------------------------------
    def semantic_search(self, project_id: str, query: str, limit: int) -> dict[str, object]:
        self._assert_project(project_id)
        if not query.strip():
            raise ValueError("query 不能为空")
        results = self.semantic.search_semantics(query, limit=limit, project_id=project_id)
        return {"results": [self._hit_view(row) for row in results]}

    def semantic_objects(self, project_id: str, object_type: str) -> dict[str, object]:
        self._assert_project(project_id)
        if object_type not in OBJECT_TYPES:
            raise ValueError("object type 必须是 problem|goal|module|implementation")
        objects = self.semantic.list_objects(object_type, project_id=project_id)
        return {"objects": [self._object_view(row) for row in objects]}

    def create_problem(self, project_id: str, body: dict[str, object]) -> dict[str, object]:
        self._assert_project(project_id)
        obj = self.semantic.create_problem(
            title=self._text(body, "title", required=True),
            definition=self._text(body, "definition", required=True),
            formalization=self._text(body, "formalization"),
            constraints=self._text(body, "constraints"),
            human=self._text(body, "human", default="Human"),
            project_id=project_id,
        )
        return {"object": self._object_view(obj)}

    def create_goal(self, project_id: str, body: dict[str, object]) -> dict[str, object]:
        self._assert_project(project_id)
        obj = self.semantic.create_goal(
            title=self._text(body, "title", required=True),
            description=self._text(body, "description", required=True),
            provenance=self._text(body, "provenance", default="AI"),
            created_by=self._actor(body),
            project_id=project_id,
        )
        return {"object": self._object_view(obj)}

    def create_module(self, project_id: str, body: dict[str, object]) -> dict[str, object]:
        self._assert_project(project_id)
        obj = self.semantic.create_module(
            name=self._text(body, "name", required=True),
            function=self._text(body, "function", required=True),
            goal_id=self._text(body, "primary_goal_id", required=True),
            rationale=self._text(body, "rationale", required=True),
            trigger=self._text(body, "trigger", required=True),
            gap=self._text(body, "gap", required=True),
            response=self._text(body, "response", required=True),
            provenance=self._text(body, "provenance", default="AI"),
            created_by=self._actor(body),
            project_id=project_id,
        )
        return {"object": self._object_view(obj)}

    def tags(self, project_id: str, object_type: str, object_id: str) -> dict[str, object]:
        self._assert_project(project_id)
        object_type = self._object_type(object_type)
        object_id = self._required_id(object_id)
        self._assert_semantic_scope(project_id, object_type, object_id)
        rows = self.semantic.tags_for(object_type, object_id)
        return {"tags": [self._tag_view(row) for row in rows]}

    def add_tag(self, project_id: str, body: dict[str, object]) -> dict[str, object]:
        self._assert_project(project_id)
        object_type = self._object_type(body.get("object_type"))
        object_id = self._required_id(body.get("object_id"))
        self._assert_semantic_scope(project_id, object_type, object_id)
        row = self.semantic.add_tag(
            object_type=object_type,
            object_id=object_id,
            tag=self._text(body, "tag", required=True),
            rationale=self._text(body, "rationale"),
            provenance=self._text(body, "provenance", default="AI"),
            actor=self._actor(body),
        )
        return {"tag": self._tag_view(row)}

    def update_tag(self, project_id: str, tag_id: str, body: dict[str, object]) -> dict[str, object]:
        self._assert_project(project_id)
        current = self.semantic.get_tag(self._int(tag_id, "tag_id"))
        self._assert_semantic_scope(project_id, current["object_type"], current["object_id"])
        row = self.semantic.update_tag(
            int(current["tag_id"]),
            tag=self._optional_text(body, "tag"),
            rationale=self._optional_text(body, "rationale"),
            provenance=self._optional_text(body, "provenance"),
            actor=self._actor(body),
        )
        return {"tag": self._tag_view(row)}

    def annotations(self, project_id: str, object_type: str, object_id: str) -> dict[str, object]:
        self._assert_project(project_id)
        object_type = self._object_type(object_type)
        object_id = self._required_id(object_id)
        self._assert_semantic_scope(project_id, object_type, object_id)
        rows = self.semantic.annotations_for(object_type, object_id)
        return {"annotations": [self._annotation_view(row) for row in rows]}

    def add_annotation(self, project_id: str, body: dict[str, object]) -> dict[str, object]:
        self._assert_project(project_id)
        object_type = self._object_type(body.get("object_type"))
        object_id = self._required_id(body.get("object_id"))
        self._assert_semantic_scope(project_id, object_type, object_id)
        annotation_id = self.semantic.annotate(
            object_type=object_type,
            object_id=object_id,
            meaning=self._text(body, "meaning", required=True),
            engineering_problem=self._text(body, "engineering_problem"),
            engineering_goal=self._text(body, "engineering_goal"),
            mathematical_problem=self._text(body, "mathematical_problem"),
            origin_type=self._text(body, "origin_type", default="Manual"),
            origin_id=self._optional_text(body, "origin_id"),
            trigger=self._text(body, "trigger", required=True),
            gap=self._text(body, "gap", required=True),
            response=self._text(body, "response", required=True),
            provenance=self._text(body, "provenance", default="AI"),
            created_by=self._actor(body),
            state=self._text(body, "state", default="active"),
        )
        rows = self.semantic.annotations_for(object_type, object_id)
        annotation = next((row for row in rows if int(row["annotation_id"]) == int(annotation_id)), None)
        return {
            "annotation_id": int(annotation_id),
            "annotation": self._annotation_view(annotation) if annotation else None,
        }

    def update_annotation(
        self, project_id: str, annotation_id: str, body: dict[str, object]
    ) -> dict[str, object]:
        self._assert_project(project_id)
        current = self.semantic.get_annotation(self._int(annotation_id, "annotation_id"))
        self._assert_semantic_scope(project_id, current["object_type"], current["object_id"])
        changes: dict[str, object] = {}
        for key in ("meaning", "rationale", "provenance", "actor", "trigger", "gap", "response"):
            if key in body and body[key] is not None:
                changes[key] = body[key]
        if "actor" not in changes:
            changes["actor"] = self._actor(body)
        row = self.semantic.update_annotation(
            self._int(annotation_id, "annotation_id"), **changes
        )
        return {"annotation": self._annotation_view(row)}

    def relations(self, project_id: str, object_type: str, object_id: str) -> dict[str, object]:
        self._assert_project(project_id)
        object_type = self._object_type(object_type)
        object_id = self._required_id(object_id)
        self._assert_semantic_scope(project_id, object_type, object_id)
        rows = self.semantic.relations_for(object_type, object_id)
        return {"relations": [self._relation_view(row) for row in rows]}

    def create_relation(self, project_id: str, body: dict[str, object]) -> dict[str, object]:
        self._assert_project(project_id)
        source_type = self._object_type(body.get("source_type"))
        source_id = self._required_id(body.get("source_id"))
        target_type = self._object_type(body.get("target_type"))
        target_id = self._required_id(body.get("target_id"))
        self._assert_semantic_scope(project_id, source_type, source_id)
        self._assert_semantic_scope(project_id, target_type, target_id)
        row = self.semantic.relate(
            source_type=source_type,
            source_id=source_id,
            relation_type=self._text(body, "relation_type", required=True),
            target_type=target_type,
            target_id=target_id,
            rationale=self._text(body, "rationale", required=True),
            trigger=self._first_text(body, "trigger", "reason_trigger", required=True),
            gap=self._first_text(body, "gap", "reason_gap", required=True),
            response=self._first_text(body, "response", "reason_response", required=True),
            provenance=self._text(body, "provenance", default="AI"),
            created_by=self._actor(body),
            state=self._text(body, "state", default="active"),
        )
        return {"relation": self._relation_view(row)}

    def history(self, project_id: str, object_type: str, object_id: str) -> dict[str, object]:
        self._assert_project(project_id)
        object_type = self._object_type(object_type)
        object_id = self._required_id(object_id)
        self._assert_semantic_scope(project_id, object_type, object_id)
        rows = self.semantic.history(object_type, object_id)
        return {"history": [self._as_dict(row) for row in rows]}

    def drift(self, project_id: str) -> dict[str, object]:
        self._assert_project(project_id)
        method = getattr(self.semantic, "drift_records", None)
        if method is None:
            raise RuntimeError("SemanticService 尚未提供 drift 查询接口")
        if "project_id" in inspect.signature(method).parameters:
            rows = method(project_id=project_id)
        else:
            rows = method()
        return {"drift": [self._as_dict(row) for row in rows]}

    def module_meaning(self, project_id: str, module_id: str) -> dict[str, object]:
        self._assert_project(project_id)
        module_id = self._required_id(module_id)
        self._assert_semantic_scope(project_id, "module", module_id)
        return self.semantic.get_module_meaning(module_id)

    def goal_modules(self, project_id: str, goal_id: str) -> dict[str, object]:
        self._assert_project(project_id)
        goal_id = self._required_id(goal_id)
        self._assert_semantic_scope(project_id, "goal", goal_id)
        return self.semantic.get_goal_modules(goal_id)

    def problem_chain(self, project_id: str, problem_id: str) -> dict[str, object]:
        self._assert_project(project_id)
        problem_id = self._required_id(problem_id)
        self._assert_semantic_scope(project_id, "problem", problem_id)
        return self.semantic.get_problem_chain(problem_id)

    def module_problem_chain(self, project_id: str, module_id: str) -> dict[str, object]:
        self._assert_project(project_id)
        module_id = self._required_id(module_id)
        self._assert_semantic_scope(project_id, "module", module_id)
        return self.semantic.get_module_problem_chain(module_id)

    # ------------------------------------------------------------------
    # Context
    # ------------------------------------------------------------------
    def assemble_context(self, project_id: str, task: str, max_items: int) -> dict[str, object]:
        return self._assemble_context(project_id, task, "workspace-console", max_items)

    def agent_context(
        self, project_id: str, task: str, agent: str = "external-agent", max_items: int = 8,
    ) -> dict[str, object]:
        """Context package prepared for an external agent through the same Gateway/ContextEngine."""
        return self._assemble_context(project_id, task, agent or "external-agent", max_items)

    def agent_request(self, payload: dict[str, object]) -> dict[str, object]:
        """Run one Gateway protocol request for an external agent."""
        if not isinstance(payload, dict):
            raise ValueError("agent request 必须是 JSON 对象")
        request_payload = dict(payload)
        request_payload.setdefault("agent", "external-agent")
        request_payload.setdefault("scope", "current_project")
        request = GatewayRequest.from_dict(request_payload)
        response = self.gateway.handle(request)
        return response.as_dict()

    @staticmethod
    def agent_capabilities() -> dict[str, object]:
        """Describe the local agent-facing HTTP contract without exposing project content."""
        # Imported lazily to keep CORE.agent_bridge <-> console imports acyclic.
        from CORE.agent_bridge.policy import POLICY_MODES

        return {
            "name": "AI Workspace Agent API",
            "version": "v0.1",
            "transport": "HTTP JSON; local loopback only",
            "gateway_operations": sorted(SUPPORTED_OPERATIONS),
            "kernel_operations": list(COMMAND_OPERATIONS),
            "command_operations": list(COMMAND_OPERATIONS),
            #: 每条命令的参数形状与示例：黑箱 Agent 不必靠试错发现（实测 17 次被拒的 schema probe）。
            "kernel_operations_detail": {
                operation: COMMAND_SPECS[operation] for operation in COMMAND_OPERATIONS
            },
            "command_envelope": COMMAND_ENVELOPE,
            "recommended_flow": AGENT_RECOMMENDED_FLOW,
            "request_examples": AGENT_REQUEST_EXAMPLES,
            "policy_modes": list(POLICY_MODES),
            "agent_bridge": {
                "actions": [
                    "capabilities",
                    "context",
                    "request",
                    "command",
                    "events",
                    "impact",
                ],
                "policy_modes": list(POLICY_MODES),
                "endpoints": {
                    "POST /api/agent/session": "Create an agent bridge session; body: {agent, project_id?, policy_mode?, metadata?}",
                    "POST /api/agent/tool": "Run one bridge tool action; body: {session_id, action, arguments}",
                    "GET /api/agent/behavior": "Query the append-only behavior log; query: session_id?, project_id?, limit?",
                },
            },
            "endpoints": {
                "GET /api/agent/capabilities": "能力说明，不读取项目内容",
                "POST /api/agent/context": "准备 ContextPackage；body: {project_id, task, agent?, max_items?}",
                "POST /api/agent/request": "执行一条受控 Gateway 请求；body 同 GatewayRequest",
                "POST /api/agent/command": "执行 Workspace Kernel 命令；body: {actor, operation, parameters, reason, project_id?}",
                "GET /api/agent/events": "读取 Kernel 事件日志；query: project_id?, limit?",
                "GET /api/agent/impact": "只读派生影响候选；query: project_id, object_type, object_id",
                "GET /api/agent/module-proposals": "只读模块边界建议；query: project_id, paths?, include_tests?, max_files?, max_lines?, max_tokens?, resolution?",
                "GET /api/agent/uml": "中文 UML 视图模型；query: project_id, max_nodes?",
                "POST /api/agent/module-proposals/apply": "生成并由 Agent 自动落库：创建/复用 Goal、declare_modules、绑定实现文件并派生模块依赖",
                "POST /api/agent/session": "Create an agent bridge session; body: {agent, project_id?, policy_mode?, metadata?}",
                "POST /api/agent/tool": "Run one bridge tool action; body: {session_id, action, arguments}",
                "GET /api/agent/behavior": "Query the append-only behavior log; query: session_id?, project_id?, limit?",
            },
            "context_response": {
                "task": "string",
                "project_id": "string",
                "items": [
                    {
                        "kind": "file|symbol",
                        "id": "F-...|S-...",
                        "path": "项目内相对路径",
                        "score": "number",
                        "reason": "中文纳入原因",
                        "semantic": "semantic metadata or null",
                        "content": "Gateway 读取内容",
                    }
                ],
                "total_tokens": "integer",
            },
            "notes": [
                "所有读取、预算、项目归属和敏感路径检查仍通过 ContextGateway。",
                "agent 名称只是请求标签，不是身份认证。",
                "不提供 LLM 调用；本接口只准备受控 Context，由外部 Agent/LLM 消费。",
            ],
        }

    def _assemble_context(
        self, project_id: str, task: str, agent: str, max_items: int,
    ) -> dict[str, object]:
        self._assert_project(project_id)
        if not task.strip():
            raise ValueError("task 不能为空")
        if max_items < 1:
            raise ValueError("max_items 必须大于 0")
        package = self.context.assemble(
            project_id, task, agent=agent, max_items=max_items,
        )
        items = []
        for item in package.items:
            data = self._as_dict(item)
            data.setdefault("semantic", None)
            items.append(data)
        return {
            "task": package.task,
            "project_id": package.project_id,
            "items": items,
            "total_tokens": package.total_tokens,
        }

    def agent_map(
        self, project_id: str, task: str, max_files: int = 8,
    ) -> dict[str, object]:
        """一次调用给出"要改哪些文件、每个文件的关键符号在哪几行"。

        动机：定位原本要 capabilities → context → impact×N → read×N 四五步，
        每步都是一次模型往返。这里把"定位"压成一次调用，正文仍由 Agent 自己读。
        """

        package = self._assemble_context(
            project_id, task, "external-agent", min(max(max_files, 1), 8),
        )
        files: list[dict[str, object]] = []
        for item in package["items"]:
            symbols = []
            for entry in item.get("outline") or []:
                if not isinstance(entry, dict):
                    continue
                name = entry.get("name") or entry.get("qualified_name")
                if not name:
                    continue
                symbols.append({
                    "name": str(name),
                    "start_line": entry.get("start_line"),
                    "end_line": entry.get("end_line"),
                })
            files.append({
                "id": item.get("id"),
                "path": item.get("path"),
                "score": item.get("score"),
                "why": item.get("reason"),
                "symbols": symbols[:6],
            })
        return {
            "task": package.get("task"),
            "project_id": package.get("project_id"),
            "files": files,
            "note": "地图不保证完整；缺文件用 op=search 定位，正文按本地路径自己读。",
        }

    # ------------------------------------------------------------------
    # System
    # ------------------------------------------------------------------
    def project_pgmi(self, project_id: str) -> dict[str, object]:
        """人机共同查看的 P→G→M→I 视图：每条语义都带归属、证据与漂移状态。

        为什么要这个视图：语义现在是"AI 写、人审"的协作产物，但归属（Human/AI/System）、
        证据（绑定到哪个文件、什么 hash）、待审漂移散在不同接口里，无法并排核对。
        """

        self._assert_project(project_id)
        semantic = self.semantic
        connection = self.index.database.connection
        problems = semantic.list_objects("problem", limit=20, project_id=project_id)
        goals = semantic.list_objects("goal", limit=200, project_id=project_id)
        modules = semantic.list_objects("module", limit=500, project_id=project_id)
        implementations = semantic.list_objects("implementation", limit=500, project_id=project_id)

        files = {
            str(row["file_id"]): {
                "path": row["current_path"], "content_hash": row["content_hash"],
                "status": row["status"],
            }
            for row in connection.execute(
                "SELECT file_id, current_path, content_hash, status FROM files WHERE project_id = ?",
                (project_id,),
            )
        }
        owners: dict[str, str] = {}
        try:
            for row in connection.execute(
                "SELECT object_id, owner FROM workspace_ownership"
            ):
                owners[str(row["object_id"])] = str(row["owner"])
        except Exception:  # noqa: BLE001 - 老库可能没有所有权表
            owners = {}

        impl_by_id = {str(item["implementation_id"]): item for item in implementations}
        drift_by_impl: dict[str, list[dict]] = {}
        for record in semantic.drift_records(project_id):
            drift_by_impl.setdefault(str(record.get("implementation_id")), []).append(record)

        def evidence(implementation: dict) -> dict[str, object]:
            reference = str(implementation.get("reference_id") or "")
            row = files.get(reference)
            return {
                "implementation_id": str(implementation.get("implementation_id")),
                "reference_type": implementation.get("reference_type"),
                "path": row["path"] if row else None,
                "content_hash": (row["content_hash"][:12] if row and row["content_hash"] else None),
                "file_status": row["status"] if row else "missing",
                "observed_meaning": implementation.get("observed_meaning"),
                "provenance": implementation.get("provenance"),
            }

        module_rows: list[dict[str, object]] = []
        bound: set[str] = set()
        for module in modules:
            module_id = str(module["module_id"])
            relations = semantic.relations_for("module", module_id)
            goal_ids = [rel.target_id for rel in relations if rel.relation_type == "implements"]
            realized = [rel.target_id for rel in relations if rel.relation_type == "realized_by"]
            depends = [
                {"target": rel.target_id, "rationale": rel.rationale}
                for rel in relations if rel.relation_type == "depends_on"
            ]
            impls = []
            for implementation_id in realized:
                bound.add(implementation_id)
                implementation = impl_by_id.get(implementation_id)
                if implementation is None:
                    continue
                impls.append({
                    **evidence(implementation),
                    "drift": drift_by_impl.get(implementation_id, []),
                })
            module_rows.append({
                "module_id": module_id,
                "name": module.get("name"),
                "function": module.get("function"),
                "goal_ids": goal_ids,
                "provenance": module.get("provenance"),
                "owner": owners.get(module_id),
                "created_by": module.get("created_by"),
                "updated_at": module.get("updated_at"),
                "state": module.get("state"),
                "tags": [str(tag.get("tag")) for tag in semantic.tags_for("module", module_id)],
                "annotations": [
                    str(item.get("meaning")) for item in semantic.annotations_for("module", module_id)
                ],
                "implementations": impls,
                "depends_on": depends,
            })

        unbound = [
            evidence(implementation) for implementation_id, implementation in impl_by_id.items()
            if implementation_id not in bound
        ]
        goal_by_id = {
            str(goal["goal_id"]): {
                "goal_id": str(goal["goal_id"]),
                "title": goal.get("title"),
                "description": goal.get("description"),
                "provenance": goal.get("provenance"),
                "owner": owners.get(str(goal["goal_id"])),
            }
            for goal in goals
        }
        by_provenance: dict[str, int] = {}
        for row in [*module_rows, *goal_by_id.values()]:
            key = str(row.get("provenance") or "未知")
            by_provenance[key] = by_provenance.get(key, 0) + 1
        pending_drift = [
            record for record in drift_by_impl.values()
            for item in record if item.get("state") == "review_required"
        ]
        problem = None
        if problems:
            first = problems[0]
            problem = {
                "problem_id": str(first.get("problem_id")),
                "title": first.get("title"),
                "description": first.get("description"),
                "provenance": first.get("provenance"),
                "owner": owners.get(str(first.get("problem_id"))),
            }
        return {
            "project_id": project_id,
            "problem": problem,
            "goals": list(goal_by_id.values()),
            "modules": module_rows,
            "unbound_implementations": unbound,
            "summary": {
                "goals": len(goal_by_id),
                "modules": len(module_rows),
                "modules_without_evidence": sum(1 for row in module_rows if not row["implementations"]),
                "implementations": len(impl_by_id),
                "unbound_implementations": len(unbound),
                "pending_drift": len(pending_drift),
                "by_provenance": by_provenance,
            },
        }

    def system_logs(
        self, limit: int = 100, level: str | None = None, component: str | None = None,
    ) -> dict[str, object]:
        if self.config is not None and getattr(self.config, "logs_dir", None) is not None:
            logs_dir = self.config.logs_dir
        elif self.workspace_root is not None:
            logs_dir = self.workspace_root / "LOGS"
        else:
            logs_dir = Path("LOGS")
        return {
            "logs": read_recent_events(logs_dir, limit=limit, level=level, component=component),
            "path": str(log_path(logs_dir)),
            "limit": limit,
            "level": level,
            "component": component,
        }

    def system_overview(self) -> dict[str, object]:
        return {
            "database": {
                "path": str(self.index.database.path),
                "schema_version": self._scalar(
                    "SELECT value FROM metadata WHERE key = 'schema_version'"
                ),
            },
            "projects": self._count("projects"),
            "files": {
                "active": self._scalar(
                    "SELECT COUNT(*) FROM files WHERE status = 'active'"
                ),
                "deleted": self._scalar(
                    "SELECT COUNT(*) FROM files WHERE status = 'deleted'"
                ),
                "total": self._count("files"),
            },
            "symbols": self._count("symbols"),
            "relations": self._count("relations"),
            "semantic": self._semantic_counts(),
            "audit": {
                "operations": self._count("operation_log"),
                "tokens": self._count("token_audit"),
                "decisions": self._count("decision_log"),
                "changes": self._count("change_log"),
            },
            "scans": {
                "runs": self._count("index_runs"),
                "failed": self._scalar(
                    "SELECT COUNT(*) FROM index_runs WHERE status = 'failed'"
                ),
                "warnings": self._count("scan_warnings"),
            },
            "gateway": {
                "sessions": self._count("gateway_sessions"),
                "usage_rows": self._count("gateway_usage"),
                "file_reads": self._count("gateway_file_usage"),
            },
        }

    def system_health(self) -> dict[str, object]:
        issues = MaintenanceService(self.index.database.connection).check()
        counts = {
            "projects": self._count("projects"),
            "files_active": self._scalar(
                "SELECT COUNT(*) FROM files WHERE status = 'active'"
            ),
            "files_deleted": self._scalar(
                "SELECT COUNT(*) FROM files WHERE status = 'deleted'"
            ),
            "symbols": self._count("symbols"),
            "relations": self._count("relations"),
            "semantic_objects": sum(
                self._count(table) for table in (
                    "semantic_problems", "semantic_goals", "semantic_modules", "semantic_implementations"
                )
            ),
        }
        counts["issues"] = len(issues)
        return {"issues": issues, "counts": counts}

    def system_audit(self, limit: int = 50) -> dict[str, object]:
        limit = max(1, min(int(limit), 500))
        result: dict[str, object] = {}
        for key, (table, column) in _AUDIT_TABLES.items():
            if not self._table_exists(table):
                result[key] = []
                continue
            rows = self.index.database.connection.execute(
                f"SELECT * FROM {table} ORDER BY {column} DESC LIMIT ?", (limit,)
            ).fetchall()
            result[key] = [dict(row) for row in rows]
        return result

    def system_status(self) -> dict[str, object]:
        workspace = {
            "root_path": str(self.workspace_root) if self.workspace_root else None,
            "name": getattr(self.config, "name", None) if self.config else None,
            "phase": getattr(self.config, "phase", None) if self.config else None,
        }
        database = {
            "path": str(self.index.database.path),
            "schema_version": self._scalar(
                "SELECT value FROM metadata WHERE key = 'schema_version'"
            ),
            "exists": self.index.database.path.exists(),
        }
        rows = self.index.database.connection.execute(
            "SELECT project_id, name, root_path, created_at, updated_at "
            "FROM projects ORDER BY project_id"
        ).fetchall()
        return {
            "workspace": workspace,
            "database": database,
            "projects": [self._project_view(row) for row in rows],
        }

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _is_file_descriptor(described: dict[str, object]) -> bool:
        return "symbol_id" not in described and "current_path" in described

    def _object_semantic(
        self, project_id: str, object_id: str, described: dict[str, object]
    ) -> dict[str, object] | None:
        if "symbol_id" in described:
            reference_type = "symbol"
        elif self._is_file_descriptor(described):
            reference_type = "file"
        else:
            return None
        implementations = []
        try:
            candidates = self.semantic.list_objects("implementation", limit=1000)
        except TypeError:
            candidates = self.semantic.list_objects("implementation")
        for candidate in candidates:
            data = self._object_view(candidate)
            if data.get("reference_type") != reference_type:
                continue
            if str(data.get("reference_id")) != str(object_id):
                continue
            if data.get("project_id") not in (None, project_id):
                continue
            implementations.append(self._implementation_context(data))
        if not implementations:
            return None
        result: dict[str, object] = {"implementations": implementations}
        module_meanings: list[dict[str, object]] = []
        for implementation in implementations:
            module_meanings.extend(implementation.get("module_meanings", []))
        if module_meanings:
            result["module_meanings"] = module_meanings
        return result

    def _implementation_context(self, data: dict[str, object]) -> dict[str, object]:
        implementation_id = str(data.get("implementation_id"))
        context = dict(data)
        context["relations"] = [
            self._relation_view(row)
            for row in self.semantic.relations_for("implementation", implementation_id)
        ]
        context["annotations"] = [
            self._annotation_view(row)
            for row in self.semantic.annotations_for("implementation", implementation_id)
        ]
        context["history"] = [
            self._as_dict(row)
            for row in self.semantic.history("implementation", implementation_id)
        ]
        try:
            context["tags"] = [
                self._tag_view(row)
                for row in self.semantic.tags_for("implementation", implementation_id)
            ]
        except Exception:
            context["tags"] = []
        module_meanings = []
        for relation in context["relations"]:
            if relation.get("source_type") != "module":
                continue
            if relation.get("relation_type") not in {"realized_by", "implements"}:
                continue
            try:
                module_meanings.append(
                    self.semantic.get_module_meaning(str(relation["source_id"]))
                )
            except Exception:
                continue
        if module_meanings:
            context["module_meanings"] = module_meanings
        return context

    def _status(self, project_id: str) -> dict[str, object]:
        status = dict(self.index.status(project_id))
        counts = self._counts(project_id)
        status.setdefault("active_files", counts["files"])
        status.setdefault("deleted_files", self._scalar(
            "SELECT COUNT(*) FROM files WHERE project_id = ? AND status = 'deleted'",
            (project_id,),
        ))
        return status

    def _counts(self, project_id: str) -> dict[str, int]:
        return {
            "files": int(self._scalar(
                "SELECT COUNT(*) FROM files WHERE project_id = ? AND status = 'active'",
                (project_id,),
            )),
            "symbols": int(self._scalar(
                "SELECT COUNT(*) FROM symbols WHERE project_id = ?", (project_id,)
            )),
            "relations": int(self._scalar(
                "SELECT COUNT(*) FROM relations WHERE project_id = ?", (project_id,)
            )),
        }

    def _project_view(self, project: Any) -> dict[str, object]:
        data = self._as_dict(project)
        project_id = str(data["project_id"])
        return {
            "project_id": project_id,
            "name": data["name"],
            "root_path": str(data["root_path"]),
            "created_at": data["created_at"],
            "updated_at": data["updated_at"],
            "status": self._status(project_id),
            "counts": self._counts(project_id),
        }

    def _semantic_counts(self) -> dict[str, int]:
        return {key: self._count(table) for key, table in _SEMANTIC_TABLES.items()}

    def _assert_semantic_scope(self, project_id: str, object_type: str, object_id: str) -> None:
        self._assert_project(project_id)
        if not object_id:
            raise ValueError("object_id 不能为空")
        if not self.semantic.object_belongs_to_project(project_id, object_type, object_id):
            raise KeyError("语义对象不属于当前项目")

    def _assert_project(self, project_id: str) -> None:
        if not project_id:
            raise ValueError("project_id 不能为空")
        self.index.get_project(project_id)

    def _scalar(self, sql: str, params: tuple[object, ...] = ()) -> Any:
        table = self._sql_table(sql)
        if table and not self._table_exists(table):
            return 0
        row = self.index.database.connection.execute(sql, params).fetchone()
        return row[0] if row is not None else 0

    def _count(self, table: str) -> int:
        if not self._table_exists(table):
            return 0
        return int(self._scalar(f"SELECT COUNT(*) FROM {table}"))

    def _table_exists(self, table: str) -> bool:
        row = self.index.database.connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
        ).fetchone()
        return row is not None

    @staticmethod
    def _sql_table(sql: str) -> str | None:
        match = re.search(r"\bFROM\s+([A-Za-z_][A-Za-z0-9_]*)", sql)
        return match.group(1) if match else None

    @staticmethod
    def _as_dict(value: Any) -> dict[str, Any]:
        if isinstance(value, dict):
            return dict(value)
        if hasattr(value, "__dict__"):
            return dict(value.__dict__)
        if hasattr(value, "keys"):
            return {key: value[key] for key in value.keys()}
        return dict(value)

    def _object_view(self, value: Any) -> dict[str, Any]:
        data = getattr(value, "data", None)
        if isinstance(data, dict):
            result = {
                "object_type": getattr(value, "object_type", None),
                "object_id": getattr(value, "object_id", None),
            }
            result.update(data)
            return result
        return self._as_dict(value)

    def _relation_view(self, value: Any) -> dict[str, Any]:
        return self._as_dict(value)

    @staticmethod
    def _tag_view(row: Any) -> dict[str, Any]:
        data = ConsoleService._as_dict(row)
        data.setdefault("actor", data.get("created_by"))
        return data

    @staticmethod
    def _annotation_view(row: Any) -> dict[str, Any] | None:
        if row is None:
            return None
        data = ConsoleService._as_dict(row)
        data.setdefault("actor", data.get("created_by"))
        data.setdefault("review_required", str(data.get("state", "active")) != "active")
        return data

    @staticmethod
    def _hit_view(row: Any) -> dict[str, Any]:
        data = ConsoleService._as_dict(row)
        data.setdefault("object_type", data.get("type"))
        data.setdefault("object_id", data.get("id"))
        data.setdefault("title", data.get("name"))
        data.setdefault("score", 0.0)
        data.setdefault("reason", "")
        data.setdefault("snippet", "")
        return data

    @staticmethod
    def _object_type(value: Any) -> str:
        if not isinstance(value, str) or value not in OBJECT_TYPES:
            raise ValueError("object_type 必须是 problem|goal|module|implementation")
        return value

    @staticmethod
    def _required_id(value: Any) -> str:
        if value is None or not str(value).strip():
            raise ValueError("object_id 不能为空")
        return str(value).strip()

    @staticmethod
    def _text(
        body: dict[str, object], key: str, default: str = "", required: bool = False
    ) -> str:
        value = body.get(key, default)
        if value is None:
            value = default
        if not isinstance(value, str):
            raise ValueError(f"{key} 必须是字符串")
        if required and not value.strip():
            raise ValueError(f"{key} 不能为空")
        return value

    @staticmethod
    def _optional_text(body: dict[str, object], key: str) -> str | None:
        if key not in body or body.get(key) is None:
            return None
        value = body.get(key)
        if not isinstance(value, str):
            raise ValueError(f"{key} 必须是字符串")
        return value

    @classmethod
    def _first_text(
        cls, body: dict[str, object], *keys: str, required: bool = False
    ) -> str:
        for key in keys:
            if key in body and body.get(key) is not None:
                return cls._text(body, key, required=required)
        if required:
            raise ValueError(f"{keys[0]} 不能为空")
        return ""

    @staticmethod
    def _actor(body: dict[str, object]) -> str:
        for key in ("actor", "created_by"):
            value = body.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return "AI"

    @staticmethod
    def _int(value: Any, field: str) -> int:
        if isinstance(value, bool):
            raise ValueError(f"{field} 必须是整数")
        try:
            return int(str(value))
        except (TypeError, ValueError) as error:
            raise ValueError(f"{field} 必须是整数") from error

    @staticmethod
    def _require(response: Any) -> Any:
        if not response.ok:
            raise ValueError(response.error or "Gateway request failed")
        return response.data
