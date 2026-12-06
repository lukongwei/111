"""Workspace Kernel command dispatcher.

The dispatcher adapts commands to the existing IndexService / SemanticService
and records append-only commands, events and ownership history.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
import json
from typing import Any, Callable

from CORE.index.database import IndexDatabase
from CORE.index.service import IndexService
from CORE.semantic.models import SemanticObject, SemanticRelation
from CORE.semantic.service import SemanticService

from .command import COMMAND_OPERATIONS
from .event import event_view
from .ownership import OWNED_OBJECT_TYPES, OwnershipService


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


class CommandDispatcher:
    """Execute Workspace Kernel commands and persist their history."""

    def __init__(
        self,
        database: IndexDatabase,
        semantic: SemanticService | None = None,
        index: IndexService | None = None,
        ownership: OwnershipService | None = None,
    ) -> None:
        self.database = database
        self.connection = database.connection
        self.semantic = semantic or SemanticService(database)
        self.index = index or IndexService(database)
        self.ownership = ownership or OwnershipService(database)
        self._handlers: dict[str, Callable[..., dict[str, Any]]] = {
            "create_goal": self._create_goal,
            "update_goal": self._update_goal,
            "delete_goal": self._delete_goal,
            "create_module": self._create_module,
            "update_module": self._update_module,
            "delete_module": self._delete_module,
            "create_implementation": self._create_implementation,
            "bind_implementation": self._bind_implementation,
            "create_relation": self._create_relation,
            "declare_module": self._declare_module,
            "declare_modules": self._declare_modules,
            "derive_module_relations": self._derive_module_relations,
            "change_ownership": self._change_ownership,
            "transfer_project_ownership": self._transfer_project_ownership,
            "record_file_change": self._record_file_change,
            "record_file_changes": self._record_file_changes,
            "sync_after_commit": self._sync_after_commit,
        }

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def execute(self, payload: Any) -> dict[str, Any]:
        if not isinstance(payload, dict):
            return {
                "ok": False,
                "command_id": None,
                "status": "rejected",
                "operation": None,
                "target": None,
                "event": None,
                "data": None,
                "error": "TypeError: command payload must be a mapping",
            }

        operation = str(payload.get("operation") or "").strip()
        actor = str(payload.get("actor") or "").strip()
        reason_value = payload.get("reason")
        reason = "" if reason_value is None else str(reason_value).strip()
        project_value = payload.get("project_id")
        project_id = str(project_value).strip() if project_value is not None and str(project_value).strip() else None
        parameters_value = payload.get("parameters")
        parameters = parameters_value if isinstance(parameters_value, dict) else {}
        actor_kind_hint = payload.get("actor_kind")
        if actor_kind_hint is None and isinstance(parameters, dict):
            actor_kind_hint = parameters.get("actor_kind")

        command_id: str | None = None
        try:
            with self.database.transaction():
                command_id = self._next_id("workspace_command", "CMD")
                if operation not in COMMAND_OPERATIONS:
                    raise ValueError(f"unsupported operation: {operation or '<empty>'}")
                if not actor:
                    raise ValueError("actor must not be empty")
                if not isinstance(parameters_value, dict):
                    raise ValueError("parameters must be a mapping")
                if not reason:
                    raise ValueError("reason must not be empty")
                actor_kind = self.ownership.ensure_actor(actor, actor_kind_hint)
                if project_id is not None:
                    self._project_exists(project_id)
                handler = self._handlers[operation]
                session_value = payload.get("session")
                if session_value is not None:
                    if not isinstance(session_value, str) or not session_value.strip():
                        raise ValueError("session 必须是非空字符串")
                    session_value = session_value.strip()[:120]
                with self.ownership.session_scope(session_value):
                    outcome = handler(actor, actor_kind, project_id, parameters, reason, command_id)
                event_project = outcome.get("project_id")
                self._insert_command(
                    command_id=command_id,
                    project_id=event_project,
                    actor=actor,
                    operation=operation,
                    target_type=outcome.get("target_type"),
                    target_id=outcome.get("target_id"),
                    parameters=parameters,
                    reason=reason,
                    status="accepted",
                    error=None,
                )
                event = self._append_event(
                    command_id=command_id,
                    project_id=event_project,
                    event_type=str(outcome["event_type"]),
                    actor=actor,
                    object_type=outcome.get("target_type"),
                    object_id=outcome.get("target_id"),
                    payload=outcome.get("event_payload") or {},
                )
            return {
                "ok": True,
                "command_id": command_id,
                "status": "accepted",
                "operation": operation,
                "target": outcome.get("target_id"),
                "event": event,
                "data": outcome.get("data"),
                "error": None,
            }
        except Exception as error:  # noqa: BLE001 - all command failures become rejections
            message = self._error_message(error)
            try:
                with self.database.transaction():
                    command_id = self._next_id("workspace_command", "CMD")
                    self._insert_command(
                        command_id=command_id,
                        project_id=project_id,
                        actor=actor,
                        operation=operation,
                        target_type=None,
                        target_id=None,
                        parameters=parameters if isinstance(parameters, dict) else {},
                        reason=reason,
                        status="rejected",
                        error=message,
                    )
            except Exception:
                pass
            return {
                "ok": False,
                "command_id": command_id,
                "status": "rejected",
                "operation": operation or None,
                "target": None,
                "event": None,
                "data": None,
                "error": message,
            }

    # ------------------------------------------------------------------
    # Goal handlers
    # ------------------------------------------------------------------

    def _create_goal(self, actor, actor_kind, project_id, parameters, reason, command_id) -> dict[str, Any]:
        title = self._required(parameters, "title", "name")
        description = self._optional(parameters, "description", "summary", default=title)
        effective_project = self._resolve_project(project_id, parameters)
        provenance = self._provenance(actor_kind, parameters)
        goal = self.semantic.create_goal(
            title, description, provenance=provenance, created_by=actor, project_id=effective_project,
        )
        self.ownership.record_ownership(
            "goal", goal.object_id, owner=actor, assigned_by=actor, reason=reason, command_id=command_id,
        )
        data = self._object_data(goal)
        return {
            "project_id": effective_project,
            "target_type": "goal",
            "target_id": goal.object_id,
            "data": data,
            "event_type": "GoalCreated",
            "event_payload": {
                "goal_id": goal.object_id,
                "title": data.get("title"),
                "description": data.get("description"),
                "provenance": data.get("provenance"),
                "state": data.get("state"),
                "project_id": effective_project,
            },
        }

    def _update_goal(self, actor, actor_kind, project_id, parameters, reason, command_id) -> dict[str, Any]:
        goal_id = self._required(parameters, "goal_id", "object_id", "id")
        changes = self._changes(parameters, {"title", "description"})
        self.ownership.require_owner("goal", goal_id, actor, actor_kind)
        before = self._object_data(self.semantic.get("goal", goal_id))
        effective_project = self._resolve_project(project_id, parameters, ("goal", goal_id))
        goal = self.semantic.revise(
            "goal", goal_id, changes, provenance=self._provenance(actor_kind, parameters),
            actor=actor, rationale=reason,
        )
        data = self._object_data(goal)
        return {
            "project_id": effective_project,
            "target_type": "goal",
            "target_id": goal_id,
            "data": data,
            "event_type": "GoalUpdated",
            "event_payload": {
                "goal_id": goal_id,
                "changes": changes,
                "before": before,
                "after": data,
                "project_id": effective_project,
            },
        }

    def _delete_goal(self, actor, actor_kind, project_id, parameters, reason, command_id) -> dict[str, Any]:
        goal_id = self._required(parameters, "goal_id", "object_id", "id")
        self.ownership.require_owner("goal", goal_id, actor, actor_kind)
        effective_project = self._resolve_project(project_id, parameters, ("goal", goal_id))
        self.semantic.set_state(
            "goal", goal_id, "deprecated", provenance=self._provenance(actor_kind, parameters),
            actor=actor, rationale=reason,
        )
        data = self._object_data(self.semantic.get("goal", goal_id))
        return {
            "project_id": effective_project,
            "target_type": "goal",
            "target_id": goal_id,
            "data": data,
            "event_type": "GoalDeprecated",
            "event_payload": {
                "goal_id": goal_id,
                "state": "deprecated",
                "project_id": effective_project,
            },
        }

    # ------------------------------------------------------------------
    # Module handlers
    # ------------------------------------------------------------------

    def _create_module(self, actor, actor_kind, project_id, parameters, reason, command_id) -> dict[str, Any]:
        name = self._required(parameters, "name", "title", "module_name")
        function = self._required(parameters, "function", "description")
        goal_id = self._required(parameters, "goal_id", "primary_goal_id")
        rationale, trigger, gap, response = self._reason_fields(parameters, reason)
        effective_project = self._resolve_project(project_id, parameters, ("goal", goal_id))
        provenance = self._provenance(actor_kind, parameters)
        module = self.semantic.create_module(
            name, function, goal_id, rationale, trigger, gap, response,
            provenance=provenance, created_by=actor, project_id=effective_project,
        )
        self.ownership.record_ownership(
            "module", module.object_id, owner=actor, assigned_by=actor, reason=reason, command_id=command_id,
        )
        data = self._object_data(module)
        return {
            "project_id": effective_project,
            "target_type": "module",
            "target_id": module.object_id,
            "data": data,
            "event_type": "ModuleCreated",
            "event_payload": {
                "module_id": module.object_id,
                "goal_id": data.get("primary_goal_id"),
                "name": data.get("name"),
                "function": data.get("function"),
                "primary_goal_id": data.get("primary_goal_id"),
                "provenance": data.get("provenance"),
                "state": data.get("state"),
                "project_id": effective_project,
            },
        }

    def _update_module(self, actor, actor_kind, project_id, parameters, reason, command_id) -> dict[str, Any]:
        module_id = self._required(parameters, "module_id", "object_id", "id")
        changes = self._changes(parameters, {"name", "function"})
        self.ownership.require_owner("module", module_id, actor, actor_kind)
        before = self._object_data(self.semantic.get("module", module_id))
        effective_project = self._resolve_project(project_id, parameters, ("module", module_id))
        module = self.semantic.revise(
            "module", module_id, changes, provenance=self._provenance(actor_kind, parameters),
            actor=actor, rationale=reason,
        )
        data = self._object_data(module)
        return {
            "project_id": effective_project,
            "target_type": "module",
            "target_id": module_id,
            "data": data,
            "event_type": "ModuleUpdated",
            "event_payload": {
                "module_id": module_id,
                "changes": changes,
                "before": before,
                "after": data,
                "project_id": effective_project,
            },
        }

    def _delete_module(self, actor, actor_kind, project_id, parameters, reason, command_id) -> dict[str, Any]:
        module_id = self._required(parameters, "module_id", "object_id", "id")
        self.ownership.require_owner("module", module_id, actor, actor_kind)
        effective_project = self._resolve_project(project_id, parameters, ("module", module_id))
        self.semantic.set_state(
            "module", module_id, "deprecated", provenance=self._provenance(actor_kind, parameters),
            actor=actor, rationale=reason,
        )
        data = self._object_data(self.semantic.get("module", module_id))
        return {
            "project_id": effective_project,
            "target_type": "module",
            "target_id": module_id,
            "data": data,
            "event_type": "ModuleDeprecated",
            "event_payload": {
                "module_id": module_id,
                "state": "deprecated",
                "project_id": effective_project,
            },
        }

    # ------------------------------------------------------------------
    # Implementation handlers
    # ------------------------------------------------------------------

    def _create_implementation(self, actor, actor_kind, project_id, parameters, reason, command_id) -> dict[str, Any]:
        reference_type = self._required(parameters, "reference_type")
        reference_id = self._required(parameters, "reference_id", "target_id")
        observed_meaning = self._optional(
            parameters, "observed_meaning", "meaning", "description", default=reason,
        )
        effective_project = self._resolve_project(project_id, parameters)
        if effective_project is None and reference_type in {"file", "symbol"}:
            effective_project = self._reference_project(reference_type, reference_id)
        implementation = self.semantic.create_implementation(
            reference_type, reference_id, observed_meaning,
            project_id=effective_project, created_by=actor,
        )
        self.ownership.record_ownership(
            "implementation", implementation.object_id, owner=actor, assigned_by=actor,
            reason=reason, command_id=command_id,
        )
        data = self._object_data(implementation)
        return {
            "project_id": effective_project,
            "target_type": "implementation",
            "target_id": implementation.object_id,
            "data": data,
            "event_type": "ImplementationCreated",
            "event_payload": {
                "implementation_id": implementation.object_id,
                "reference_type": data.get("reference_type"),
                "reference_id": data.get("reference_id"),
                "observed_meaning": data.get("observed_meaning"),
                "state": data.get("state"),
                "project_id": effective_project,
            },
        }

    def _bind_implementation(self, actor, actor_kind, project_id, parameters, reason, command_id) -> dict[str, Any]:
        module_id = self._required(parameters, "module_id", "source_id")
        implementation_id = self._required(parameters, "implementation_id", "target_id")
        rationale, trigger, gap, response = self._reason_fields(parameters, reason)
        self.ownership.require_owner("module", module_id, actor, actor_kind)
        self.ownership.require_owner("implementation", implementation_id, actor, actor_kind)
        effective_project = self._resolve_project(
            project_id, parameters, ("module", module_id), ("implementation", implementation_id),
        )
        relation = self.semantic.relate(
            "module", module_id, "realized_by", "implementation", implementation_id,
            rationale, trigger, gap, response,
            provenance=self._provenance(actor_kind, parameters), created_by=actor,
        )
        data = self._relation_data(relation)
        return {
            "project_id": effective_project,
            "target_type": "implementation",
            "target_id": implementation_id,
            "data": data,
            "event_type": "ImplementationBound",
            "event_payload": {
                "module_id": module_id,
                "implementation_id": implementation_id,
                "relation_id": relation.relation_id,
                "project_id": effective_project,
            },
        }

    # ------------------------------------------------------------------
    # Relation handler
    # ------------------------------------------------------------------

    def _create_relation(self, actor, actor_kind, project_id, parameters, reason, command_id) -> dict[str, Any]:
        source_type = self._required(parameters, "source_type")
        source_id = self._required(parameters, "source_id")
        relation_type = self._required(parameters, "relation_type")
        target_type = self._required(parameters, "target_type")
        target_id = self._required(parameters, "target_id")
        rationale, trigger, gap, response = self._reason_fields(parameters, reason)
        self._require_endpoint_ownership(source_type, source_id, actor, actor_kind)
        self._require_endpoint_ownership(target_type, target_id, actor, actor_kind)
        effective_project = self._resolve_project(
            project_id, parameters, (source_type, source_id), (target_type, target_id),
        )
        relation = self.semantic.relate(
            source_type, source_id, relation_type, target_type, target_id,
            rationale, trigger, gap, response,
            provenance=self._provenance(actor_kind, parameters), created_by=actor,
            state=str(parameters.get("state") or "active"),
        )
        data = self._relation_data(relation)
        return {
            "project_id": effective_project,
            "target_type": "relation",
            "target_id": str(relation.relation_id),
            "data": data,
            "event_type": "RelationCreated",
            "event_payload": {
                "relation_id": relation.relation_id,
                "source_type": source_type,
                "source_id": source_id,
                "relation_type": relation_type,
                "target_type": target_type,
                "target_id": target_id,
                "state": data.get("state"),
                "project_id": effective_project,
            },
        }

    # ------------------------------------------------------------------
    # Ownership handler
    # ------------------------------------------------------------------

    def _change_ownership(self, actor, actor_kind, project_id, parameters, reason, command_id) -> dict[str, Any]:
        object_type = self._required(parameters, "object_type")
        object_id = self._required(parameters, "object_id", "id")
        new_owner = self._required(parameters, "new_owner", "owner", "target_owner")
        if object_type not in OWNED_OBJECT_TYPES:
            raise ValueError(f"unsupported ownership object type: {object_type}")
        self.semantic.get(object_type, object_id)
        current = self.ownership.may_change_ownership(object_type, object_id, actor, actor_kind)
        self.ownership.ensure_actor(new_owner, parameters.get("new_owner_kind"))
        previous_owner = str(current["owner"]) if current is not None else None
        self.ownership.record_ownership(
            object_type, object_id, owner=new_owner, assigned_by=actor, reason=reason,
            command_id=command_id, previous_owner=previous_owner,
        )
        owner_row = self.ownership.current_owner(object_type, object_id) or {}
        effective_project = self._resolve_project(project_id, parameters, (object_type, object_id))
        return {
            "project_id": effective_project,
            "target_type": object_type,
            "target_id": object_id,
            "data": owner_row,
            "event_type": "OwnershipChanged",
            "event_payload": {
                "object_type": object_type,
                "object_id": object_id,
                "previous_owner": previous_owner,
                "owner": new_owner,
                "project_id": effective_project,
            },
        }

    # ------------------------------------------------------------------
    # Composite handler：一次命令声明一个模块（模块 + 实现绑定 + 关系）
    # ------------------------------------------------------------------

    def _declare_module(self, actor, actor_kind, project_id, parameters, reason, command_id) -> dict[str, Any]:
        """一次命令完成「模块 + 实现绑定 + 关系」。

        为什么要有这个复合命令：按对象逐个调用时，每一个对象都要一次工具调用，
        而 Agent 的每一步都会把整段历史重新发给模型——登记本身就是平方级开销。
        复合命令把「同一个决策的产物」一次性提交，既省调用，也保证原子性：
        要么模块 + 绑定 + 关系全部成立，要么整条命令被拒绝。

        ``relations`` 里可以用字符串 ``"$module"`` 指代本次新建的模块，
        这样调用方不必先知道 module_id 再发第二次请求。

        同名模块**默认复用**：同一个项目里已经叫这个名字的模块不会被重复创建
        （重复模块会让依赖边成对出现、并直接损害 impact 的召回）。
        需要显式建同名模块时传 ``allow_duplicate: true``。
        """

        name = self._required(parameters, "name", "title", "module_name")
        effective_project = self._resolve_project(project_id, parameters)
        reused_module_id = None
        if not parameters.get("allow_duplicate") and effective_project:
            reused_module_id = self._find_module_by_name(effective_project, name)

        if reused_module_id:
            module_id = reused_module_id
            module_data = self._object_data(self.semantic.get("module", module_id))
            module_outcome: dict[str, Any] = {
                "project_id": effective_project, "target_id": module_id, "data": module_data,
            }
        else:
            module_outcome = self._create_module(
                actor, actor_kind, project_id, parameters, reason, command_id
            )
            module_id = str(module_outcome["target_id"])
        effective_project = module_outcome.get("project_id") or effective_project

        implementations: list[dict[str, Any]] = []
        for spec in self._optional_object_list(parameters, "implementations"):
            create_params = dict(spec)
            create_params.setdefault("project_id", effective_project)
            # 顺手化：Agent 手里是项目相对路径，不是 F-xxxxxx。
            # 只写路径时自动解析成 File ID，避免为了拿 ID 再多走一步。
            if (
                str(create_params.get("reference_type") or "") == "file"
                and not str(create_params.get("reference_id") or "").startswith("F-")
            ):
                resolved = self._resolve_file_id(
                    effective_project, str(create_params.get("reference_id") or ""),
                )
                if resolved:
                    create_params["reference_id"] = resolved
            created = self._create_implementation(
                actor, actor_kind, project_id, create_params, reason, command_id,
            )
            implementation_id = str(created["target_id"])
            bind_params: dict[str, Any] = {
                "module_id": module_id,
                "implementation_id": implementation_id,
            }
            for key in ("rationale", "trigger", "gap", "response"):
                if spec.get(key):
                    bind_params[key] = spec[key]
            self._bind_implementation(
                actor, actor_kind, project_id, bind_params, reason, command_id,
            )
            implementations.append({
                "implementation_id": implementation_id,
                "reference_type": created["data"].get("reference_type"),
                "reference_id": created["data"].get("reference_id"),
            })

        relations: list[dict[str, Any]] = []
        for spec in self._optional_object_list(parameters, "relations"):
            relation_params = {
                key: (module_id if value == "$module" else value)
                for key, value in spec.items()
            }
            relation_params.setdefault("project_id", effective_project)
            # create_module 会顺带建立 module→goal 的 implements 关系；
            # 复合命令里再声明同一条关系时必须**复用**，否则整条原子命令会因为
            # 唯一约束而失败（这会让调用方无法放心地一次性提交完整语义）。
            existing_id = self._existing_relation(relation_params)
            if existing_id is not None:
                relations.append({
                    "relation_id": existing_id,
                    "reused": True,
                    "source_type": relation_params.get("source_type"),
                    "source_id": relation_params.get("source_id"),
                    "relation_type": relation_params.get("relation_type"),
                    "target_type": relation_params.get("target_type"),
                    "target_id": relation_params.get("target_id"),
                })
                continue
            created = self._create_relation(
                actor, actor_kind, project_id, relation_params, reason, command_id,
            )
            relations.append({
                "relation_id": created["target_id"],
                "reused": False,
                "source_type": created["data"].get("source_type"),
                "source_id": created["data"].get("source_id"),
                "relation_type": created["data"].get("relation_type"),
                "target_type": created["data"].get("target_type"),
                "target_id": created["data"].get("target_id"),
            })

        payload = {
            "module_id": module_id,
            "goal_id": module_outcome["data"].get("primary_goal_id"),
            "implementations": implementations,
            "relations": relations,
            "project_id": effective_project,
            "reused": reused_module_id is not None,
        }
        data = {
            **module_outcome["data"],
            "implementations": implementations,
            "relations": relations,
            "reused": reused_module_id is not None,
        }
        return {
            "project_id": effective_project,
            "target_type": "module",
            "target_id": module_id,
            "data": data,
            "event_type": "ModuleDeclared",
            "event_payload": payload,
        }

    @staticmethod
    def _optional_object_list(parameters: dict[str, Any], key: str) -> list[dict[str, Any]]:
        value = parameters.get(key)
        if value is None:
            return []
        if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
            raise ValueError(f"{key} 必须是对象数组")
        return [dict(item) for item in value]

    def _find_module_by_name(self, project_id: str, name: str) -> str | None:
        """同一项目里已经存在的同名模块（用于避免重复模块）。"""

        row = self.connection.execute(
            "SELECT m.module_id FROM semantic_modules m "
            "JOIN semantic_project_objects o ON o.object_id = m.module_id "
            "WHERE o.project_id = ? AND o.object_type = 'module' AND m.name = ? "
            "AND m.state = 'active' ORDER BY m.module_id LIMIT 1",
            (project_id, name),
        ).fetchone()
        return str(row["module_id"]) if row is not None else None

    def _existing_relation(self, parameters: dict[str, Any]) -> str | None:
        """同端点的 active 关系若已存在，返回它的 ID。"""

        row = self.connection.execute(
            "SELECT relation_id FROM semantic_relations WHERE source_type = ? AND source_id = ? "
            "AND relation_type = ? AND target_type = ? AND target_id = ? AND state = 'active'",
            (
                self._required(parameters, "source_type"),
                self._required(parameters, "source_id"),
                self._required(parameters, "relation_type"),
                self._required(parameters, "target_type"),
                self._required(parameters, "target_id"),
            ),
        ).fetchone()
        return str(row["relation_id"]) if row is not None else None

    def _resolve_file_id(self, project_id: str | None, path: str) -> str | None:
        """把项目相对路径解析成 active File ID；解析不到返回 ``None``。"""

        if not project_id or not path:
            return None
        parts = [part for part in path.replace("\\", "/").split("/") if part not in ("", ".")]
        if not parts or ".." in parts:
            return None
        row = self.connection.execute(
            "SELECT file_id FROM files WHERE project_id = ? AND current_path = ? "
            "AND status = 'active'",
            (project_id, "/".join(parts)),
        ).fetchone()
        return str(row["file_id"]) if row is not None else None

    def _declare_modules(self, actor, actor_kind, project_id, parameters, reason, command_id) -> dict[str, Any]:
        """一次命令声明多个模块。

        Agent 每多调用一次命令就多一步，而每一步都要把整段历史重新发给模型——
        所以"按对象逐个提交"会让登记成本主导维护成本。这个命令把一批模块
        压成一次调用、一次事务、一个事件。
        """

        specs = self._optional_object_list(parameters, "modules")
        if not specs:
            raise ValueError("declare_modules 需要非空的 modules 数组")
        shared_goal = parameters.get("goal_id")
        declared: list[dict[str, Any]] = []
        effective_project: str | None = None
        for spec in specs:
            module_parameters = dict(spec)
            if shared_goal and not module_parameters.get("goal_id"):
                module_parameters["goal_id"] = shared_goal
            outcome = self._declare_module(
                actor, actor_kind, project_id, module_parameters, reason, command_id,
            )
            effective_project = effective_project or outcome.get("project_id")
            declared.append({
                "module_id": outcome["target_id"],
                "name": outcome["data"].get("name"),
                "goal_id": outcome["data"].get("primary_goal_id"),
                "implementations": len(outcome["data"].get("implementations") or []),
                "relations": len(outcome["data"].get("relations") or []),
            })
        payload = {
            "modules": declared, "count": len(declared), "project_id": effective_project,
        }
        return {
            "project_id": effective_project,
            "target_type": "module",
            "target_id": declared[0]["module_id"],
            "data": payload,
            "event_type": "ModulesDeclared",
            "event_payload": payload,
        }

    def _sync_after_commit(self, actor, actor_kind, project_id, parameters, reason, command_id) -> dict[str, Any]:
        """提交后同步：登记改动文件 + 刷新索引 + 派生模块依赖。

        动机：维护任务的"记账"原本是 4–10 条命令、每条一步（E1 实测），
        其中大部分是确定性的。合成一条命令后，Agent 一步可做完，commit 钩子
        甚至零步（见 ``scripts/git_sync_hook.py``）。重复调用幂等。
        """

        raw_paths = parameters.get("paths")
        if not isinstance(raw_paths, list) or not raw_paths:
            raise ValueError("sync_after_commit 需要非空的 paths 数组")
        paths = [self._required({"path": item}, "path") for item in raw_paths]
        effective_project = self._resolve_project(project_id, parameters)
        if effective_project is None:
            raise ValueError("sync_after_commit 需要 project_id")
        recorded = self._record_file_changes(
            actor, actor_kind, effective_project, {"paths": paths}, reason, command_id,
        )
        try:
            derived = self._derive_module_relations(
                actor, actor_kind, effective_project,
                {"retire_stale": parameters.get("retire_stale", True)}, reason, command_id,
            )
            relations = derived.get("event_payload") or {}
        except ValueError as error:
            # 没有语义层的项目（例如刚登记的仓库）也应能提交后同步文件，不因此失败。
            if "还没有任何模块" not in str(error):
                raise
            relations = {"skipped": True, "reason": str(error)}
        payload = {
            "project_id": effective_project,
            "paths": paths,
            "recorded": recorded.get("event_payload") or {},
            "relations": relations,
        }
        return {
            "project_id": effective_project,
            "target_type": "project",
            "target_id": effective_project,
            "data": payload,
            "event_type": "WorkspaceSynced",
            "event_payload": payload,
        }

    def _derive_module_relations(self, actor, actor_kind, project_id, parameters, reason, command_id) -> dict[str, Any]:
        """由代码的导入关系**确定性派生**模块间的 depends_on。

        分工原则：Agent 写只有它才知道的语义（名称、职责、目标、理由、实现绑定）；
        模块之间的依赖方向是代码事实，不该让 Agent 手写十几条关系——那纯粹是记账成本。

        - 只新增缺失的边；代码事实已经变了的**派生**边会自动退休（``retire_stale: false`` 可关闭），
          人和 Agent 手写的边只报告、绝不自动动；
        - 退休不是删除：``semantic_relations`` 是 append-only，退休 = 追加一条
          ``state='deprecated'`` 且指向旧行的替代记录，历史完整保留；
        - 派生的边 provenance 记为 ``System``、created_by 记为 ``system:relation-indexer``，
          与人/Agent 手写的关系可区分。
        """

        effective_project = self._resolve_project(project_id, parameters)
        if effective_project is None:
            raise ValueError("project_id is required to derive module relations")
        modules = self._project_modules(effective_project)
        if not modules:
            raise ValueError("项目里还没有任何模块，先 declare_module/declare_modules")

        file_owner: dict[str, str] = {}
        for module_id, info in modules.items():
            for file_id in info["files"]:
                file_owner.setdefault(file_id, module_id)

        derived: dict[tuple[str, str], tuple[str, str]] = {}
        for row in self.connection.execute(
            "SELECT source_id, target_id FROM relations "
            "WHERE project_id = ? AND relation_type = 'imports'",
            (effective_project,),
        ):
            source = file_owner.get(str(row["source_id"]))
            target = file_owner.get(str(row["target_id"]))
            if source and target and source != target:
                derived.setdefault((source, target), (str(row["source_id"]), str(row["target_id"])))

        existing_rows = self.connection.execute(
            "SELECT relation_id, source_id, target_id, provenance, rationale FROM semantic_relations "
            "WHERE relation_type = 'depends_on' "
            "AND source_type = 'module' AND target_type = 'module' "
            "AND " + SemanticService.live_relation_condition("semantic_relations"),
        ).fetchall()
        # 只认本项目的模块对：跨项目的关系不属于这次派生，动它就是污染别的项目
        # （旧实现没有这个过滤，实测一个项目的派生会把另一项目的 42 条边退休掉）。
        project_modules = set(modules)
        existing = {
            (str(row["source_id"]), str(row["target_id"])): row
            for row in existing_rows
            if str(row["source_id"]) in project_modules and str(row["target_id"]) in project_modules
        }
        retired_keys = {
            (str(row["source_id"]), str(row["target_id"]))
            for row in self.connection.execute(
                "SELECT source_id, target_id FROM semantic_relations "
                "WHERE relation_type = 'depends_on' "
                "AND source_type = 'module' AND target_type = 'module' AND state = 'deprecated'",
            )
        }

        created: list[dict[str, Any]] = []
        reused: list[dict[str, Any]] = []
        skipped: list[dict[str, Any]] = []
        for (source, target), (source_file, target_file) in sorted(derived.items()):
            if (source, target) in existing:
                reused.append({"source_id": source, "target_id": target})
                continue
            relation = self.semantic.relate(
                "module", source, "depends_on", "module", target,
                f"由代码导入关系确定性派生：{modules[source]['name']} 的实现文件导入了 {modules[target]['name']} 的实现文件",
                "每一次代码索引之后", "模块间依赖方向靠人工维护会过期", "按导入图重新派生",
                provenance="System", created_by="system:relation-indexer", state="active",
            )
            entry = {
                "relation_id": str(relation.relation_id),
                "source_id": source, "source_name": modules[source]["name"],
                "target_id": target, "target_name": modules[target]["name"],
                "evidence": f"{source_file} → {target_file}",
                "generation": relation.generation,
            }
            if (source, target) in retired_keys:
                # 代码事实回到旧形态：这是该边的又一代 active 行（schema v9 generation）。
                entry["reactivated"] = True
            created.append(entry)

        # 代码事实已经变了的派生边：System 派生的**自动退休**（避免多轮之后积累过期依赖），
        # 人和 Agent 手写的边只报告、绝不自动动。
        retire_stale = parameters.get("retire_stale", True)
        retired: list[dict[str, Any]] = []
        stale: list[dict[str, Any]] = []
        for (source, target), row in sorted(existing.items()):
            if (source, target) in derived:
                continue
            entry = {
                "relation_id": str(row["relation_id"]), "provenance": str(row["provenance"]),
                "source_id": str(row["source_id"]), "target_id": str(row["target_id"]),
                "source_name": modules.get(str(row["source_id"]), {}).get("name"),
                "target_name": modules.get(str(row["target_id"]), {}).get("name"),
            }
            if str(row["provenance"]) != "System" or not retire_stale:
                stale.append(entry)
                continue
            self.semantic.retire_relation(
                int(row["relation_id"]), actor,
                f"代码导入关系已不再支持这条派生依赖（{entry['source_name']} → {entry['target_name']}）",
            )
            retired.append(entry)

        payload = {
            "project_id": effective_project,
            "modules": len(modules),
            "derived_total": len(derived),
            "created": created,
            "created_count": len(created),
            "reused_count": len(reused),
            "retired": retired,
            "retired_count": len(retired),
            "skipped": skipped,
            "skipped_count": len(skipped),
            "stale": stale,
            "stale_count": len(stale),
        }
        return {
            "project_id": effective_project,
            "target_type": "module",
            "target_id": sorted(modules)[0],
            "data": payload,
            "event_type": "ModuleRelationsDerived",
            "event_payload": payload,
        }

    def _project_modules(self, project_id: str) -> dict[str, dict[str, Any]]:
        """项目里的模块及其绑定文件：{module_id: {name, files:set(file_id)}}。"""

        modules: dict[str, dict[str, Any]] = {}
        for row in self.connection.execute(
            "SELECT m.module_id, m.name FROM semantic_modules m "
            "JOIN semantic_project_objects o ON o.object_id = m.module_id "
            "WHERE o.project_id = ? AND o.object_type = 'module'",
            (project_id,),
        ):
            modules[str(row["module_id"])] = {"name": str(row["name"]), "files": set()}
        for module_id, info in modules.items():
            for row in self.connection.execute(
                "SELECT si.reference_type, si.reference_id FROM semantic_relations sr "
                "JOIN semantic_implementations si ON si.implementation_id = sr.target_id "
                "WHERE sr.source_id = ? AND sr.relation_type = 'realized_by' "
                "AND sr.state = 'active' AND si.state = 'active'",
                (module_id,),
            ):
                if str(row["reference_type"]) == "file":
                    info["files"].add(str(row["reference_id"]))
        return modules

    def _unbound_paths(self, project_id: str, paths: list[str]) -> list[str]:
        """改动过、但没有任何模块通过 realized_by 绑定的文件。

        只**提示**，不自动归属——把文件挂到哪个模块是判断，不是机器该猜的事。
        但语义层覆盖不全（例如某文件谁都没挂）会让 impact 从那里查不到下游，
        所以必须让调用方看见。
        """

        if not paths:
            return []
        placeholders = ",".join("?" for _ in paths)
        rows = self.connection.execute(
            "SELECT f.current_path FROM files f "
            "WHERE f.project_id = ? AND f.status = 'active' AND f.current_path IN "
            f"({placeholders}) AND NOT EXISTS ("
            "  SELECT 1 FROM semantic_relations sr "
            "  JOIN semantic_implementations si ON si.implementation_id = sr.target_id "
            "  WHERE sr.relation_type = 'realized_by' AND sr.state = 'active' "
            "    AND si.state = 'active' AND si.reference_type = 'file' "
            "    AND si.reference_id = f.file_id)",
            (project_id, *paths),
        ).fetchall()
        return sorted(str(row["current_path"]) for row in rows)

    def _transfer_project_ownership(
        self, actor, actor_kind, project_id, parameters, reason, command_id,
    ) -> dict[str, Any]:
        """一次命令把项目内所有语义对象的所有权移交出去。

        为什么需要它：模块由 A 建、B 来维护时，B 每次改都要先 ``change_ownership``；
        实测一次维护里这能吃掉 5 步。维护轮开始时一次性移交，把这 5 步压成 1 步。
        """

        effective_project = self._resolve_project(project_id, parameters)
        if effective_project is None:
            raise ValueError("project_id is required to transfer ownership")
        owner = self._optional(parameters, "owner", "to", default=actor)
        rows = self.connection.execute(
            "SELECT object_type, object_id FROM semantic_project_objects "
            "WHERE project_id = ? ORDER BY object_type, object_id",
            (effective_project,),
        ).fetchall()
        transferred: list[dict[str, Any]] = []
        skipped: list[dict[str, Any]] = []
        for row in rows:
            object_type = str(row["object_type"])
            object_id = str(row["object_id"])
            if object_type not in OWNED_OBJECT_TYPES:
                continue
            current = self.ownership.current_owner(object_type, object_id)
            current_owner = str(current["owner"]) if current else None
            if current_owner == owner:
                skipped.append({"object_type": object_type, "object_id": object_id})
                continue
            self.ownership.record_ownership(
                object_type, object_id, owner=owner, assigned_by=actor,
                reason=reason, command_id=command_id, previous_owner=current_owner,
            )
            transferred.append({
                "object_type": object_type, "object_id": object_id,
                "previous_owner": current_owner,
            })
        payload = {
            "project_id": effective_project,
            "owner": owner,
            "transferred_count": len(transferred),
            "already_owned_count": len(skipped),
            "objects": transferred[:50],
        }
        return {
            "project_id": effective_project,
            "target_type": "project",
            "target_id": effective_project,
            "data": payload,
            "event_type": "OwnershipTransferred",
            "event_payload": payload,
        }

    def _record_file_change(self, actor, actor_kind, project_id, parameters, reason, command_id) -> dict[str, Any]:
        """Record a direct file create/update/delete into Workspace state and history.

        File writes may happen outside Workspace, but the resulting engineering
        state must be reconciled through this command.

        **只做增量刷新**：代价与本次登记的路径数成正比，不再全项目重扫。
        """

        path = self._required(parameters, "path", "relative_path", "file")
        return self._record_paths(project_id, parameters, [path], command_id)

    def _record_file_changes(self, actor, actor_kind, project_id, parameters, reason, command_id) -> dict[str, Any]:
        """批量登记多个文件变化：一次命令、一次增量刷新。

        语义写入与状态维护都应该这样批量进行——按对象逐个调用会让
        「登记」本身就变成主要成本（每次调用都是一步，而每一步都要重发整段历史）。
        """

        raw_paths = parameters.get("paths", parameters.get("files"))
        if isinstance(raw_paths, str):
            raw_paths = [raw_paths]
        if not isinstance(raw_paths, list) or not raw_paths:
            raise ValueError("record_file_changes 需要非空的 paths 数组")
        paths = [self._required({"path": item}, "path") for item in raw_paths]
        return self._record_paths(project_id, parameters, paths, command_id)

    def _record_paths(
        self, project_id, parameters, paths: list[str], command_id,
    ) -> dict[str, Any]:
        effective_project = self._resolve_project(project_id, parameters)
        if effective_project is None:
            raise ValueError("project_id is required to record a file change")

        normalized: list[str] = []
        for raw in paths:
            value = str(raw).replace("\\", "/")
            # 平台无关的绝对路径判定：``C:/x`` 在 POSIX 上、``/etc/x`` 在 Windows 上
            # 都容易被当成相对路径，统一拒绝。
            if value.startswith("/") or (len(value) > 1 and value[1] == ":"):
                raise ValueError("path must be a safe project-relative path")
            parts = [part for part in value.split("/") if part not in ("", ".")]
            if not parts or ".." in parts:
                raise ValueError("path must be a safe project-relative path")
            candidate = "/".join(parts)
            if candidate not in normalized:
                normalized.append(candidate)

        before = {
            str(row["current_path"]): {
                "file_id": row["file_id"], "status": row["status"],
            }
            for row in self.connection.execute(
                "SELECT file_id, status, current_path FROM files "
                "WHERE project_id = ? AND current_path IN "
                f"({','.join('?' for _ in normalized)})",
                (effective_project, *normalized),
            ).fetchall()
        }

        refresh = self.index.refresh_paths(effective_project, normalized)
        python_paths = [path for path in normalized if path.endswith(".py")]
        code = (
            self.index.index_code_paths(effective_project, python_paths)
            if python_paths else {"files": 0, "symbols": 0, "relations": 0}
        )

        entries = [self._file_change_entry(effective_project, path, before)
                   for path in normalized]
        primary = entries[0]
        payload = {
            # 单路径的兼容字段（既有的 FileRecorded 事件契约）
            "path": primary["path"],
            "action": primary["action"],
            "file_id": primary["file_id"],
            "content_hash": primary["content_hash"],
            "language": primary["language"],
            "size": primary["size"],
            # 批量登记时每一条都在这里
            "paths": normalized,
            "actions": [entry["action"] for entry in entries],
            "files": entries,
            "refresh": refresh,
            "unbound_files": self._unbound_paths(effective_project, normalized),
            "code_index": code,
            "project_id": effective_project,
        }
        return {
            "project_id": effective_project,
            "target_type": "file",
            "target_id": primary["file_id"] or primary["path"],
            "data": payload,
            "event_type": "FileRecorded",
            "event_payload": payload,
        }

    def _file_change_entry(
        self, project_id: str, path: str, before: dict[str, dict[str, object]],
    ) -> dict[str, Any]:
        row = self.connection.execute(
            "SELECT file_id, current_path, content_hash, language, size, status "
            "FROM files WHERE project_id = ? AND current_path = ?",
            (project_id, path),
        ).fetchone()
        previous = before.get(path)
        if row is None and previous is not None:
            action = "deleted"
        elif row is not None and row["status"] == "active" and (
            previous is None or previous["status"] != "active"
        ):
            action = "created"
        else:
            action = "updated"
        return {
            "path": path,
            "action": action,
            "file_id": str(row["file_id"]) if row is not None else None,
            "content_hash": row["content_hash"] if row is not None else None,
            "language": row["language"] if row is not None else None,
            "size": row["size"] if row is not None else None,
        }

    # ------------------------------------------------------------------
    # Persistence helpers
    # ------------------------------------------------------------------

    def _next_id(self, counter: str, prefix: str) -> str:
        row = self.connection.execute(
            "SELECT next_value FROM counters WHERE name = ?", (counter,)
        ).fetchone()
        value = int(row[0]) if row is not None else 1
        self.connection.execute(
            "INSERT INTO counters(name, next_value) VALUES (?, ?) "
            "ON CONFLICT(name) DO UPDATE SET next_value = excluded.next_value",
            (counter, value + 1),
        )
        return f"{prefix}-{value:06d}"

    def _insert_command(
        self, command_id, project_id, actor, operation, target_type, target_id,
        parameters, reason, status, error,
    ) -> None:
        self.connection.execute(
            "INSERT INTO workspace_commands(command_id, project_id, actor, operation, target_type, "
            "target_id, parameters, reason, status, error, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                command_id, project_id, actor, operation, target_type, target_id,
                json.dumps(parameters, ensure_ascii=False, default=str),
                reason, status, error, _now(),
            ),
        )

    def _append_event(
        self, command_id, project_id, event_type, actor, object_type, object_id, payload,
    ) -> dict[str, Any]:
        event_id = self._next_id("workspace_event", "EVT")
        self.connection.execute(
            "INSERT INTO workspace_events(event_id, command_id, project_id, event_type, actor, "
            "object_type, object_id, payload, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                event_id, command_id, project_id, event_type, actor, object_type, object_id,
                json.dumps(payload, ensure_ascii=False, default=str), _now(),
            ),
        )
        row = self.connection.execute(
            "SELECT * FROM workspace_events WHERE event_id = ?", (event_id,)
        ).fetchone()
        return event_view(row)

    # ------------------------------------------------------------------
    # Command parameter helpers
    # ------------------------------------------------------------------

    def _resolve_project(self, project_id, parameters, *objects) -> str | None:
        if project_id:
            return str(project_id)
        explicit = parameters.get("project_id") if isinstance(parameters, dict) else None
        if explicit is not None and str(explicit).strip():
            value = str(explicit).strip()
            self._project_exists(value)
            return value
        for object_type, object_id in objects:
            linked = self._linked_project(object_type, object_id)
            if linked:
                return linked
        return None

    def _reference_project(self, reference_type: str, reference_id: str) -> str | None:
        if reference_type == "file":
            row = self.connection.execute(
                "SELECT project_id FROM files WHERE file_id = ?", (reference_id,)
            ).fetchone()
        elif reference_type == "symbol":
            row = self.connection.execute(
                "SELECT project_id FROM symbols WHERE symbol_id = ?", (reference_id,)
            ).fetchone()
        else:
            return None
        if row is not None and row[0]:
            return str(row[0])
        return None

    def _linked_project(self, object_type: str, object_id: str) -> str | None:
        if object_type == "implementation":
            row = self.connection.execute(
                "SELECT project_id FROM semantic_implementations WHERE implementation_id = ?",
                (object_id,),
            ).fetchone()
            if row is not None and row[0]:
                return str(row[0])
        row = self.connection.execute(
            "SELECT project_id FROM semantic_project_objects WHERE object_type = ? AND object_id = ? "
            "ORDER BY created_at LIMIT 1",
            (object_type, object_id),
        ).fetchone()
        if row is not None and row[0]:
            return str(row[0])
        return None

    def _project_exists(self, project_id: str) -> None:
        if self.connection.execute(
            "SELECT 1 FROM projects WHERE project_id = ?", (project_id,)
        ).fetchone() is None:
            raise KeyError(f"unknown project: {project_id}")

    @staticmethod
    def _required(parameters: dict[str, Any], *keys: str) -> str:
        for key in keys:
            value = parameters.get(key)
            if value is not None and str(value).strip():
                return str(value).strip()
        raise ValueError(f"missing required parameter: {' or '.join(keys)}")

    @staticmethod
    def _optional(parameters: dict[str, Any], *keys: str, default: str = "") -> str:
        for key in keys:
            value = parameters.get(key)
            if value is not None and str(value).strip():
                return str(value).strip()
        return default

    @staticmethod
    def _changes(parameters: dict[str, Any], allowed: set[str]) -> dict[str, str]:
        changes: dict[str, str] = {}
        raw = parameters.get("changes")
        if isinstance(raw, dict):
            for key, value in raw.items():
                if key in allowed and value is not None and str(value).strip():
                    changes[key] = str(value).strip()
        for key in allowed:
            value = parameters.get(key)
            if key not in changes and value is not None and str(value).strip():
                changes[key] = str(value).strip()
        if not changes:
            raise ValueError(f"update requires at least one of: {', '.join(sorted(allowed))}")
        return changes

    @staticmethod
    def _reason_fields(parameters: dict[str, Any], fallback: str) -> tuple[str, str, str, str]:
        rationale = CommandDispatcher._optional(parameters, "rationale", "reason_rationale", default=fallback)
        trigger = CommandDispatcher._optional(
            parameters, "trigger", "reason_trigger", "reason", default=fallback,
        )
        gap = CommandDispatcher._optional(parameters, "gap", "reason_gap", default=fallback)
        response = CommandDispatcher._optional(
            parameters, "response", "reason_response", default=fallback,
        )
        return rationale, trigger, gap, response

    @staticmethod
    def _provenance(actor_kind: str, parameters: dict[str, Any]) -> str:
        value = parameters.get("provenance") if isinstance(parameters, dict) else None
        if isinstance(value, str) and value.strip() in {"Human", "AI", "System"}:
            return value.strip()
        return actor_kind if actor_kind in {"Human", "AI", "System"} else "AI"

    def _require_endpoint_ownership(
        self, object_type: str, object_id: str, actor: str, actor_kind: str,
    ) -> None:
        if object_type in OWNED_OBJECT_TYPES:
            self.ownership.require_owner(object_type, object_id, actor, actor_kind)

    @staticmethod
    def _object_data(obj: SemanticObject) -> dict[str, Any]:
        data = dict(obj.data)
        data["object_type"] = obj.object_type
        data["object_id"] = obj.object_id
        return data

    @staticmethod
    def _relation_data(relation: SemanticRelation) -> dict[str, Any]:
        return asdict(relation)

    @staticmethod
    def _error_message(error: Exception) -> str:
        text = str(error).strip()
        if text:
            return f"{type(error).__name__}: {text}"
        return type(error).__name__
