"""Workspace Kernel Phase 1 public facade.

WorkspaceKernel wraps the existing Index, Semantic, ownership and impact
services without rewriting them.
"""

from __future__ import annotations

from typing import Any

from CORE.common.logging import log_event
from CORE.index.database import IndexDatabase
from CORE.index.service import IndexService
from CORE.semantic.service import SemanticService

from .dispatcher import CommandDispatcher
from .event import event_view
from .impact import ImpactService
from .module_planner import ModulePlanner, ModulePlannerConfig
from .project_uml import ProjectUmlService
from .ownership import OwnershipService


class WorkspaceKernel:
    """Minimal command / event / ownership / impact facade."""

    def __init__(self, database: IndexDatabase) -> None:
        self.database = database
        self.connection = database.connection
        self.index = IndexService(database)
        self.semantic = SemanticService(database)
        self.ownership_service = OwnershipService(database)
        self.impact_service = ImpactService(database, semantic=self.semantic)
        self.module_planner = ModulePlanner(database, index=self.index, semantic=self.semantic)
        self.uml_service = ProjectUmlService(
            database, index=self.index, semantic=self.semantic, planner=self.module_planner
        )
        self.dispatcher = CommandDispatcher(
            database,
            semantic=self.semantic,
            index=self.index,
            ownership=self.ownership_service,
        )

    def execute(self, payload: dict[str, Any]) -> dict[str, Any]:
        result = self.dispatcher.execute(payload)
        log_event(
            "kernel",
            "command",
            operation=str(payload.get("operation") or ""),
            actor=str(payload.get("actor") or ""),
            project_id=payload.get("project_id"),
            status=result.get("status"),
            command_id=result.get("command_id"),
            target=result.get("target"),
            error=result.get("error") if not result.get("ok") else None,
        )
        return result

    def events(self, project_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        try:
            limit_value = int(limit)
        except (TypeError, ValueError):
            raise ValueError("limit must be a positive integer") from None
        if limit_value < 1:
            raise ValueError("limit must be a positive integer")
        limit_value = min(limit_value, 500)
        sql = "SELECT * FROM workspace_events"
        parameters: list[Any] = []
        if project_id is not None:
            sql += " WHERE project_id = ?"
            parameters.append(str(project_id))
        sql += " ORDER BY rowid DESC LIMIT ?"
        parameters.append(limit_value)
        rows = self.connection.execute(sql, parameters).fetchall()
        return [event_view(row) for row in rows]

    def impact(self, project_id: str, object_type: str, object_id: str) -> list[dict[str, Any]]:
        return self.impact_service.impact(project_id, object_type, object_id)

    def ownership(
        self, object_type: str, object_id: str, project_id: str | None = None,
    ) -> dict[str, Any] | None:
        return self.ownership_service.current_owner(object_type, object_id)

    def _existing_module_file_sets(self) -> dict[str, set[str]]:
        symbols = {
            str(row["symbol_id"]): str(row["file_id"])
            for row in self.connection.execute("SELECT symbol_id, file_id FROM symbols").fetchall()
        }
        result: dict[str, set[str]] = {}
        rows = self.connection.execute(
            "SELECT sr.source_id AS module_id, si.reference_type, si.reference_id "
            "FROM semantic_relations sr JOIN semantic_implementations si "
            "ON si.implementation_id = sr.target_id "
            "WHERE sr.source_type = 'module' AND sr.relation_type = 'realized_by' "
            "AND sr.target_type = 'implementation' AND sr.state = 'active' "
            "AND NOT EXISTS (SELECT 1 FROM semantic_relations superseding "
            "WHERE superseding.supersedes_relation_id = sr.relation_id) "
            "AND si.state <> 'deprecated'",
        ).fetchall()
        for row in rows:
            reference_type = str(row["reference_type"])
            reference_id = str(row["reference_id"])
            file_id = reference_id if reference_type == "file" else symbols.get(reference_id)
            if file_id:
                result.setdefault(str(row["module_id"]), set()).add(file_id)
        return result

    def project_uml(self, project_id: str, max_nodes: int = 24) -> dict[str, Any]:
        """Return Chinese, path-aware UML view models for one project."""

        return self.uml_service.build(project_id, max_nodes=max_nodes)

    def propose_modules(
        self,
        project_id: str,
        *,
        path_prefixes: list[str] | None = None,
        include_tests: bool | None = None,
        max_files_per_module: int = 6,
        target_lines_per_module: int = 1500,
        max_lines_per_module: int = 2000,
        max_tokens_per_module: int = 30000,
        resolution: float = 1.0,
    ) -> dict[str, Any]:
        """Return a read-only module-boundary proposal from existing facts."""

        config = ModulePlannerConfig(
            max_files_per_module=max_files_per_module,
            target_lines_per_module=target_lines_per_module,
            max_lines_per_module=max_lines_per_module,
            max_tokens_per_module=max_tokens_per_module,
            resolution=resolution,
        )
        result = self.module_planner.propose(
            project_id,
            path_prefixes=path_prefixes,
            include_tests=include_tests,
            config=config,
        )
        log_event(
            "module_planner",
            "proposal",
            project_id=project_id,
            node_count=result["summary"]["node_count"],
            edge_count=result["summary"]["edge_count"],
            module_count=result["summary"]["module_count"],
            modularity=result["summary"]["modularity"],
            over_limit_modules=result["summary"]["over_limit_modules"],
        )
        return result

    def materialize_module_proposals(
        self,
        project_id: str,
        *,
        actor: str = "ModuleBoundaryAgent",
        reason: str = "Agent 根据模块边界建议自动声明语义模块",
        goal_id: str | None = None,
        goal_title: str | None = None,
        path_prefixes: list[str] | None = None,
        include_tests: bool | None = None,
        max_files_per_module: int = 6,
        target_lines_per_module: int = 1500,
        max_lines_per_module: int = 2000,
        max_tokens_per_module: int = 30000,
        resolution: float = 1.0,
    ) -> dict[str, Any]:
        """Propose boundaries and let an Agent persist them through Kernel commands.

        The planner itself stays read-only.  This method is the explicit
        Agent-facing materialization step: it creates/reuses a Goal, declares
        the proposed semantic Modules, binds implementation files, and then
        derives module-to-module dependencies from the existing import graph.
        Existing semantic modules with the same name are skipped rather than
        duplicated.
        """

        actor = str(actor or "").strip()
        reason = str(reason or "").strip()
        if not actor:
            raise ValueError("actor must not be empty")
        if not reason:
            raise ValueError("reason must not be empty")

        proposal = self.propose_modules(
            project_id,
            path_prefixes=path_prefixes,
            include_tests=include_tests,
            max_files_per_module=max_files_per_module,
            target_lines_per_module=target_lines_per_module,
            max_lines_per_module=max_lines_per_module,
            max_tokens_per_module=max_tokens_per_module,
            resolution=resolution,
        )
        modules = proposal.get("modules") or []
        if not modules:
            raise ValueError("module proposal is empty; nothing to materialize")

        created_goal: dict[str, Any] | None = None
        effective_goal_id = str(goal_id or "").strip() or None

        existing_names = {
            str(row[0])
            for row in self.connection.execute(
                "SELECT name FROM semantic_modules WHERE state <> 'deprecated'"
            ).fetchall()
        }
        existing_files = self._existing_module_file_sets()
        module_specs: list[dict[str, Any]] = []
        skipped_existing: list[dict[str, Any]] = []
        used_names: set[str] = set(existing_names)
        seen_file_sets: set[frozenset[str]] = set()
        for module in modules:
            base_name = str(module.get("suggested_name") or module["module_key"]).strip()
            file_ids = {str(file_id) for file_id in (module.get("file_ids") or [])}
            signature = frozenset(file_ids)
            if signature and signature in seen_file_sets:
                skipped_existing.append({
                    "module_key": module["module_key"],
                    "name": base_name,
                    "reason": "duplicate implementation file set within this proposal",
                    "duplicate_of": "same proposal batch",
                })
                continue
            duplicate = None
            for existing_id, existing_set in existing_files.items():
                if not signature or not existing_set:
                    continue
                intersection = len(signature & existing_set)
                if intersection > 0:
                    duplicate = existing_id
                    break
            if duplicate is not None:
                skipped_existing.append({
                    "module_key": module["module_key"],
                    "name": base_name,
                    "reason": "implementation file set overlaps an existing module; existing modules are left unchanged",
                    "duplicate_of": duplicate,
                    "overlap_file_count": len(signature & existing_files[duplicate]),
                })
                continue
            if base_name in existing_names:
                skipped_existing.append({
                    "module_key": module["module_key"],
                    "name": base_name,
                    "reason": "semantic module with the same name already exists",
                })
                continue
            name = base_name
            if name in used_names:
                name = f"{base_name} [{module['module_key']}]"
            used_names.add(name)
            if signature:
                seen_file_sets.add(signature)
            rationale = " ".join(str(item) for item in (module.get("rationale") or []) if item)
            implementations = [
                {
                    "reference_type": "file",
                    "reference_id": file["path"],
                    "observed_meaning": module.get("responsibility") or name,
                    "rationale": rationale or "implementation file selected by deterministic module boundary proposal",
                    "trigger": "module boundary proposal",
                    "gap": "directory or file boundaries do not fully reflect the relation graph",
                    "response": "bind the implementation to the proposed semantic module",
                }
                for file in module.get("files") or []
            ]
            module_specs.append({
                "name": name,
                "function": module.get("responsibility") or name,
                "goal_id": effective_goal_id,
                "rationale": rationale or "deterministic module boundary proposal",
                "trigger": "代码关系图聚类与规模约束",
                "gap": "目录或文件边界与真实关系图不完全一致",
                "response": "按建议边界声明语义模块并绑定实现文件",
                "implementations": implementations,
            })

        if module_specs and effective_goal_id is None:
            summary = proposal["summary"]
            goal_result = self.execute({
                "actor": actor,
                "actor_kind": "AI",
                "operation": "create_goal",
                "project_id": project_id,
                "reason": reason,
                "parameters": {
                    "title": goal_title or f"模块边界治理：{project_id}",
                    "description": (
                        "由模块边界建议器基于代码关系图生成；"
                        f"节点 {summary['node_count']}，关系边 {summary['edge_count']}，"
                        f"候选模块 {summary['module_count']}，模块度 {summary['modularity']}。"
                    ),
                },
            })
            if not goal_result.get("ok"):
                raise ValueError(f"create_goal rejected: {goal_result.get('error')}")
            effective_goal_id = str(goal_result["target"])
            created_goal = goal_result
            for spec in module_specs:
                spec["goal_id"] = effective_goal_id

        declaration: dict[str, Any] | None = None
        if module_specs:
            declaration = self.execute({
                "actor": actor,
                "actor_kind": "AI",
                "operation": "declare_modules",
                "project_id": project_id,
                "reason": reason,
                "parameters": {
                    "goal_id": effective_goal_id,
                    "modules": module_specs,
                },
            })
            if not declaration.get("ok"):
                raise ValueError(f"declare_modules rejected: {declaration.get('error')}")

        derived_relations: dict[str, Any] | None = None
        if declaration is not None:
            derived_relations = self.execute({
                "actor": actor,
                "actor_kind": "AI",
                "operation": "derive_module_relations",
                "project_id": project_id,
                "reason": reason,
                "parameters": {},
            })

        result = {
            "ok": True,
            "project_id": project_id,
            "goal_id": effective_goal_id,
            "created_goal": created_goal,
            "proposal_summary": proposal["summary"],
            "declared_count": len(module_specs),
            "skipped_existing_count": len(skipped_existing),
            "skipped_existing": skipped_existing,
            "declaration": declaration,
            "derived_relations": derived_relations,
            "warnings": proposal.get("warnings") or [],
        }
        log_event(
            "module_planner",
            "materialized",
            project_id=project_id,
            goal_id=effective_goal_id,
            declared_count=result["declared_count"],
            skipped_existing_count=result["skipped_existing_count"],
        )
        return result
