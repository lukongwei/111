"""Closed-loop module task workflow: context -> evidence -> drift -> checkpoint."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from typing import Any
from uuid import uuid4

from CORE.context import ContextEngine
from CORE.gateway import ContextGateway
from CORE.index.database import IndexDatabase
from CORE.index.metadata import calculate_sha256
from CORE.index.service import IndexService
from CORE.semantic.service import SemanticService


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class ModuleWorkflowService:
    """Create a module-scoped task and close it with evidence and drift checks."""

    def __init__(
        self,
        database: IndexDatabase,
        index: IndexService | None = None,
        semantic: SemanticService | None = None,
        gateway: ContextGateway | None = None,
        context: ContextEngine | None = None,
    ) -> None:
        self.database = database
        self.connection = database.connection
        self.index = index or IndexService(database)
        self.semantic = semantic or SemanticService(database)
        self.gateway = gateway or ContextGateway(self.index)
        self.context = context or ContextEngine(self.gateway, semantic=self.semantic)

    # ------------------------------------------------------------------
    # Module facts
    # ------------------------------------------------------------------
    def module_info(self, project_id: str, module_id: str) -> dict[str, Any]:
        project = self.index.get_project(project_id)
        module = self.semantic.get("module", module_id).data
        if str(module.get("state")) == "deprecated":
            raise ValueError("module is deprecated")
        files_by_id: dict[str, dict[str, Any]] = {}
        rows = self.connection.execute(
            "SELECT si.implementation_id, si.reference_type, si.reference_id "
            "FROM semantic_relations sr JOIN semantic_implementations si "
            "ON si.implementation_id = sr.target_id "
            "WHERE sr.source_type = 'module' AND sr.source_id = ? "
            "AND sr.relation_type = 'realized_by' AND sr.target_type = 'implementation' "
            "AND sr.state = 'active' AND NOT EXISTS (SELECT 1 FROM semantic_relations superseding "
            "WHERE superseding.supersedes_relation_id = sr.relation_id) "
            "AND si.state <> 'deprecated' ORDER BY si.implementation_id",
            (module_id,),
        ).fetchall()
        symbols = {
            str(row["symbol_id"]): str(row["file_id"])
            for row in self.connection.execute(
                "SELECT symbol_id, file_id FROM symbols WHERE project_id = ?",
                (project_id,),
            ).fetchall()
        }
        file_rows = {
            str(row["file_id"]): dict(row)
            for row in self.connection.execute(
                "SELECT file_id, current_path, content_hash, status FROM files WHERE project_id = ?",
                (project_id,),
            ).fetchall()
        }
        for row in rows:
            reference_type = str(row["reference_type"])
            reference_id = str(row["reference_id"])
            file_id = reference_id if reference_type == "file" else symbols.get(reference_id)
            file_row = file_rows.get(file_id or "")
            if file_row is None or file_row["status"] != "active":
                continue
            entry = files_by_id.setdefault(file_id, {
                "file_id": file_id,
                "path": str(file_row["current_path"]).replace("\\", "/"),
                "db_hash": str(file_row["content_hash"]),
                "implementation_ids": [],
            })
            if str(row["implementation_id"]) not in entry["implementation_ids"]:
                entry["implementation_ids"].append(str(row["implementation_id"]))
        files = sorted(files_by_id.values(), key=lambda item: item["path"])
        return {
            "project_id": project_id,
            "project_root": str(project.root_path),
            "module_id": module_id,
            "name": str(module.get("name") or ""),
            "function": str(module.get("function") or ""),
            "primary_goal_id": module.get("primary_goal_id"),
            "files": files,
        }

    def _commit_if_needed(self) -> None:
        if self.connection.in_transaction:
            self.connection.commit()

    def _actual_hash(self, project_root: Path, path: str) -> str | None:
        target = project_root / Path(path)
        try:
            if target.is_file():
                return calculate_sha256(target)
        except OSError:
            pass
        return None

    def _snapshot(self, project_root: Path, files: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            {
                "file_id": item["file_id"],
                "path": item["path"],
                "hash": self._actual_hash(project_root, item["path"]),
                "db_hash": item.get("db_hash"),
                "implementation_ids": sorted(item.get("implementation_ids") or []),
            }
            for item in files
        ]

    def _completion_snapshot(
        self,
        project_root: Path,
        baseline: list[dict[str, Any]],
        active_files: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        active_by_id = {str(item["file_id"]): item for item in active_files}
        result: list[dict[str, Any]] = []
        baseline_ids: set[str] = set()
        for item in baseline:
            file_id = str(item["file_id"])
            baseline_ids.add(file_id)
            active = active_by_id.get(file_id)
            result.append({
                "file_id": file_id,
                "path": str(item["path"]),
                "hash": self._actual_hash(project_root, str(item["path"])),
                "db_hash": active.get("db_hash") if active else None,
                "implementation_ids": sorted(item.get("implementation_ids") or []),
            })
        for file_id, item in sorted(active_by_id.items()):
            if file_id in baseline_ids:
                continue
            result.append({
                "file_id": file_id,
                "path": str(item["path"]),
                "hash": self._actual_hash(project_root, str(item["path"])),
                "db_hash": item.get("db_hash"),
                "implementation_ids": sorted(item.get("implementation_ids") or []),
            })
        return result

    def _semantic_hash(self, module_id: str) -> str:
        module = self.semantic.get("module", module_id).data
        goal = None
        goal_id = module.get("primary_goal_id")
        if goal_id:
            try:
                goal = self.semantic.get("goal", str(goal_id)).data
            except KeyError:
                goal = None
        relation_rows = self.connection.execute(
            "SELECT relation_type, source_type, source_id, target_type, target_id, rationale, "
            "reason_trigger, reason_gap, reason_response, provenance, state "
            "FROM semantic_relations sr WHERE sr.state = 'active' "
            "AND NOT EXISTS (SELECT 1 FROM semantic_relations superseding "
            "WHERE superseding.supersedes_relation_id = sr.relation_id) "
            "AND ((sr.source_type = 'module' AND sr.source_id = ?) "
            "OR (sr.target_type = 'module' AND sr.target_id = ?)) "
            "ORDER BY sr.relation_id",
            (module_id, module_id),
        ).fetchall()
        payload = {
            "module": {
                key: module.get(key)
                for key in ("name", "function", "primary_goal_id", "state")
            },
            "goal": {
                key: goal.get(key) for key in ("goal_id", "title", "description", "state")
            } if goal else None,
            "relations": [dict(row) for row in relation_rows],
        }
        return sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")).hexdigest()

    # ------------------------------------------------------------------
    # Task lifecycle
    # ------------------------------------------------------------------
    def start_task(
        self,
        project_id: str,
        module_id: str,
        actor: str,
        task_text: str,
        max_items: int = 8,
    ) -> dict[str, Any]:
        actor = str(actor or "").strip()
        task_text = str(task_text or "").strip()
        if not actor:
            raise ValueError("actor must not be empty")
        if not task_text:
            raise ValueError("task_text must not be empty")
        info = self.module_info(project_id, module_id)
        if not info["files"]:
            raise ValueError("module has no active implementation files")
        context = self.context.assemble_for_files(
            project_id,
            [str(item["file_id"]) for item in info["files"]],
            task_text,
            agent=f"module-workflow:{actor}",
            max_items=max_items,
        )
        baseline = self._snapshot(Path(info["project_root"]), info["files"])
        semantic_hash = self._semantic_hash(module_id)
        task_id = f"MT-{uuid4().hex[:16]}"
        now = _now()
        self._commit_if_needed()
        context_payload = {
            "task": context.task,
            "project_id": context.project_id,
            "items": [asdict(item) for item in context.items],
            "total_tokens": context.total_tokens,
        }
        with self.database.transaction() as connection:
            connection.execute(
                "INSERT INTO module_tasks(task_id, project_id, module_id, actor, task_text, status, "
                "semantic_hash_before, baseline_json, context_json, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, 'open', ?, ?, ?, ?, ?)",
                (
                    task_id, project_id, module_id, actor, task_text, semantic_hash,
                    json.dumps(baseline, ensure_ascii=False), json.dumps(context_payload, ensure_ascii=False),
                    now, now,
                ),
            )
        return self.get_task(task_id)

    def get_task(self, task_id: str) -> dict[str, Any]:
        row = self.connection.execute(
            "SELECT * FROM module_tasks WHERE task_id = ?", (str(task_id),)
        ).fetchone()
        if row is None:
            raise KeyError(f"unknown module task: {task_id}")
        data = dict(row)
        data["baseline"] = json.loads(data.pop("baseline_json"))
        data["context"] = json.loads(data.pop("context_json"))
        data["evidence"] = self.list_evidence(task_id)
        data["checkpoints"] = self.list_checkpoints(task_id=task_id)
        return data

    def _module_implementation_ids(self, module_id: str) -> list[str]:
        rows = self.connection.execute(
            "SELECT DISTINCT sr.target_id FROM semantic_relations sr "
            "JOIN semantic_implementations si ON si.implementation_id = sr.target_id "
            "WHERE sr.source_type = 'module' AND sr.source_id = ? "
            "AND sr.relation_type = 'realized_by' AND sr.target_type = 'implementation' "
            "AND sr.state = 'active' AND NOT EXISTS (SELECT 1 FROM semantic_relations superseding "
            "WHERE superseding.supersedes_relation_id = sr.relation_id) "
            "AND si.state <> 'deprecated'",
            (module_id,),
        ).fetchall()
        return [str(row[0]) for row in rows]

    def _implementation_ids_for_file(self, module_id: str, file_id: str) -> list[str]:
        rows = self.connection.execute(
            "SELECT si.implementation_id, si.reference_type, si.reference_id "
            "FROM semantic_relations sr JOIN semantic_implementations si "
            "ON si.implementation_id = sr.target_id "
            "WHERE sr.source_type = 'module' AND sr.source_id = ? "
            "AND sr.relation_type = 'realized_by' AND sr.target_type = 'implementation' "
            "AND sr.state = 'active' AND NOT EXISTS (SELECT 1 FROM semantic_relations superseding "
            "WHERE superseding.supersedes_relation_id = sr.relation_id) "
            "AND si.state <> 'deprecated'",
            (module_id,),
        ).fetchall()
        file_row = self.connection.execute(
            "SELECT project_id FROM files WHERE file_id = ?", (file_id,)
        ).fetchone()
        project_id = str(file_row["project_id"]) if file_row else None
        symbols = {
            str(row["symbol_id"]): str(row["file_id"])
            for row in self.connection.execute(
                "SELECT symbol_id, file_id FROM symbols WHERE project_id = ?", (project_id,)
            ).fetchall()
        } if project_id else {}
        ids: list[str] = []
        for row in rows:
            reference_type = str(row["reference_type"])
            reference_id = str(row["reference_id"])
            owner = reference_id if reference_type == "file" else symbols.get(reference_id)
            if owner == file_id and str(row["implementation_id"]) not in ids:
                ids.append(str(row["implementation_id"]))
        return ids

    def list_evidence(self, task_id: str) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT * FROM module_evidence WHERE task_id = ? ORDER BY evidence_id",
            (str(task_id),),
        ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            try:
                item["payload"] = json.loads(item.get("payload") or "{}")
            except (TypeError, ValueError):
                item["payload"] = item.get("payload")
            result.append(item)
        return result

    def record_evidence(
        self,
        task_id: str,
        evidence_type: str,
        *,
        file_path: str | None = None,
        before_hash: str | None = None,
        after_hash: str | None = None,
        test_result: str = "not_run",
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        task = self.get_task(task_id)
        if task["status"] != "open":
            raise ValueError("module task is not open")
        evidence_type = str(evidence_type or "").strip()
        if not evidence_type:
            raise ValueError("evidence_type must not be empty")
        now = _now()
        self._commit_if_needed()
        with self.database.transaction() as connection:
            cursor = connection.execute(
                "INSERT INTO module_evidence(task_id, evidence_type, file_path, before_hash, "
                "after_hash, test_result, payload, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    task_id, evidence_type, file_path, before_hash, after_hash,
                    test_result, json.dumps(payload or {}, ensure_ascii=False), now,
                ),
            )
        return {
            "evidence_id": int(cursor.lastrowid),
            "task_id": task_id,
            "evidence_type": evidence_type,
            "file_path": file_path,
            "before_hash": before_hash,
            "after_hash": after_hash,
            "test_result": test_result,
            "payload": payload or {},
            "created_at": now,
        }

    def complete_task(
        self,
        task_id: str,
        actor: str,
        evidence_summary: str = "",
    ) -> dict[str, Any]:
        task = self.get_task(task_id)
        if task["status"] != "open":
            raise ValueError("module task is not open")
        info = self.module_info(task["project_id"], task["module_id"])
        current = self._completion_snapshot(
            Path(info["project_root"]), task["baseline"], info["files"]
        )
        baseline_by_file = {str(item["file_id"]): item for item in task["baseline"]}
        changed = []
        for item in current:
            before = baseline_by_file.get(str(item["file_id"]))
            if before is None or before.get("hash") != item.get("hash"):
                changed.append({
                    "file_id": item["file_id"],
                    "path": item["path"],
                    "before_hash": before.get("hash") if before else None,
                    "after_hash": item.get("hash"),
                })
        semantic_hash_after = self._semantic_hash(task["module_id"])
        code_changed = bool(changed)
        semantic_changed = str(task["semantic_hash_before"]) != semantic_hash_after
        drift_detected = code_changed and not semantic_changed
        summary = evidence_summary or (
            f"code_changed={code_changed}; changed_files={len(changed)}; "
            f"semantic_changed={semantic_changed}"
        )
        now = _now()
        status = "review_required" if drift_detected else "accepted"
        self._commit_if_needed()
        with self.database.transaction() as connection:
            cursor = connection.execute(
                "INSERT INTO module_checkpoints(task_id, project_id, module_id, baseline_json, "
                "current_json, semantic_hash_before, semantic_hash_after, drift_detected, status, "
                "evidence_summary, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    task_id, task["project_id"], task["module_id"],
                    json.dumps(task["baseline"], ensure_ascii=False),
                    json.dumps(current, ensure_ascii=False),
                    str(task["semantic_hash_before"]),
                    semantic_hash_after,
                    1 if drift_detected else 0,
                    status,
                    summary,
                    now,
                ),
            )
            checkpoint_id = int(cursor.lastrowid)
            connection.execute(
                "UPDATE module_tasks SET status = 'completed', updated_at = ? WHERE task_id = ?",
                (now, task_id),
            )
            if drift_detected:
                for change in changed:
                    for implementation_id in self._implementation_ids_for_file(task["module_id"], change["file_id"]):
                        connection.execute(
                            "INSERT INTO semantic_drift(implementation_id, declared_meaning, observed_meaning, "
                            "evidence, state, created_at) VALUES (?, ?, ?, ?, 'review_required', ?)",
                            (
                                implementation_id,
                                info.get("function") or info.get("name") or "",
                                f"文件内容发生变化但模块语义未同步：{change['path']}",
                                json.dumps(change, ensure_ascii=False),
                                now,
                            ),
                        )
        return {
            "checkpoint_id": checkpoint_id,
            "task_id": task_id,
            "project_id": task["project_id"],
            "module_id": task["module_id"],
            "status": status,
            "code_changed": code_changed,
            "semantic_changed": semantic_changed,
            "drift_detected": drift_detected,
            "changed_files": changed,
            "evidence_summary": summary,
            "created_at": now,
        }

    def list_checkpoints(
        self,
        *,
        task_id: str | None = None,
        project_id: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        limit_value = max(1, min(int(limit), 500))
        sql = "SELECT * FROM module_checkpoints"
        where: list[str] = []
        params: list[Any] = []
        if task_id:
            where.append("task_id = ?")
            params.append(str(task_id))
        if project_id:
            where.append("project_id = ?")
            params.append(str(project_id))
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY checkpoint_id DESC LIMIT ?"
        params.append(limit_value)
        rows = self.connection.execute(sql, tuple(params)).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["baseline"] = json.loads(item.pop("baseline_json"))
            item["current"] = json.loads(item.pop("current_json"))
            item["drift_detected"] = bool(item["drift_detected"])
            result.append(item)
        return result

    def decide_checkpoint(
        self,
        checkpoint_id: int,
        actor: str,
        decision: str,
        reason: str,
    ) -> dict[str, Any]:
        actor = str(actor or "").strip()
        decision = str(decision or "").strip().lower()
        reason = str(reason or "").strip()
        if not actor:
            raise ValueError("actor must not be empty")
        if decision not in {"accepted", "rejected"}:
            raise ValueError("decision must be accepted or rejected")
        if not reason:
            raise ValueError("reason must not be empty")
        row = self.connection.execute(
            "SELECT * FROM module_checkpoints WHERE checkpoint_id = ?",
            (int(checkpoint_id),),
        ).fetchone()
        if row is None:
            raise KeyError(f"unknown module checkpoint: {checkpoint_id}")
        now = _now()
        self._commit_if_needed()
        with self.database.transaction() as connection:
            connection.execute(
                "UPDATE module_checkpoints SET status = ? WHERE checkpoint_id = ?",
                (decision, int(checkpoint_id)),
            )
            connection.execute(
                "UPDATE module_tasks SET status = ?, updated_at = ? WHERE task_id = ?",
                ("completed" if decision == "accepted" else "rejected", now, str(row["task_id"])),
            )
            implementation_ids = self._module_implementation_ids(str(row["module_id"]))
            if implementation_ids:
                placeholders = ",".join("?" for _ in implementation_ids)
                connection.execute(
                    f"UPDATE semantic_drift SET state = ? WHERE state = 'review_required' "
                    f"AND implementation_id IN ({placeholders})",
                    (decision, *implementation_ids),
                )
            connection.execute(
                "INSERT INTO decision_log(timestamp, project_id, decision, reason, alternatives, uncertainty) "
                "VALUES (datetime('now'), ?, ?, ?, '[]', '')",
                (
                    str(row["project_id"]),
                    f"module_checkpoint:{checkpoint_id}:{decision}",
                    reason,
                ),
            )
        return {
            "checkpoint_id": int(checkpoint_id),
            "task_id": str(row["task_id"]),
            "project_id": str(row["project_id"]),
            "module_id": str(row["module_id"]),
            "decision": decision,
            "reason": reason,
            "actor": actor,
            "decided_at": now,
        }
