"""AI-authored PGMI drafts and controlled persistence through WorkspaceKernel.

P is never silently written into ``semantic_problems``: AI may propose P, but
the proposal is stored as an annotation on a Goal until a Human confirms it.
G/M/I can be materialized through the existing Kernel commands.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from typing import Any
from uuid import uuid4

from CORE.index.database import IndexDatabase
from CORE.index.service import IndexService
from CORE.kernel.module_planner import ModulePlanner, ModulePlannerConfig
from CORE.semantic.service import SemanticService


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _first_paragraph(text: str, limit: int = 900) -> str:
    cleaned = re.sub(r"```.*?```", "", text, flags=re.S)
    cleaned = re.sub(r"^#+ .*$", "", cleaned, flags=re.M)
    paragraphs = [item.strip() for item in re.split(r"\n\s*\n", cleaned) if item.strip()]
    return (paragraphs[0] if paragraphs else "")[:limit]


class PgmiWriter:
    """Build AI PGMI drafts and apply Agent-authored documents via Kernel."""

    def __init__(
        self,
        database: IndexDatabase,
        index: IndexService | None = None,
        semantic: SemanticService | None = None,
        planner: ModulePlanner | None = None,
        kernel: Any | None = None,
    ) -> None:
        self.database = database
        self.connection = database.connection
        self.index = index or IndexService(database)
        self.semantic = semantic or SemanticService(database)
        self.planner = planner or ModulePlanner(database, index=self.index, semantic=self.semantic)
        if kernel is None:
            from CORE.kernel.service import WorkspaceKernel

            kernel = WorkspaceKernel(database)
        self.kernel = kernel

    def build_draft(
        self,
        project_id: str,
        *,
        problem_hint: str | None = None,
        path_prefixes: list[str] | None = None,
        max_modules: int = 12,
    ) -> dict[str, Any]:
        project = self.index.get_project(project_id)
        docs: list[dict[str, str]] = []
        for relative in ("PROJECT_BRIEF.md", "README.md", "PROJECT.md"):
            path = Path(project.root_path) / relative
            try:
                if path.is_file():
                    docs.append({"path": relative, "content": path.read_text(encoding="utf-8")[:4000]})
            except OSError:
                continue
        proposal = self.planner.propose(
            project_id,
            path_prefixes=path_prefixes,
            config=ModulePlannerConfig(
                max_files_per_module=6,
                target_lines_per_module=1500,
                max_lines_per_module=2200,
                max_tokens_per_module=30000,
            ),
        )
        source_text = "\n\n".join(item["content"] for item in docs)
        definition = _first_paragraph(source_text) or "项目没有可读的项目说明，P 需要 Human 进一步定义。"
        draft_id = f"PGMI-{uuid4().hex[:12]}"
        goals = [{
            "goal_key": "G1",
            "title": f"使 {project.name} 的意图通过可追溯模块实现",
            "description": "把项目问题、目标、语义模块和物理实现连接为可复核的工程链。",
            "provenance": "AI",
        }]
        modules: list[dict[str, Any]] = []
        implementations: list[dict[str, Any]] = []
        relations: list[dict[str, Any]] = []
        for index, item in enumerate((proposal.get("modules") or [])[:max(1, int(max_modules))], start=1):
            module_key = f"M{index}"
            module_name = str(item.get("suggested_name") or item["module_key"])
            modules.append({
                "module_key": module_key,
                "goal_key": "G1",
                "name": module_name,
                "function": str(item.get("responsibility") or "待补充模块职责"),
                "rationale": " ".join(str(part) for part in (item.get("rationale") or [])),
                "provenance": "AI",
            })
            for file_index, file in enumerate(item.get("files") or [], start=1):
                impl_key = f"I{index}.{file_index}"
                implementations.append({
                    "implementation_key": impl_key,
                    "module_key": module_key,
                    "path": str(file["path"]),
                    "observed_meaning": str(item.get("responsibility") or module_name),
                })
                relations.append({"source": module_key, "target": impl_key, "relation_type": "realized_by"})
            relations.append({"source": "G1", "target": module_key, "relation_type": "implements"})
        return {
            "draft_id": draft_id,
            "project_id": project_id,
            "project_name": project.name,
            "created_at": _now(),
            "status": "proposed",
            "agent_author": "AI",
            "problem": {
                "problem_key": "P1",
                "title": str(problem_hint or f"{project.name} 的工程问题定义（AI 草案）"),
                "definition": definition,
                "formalization": "",
                "constraints": "",
                "status": "proposed_needs_human_confirmation",
                "provenance": "AI_PROPOSED",
                "evidence_paths": [item["path"] for item in docs],
            },
            "goals": goals,
            "modules": modules,
            "implementations": implementations,
            "relations": relations,
            "evidence": {
                "module_proposal_summary": proposal.get("summary") or {},
                "warnings": proposal.get("warnings") or [],
                "document_sources": [item["path"] for item in docs],
            },
            "invariant": "AI may propose P, but only Human can confirm it as a semantic_problem. G/M/I may be materialized by Agent through WorkspaceKernel.",
        }

    def write_draft(self, draft: dict[str, Any], logs_dir: Path | str) -> tuple[Path, Path]:
        target_dir = Path(logs_dir).resolve() / "PGMI_DRAFTS"
        target_dir.mkdir(parents=True, exist_ok=True)
        json_path = target_dir / f"{draft['draft_id']}.json"
        markdown_path = target_dir / f"{draft['draft_id']}.md"
        json_path.write_text(json.dumps(draft, ensure_ascii=False, indent=2), encoding="utf-8")
        markdown_path.write_text(self._draft_markdown(draft), encoding="utf-8")
        return json_path, markdown_path

    def apply_document(
        self,
        project_id: str,
        document: dict[str, Any],
        *,
        actor: str = "PGMI-Agent",
        reason: str = "AI materializes PGMI document through WorkspaceKernel",
        goal_id: str | None = None,
    ) -> dict[str, Any]:
        actor = str(actor or "").strip()
        reason = str(reason or "").strip()
        if not actor or not reason:
            raise ValueError("actor and reason must not be empty")
        if not isinstance(document, dict):
            raise ValueError("PGMI document must be an object")
        problem = document.get("problem")
        goals = document.get("goals")
        modules = document.get("modules")
        implementations = document.get("implementations")
        if not isinstance(problem, dict) or not isinstance(goals, list) or not goals:
            raise ValueError("PGMI document requires problem and non-empty goals")
        if not isinstance(modules, list) or not isinstance(implementations, list):
            raise ValueError("PGMI document requires modules and implementations arrays")
        self.index.get_project(project_id)

        files_by_path = {
            str(row["current_path"]).replace("\\", "/"): str(row["file_id"])
            for row in self.connection.execute(
                "SELECT file_id, current_path FROM files WHERE project_id = ? AND status = 'active'",
                (project_id,),
            ).fetchall()
        }
        existing_names = {
            str(row[0]) for row in self.connection.execute(
                "SELECT name FROM semantic_modules WHERE state <> 'deprecated'"
            ).fetchall()
        }
        existing_files = self._existing_module_file_sets()
        used_names = set(existing_names)
        seen_file_sets: set[frozenset[str]] = set()
        applied_goals: list[dict[str, Any]] = []
        skipped_modules: list[dict[str, Any]] = []
        first_goal = True
        for goal in goals:
            goal_key = str(goal.get("goal_key") or f"G{len(applied_goals) + 1}")
            goal_modules = [item for item in modules if str(item.get("goal_key")) == goal_key]
            specs: list[dict[str, Any]] = []
            for module in goal_modules:
                name = str(module.get("name") or "").strip()
                if not name:
                    continue
                module_impls = [
                    item for item in implementations
                    if str(item.get("module_key")) == str(module.get("module_key"))
                ]
                paths = [str(item.get("path") or "").replace("\\", "/") for item in module_impls]
                file_ids = {files_by_path[path] for path in paths if path in files_by_path}
                signature = frozenset(file_ids)
                if name in existing_names:
                    skipped_modules.append({"name": name, "reason": "existing module name"})
                    continue
                if signature and signature in seen_file_sets:
                    skipped_modules.append({"name": name, "reason": "duplicate file set in document"})
                    continue
                overlapping = None
                for existing_id, existing_set in existing_files.items():
                    if signature and signature & existing_set:
                        overlapping = existing_id
                        break
                if overlapping:
                    skipped_modules.append({
                        "name": name,
                        "reason": "implementation files already owned by existing module",
                        "duplicate_of": overlapping,
                    })
                    continue
                unique_name = name
                if unique_name in used_names:
                    unique_name = f"{name} [{module.get('module_key')}]"
                used_names.add(unique_name)
                if signature:
                    seen_file_sets.add(signature)
                specs.append({
                    "name": unique_name,
                    "function": str(module.get("function") or unique_name),
                    "rationale": str(module.get("rationale") or "AI PGMI draft"),
                    "trigger": "AI PGMI draft",
                    "gap": "project semantics are not yet fully materialized",
                    "response": "declare module and bind implementation files",
                    "implementations": [
                        {
                            "reference_type": "file",
                            "reference_id": path,
                            "observed_meaning": str(item.get("observed_meaning") or unique_name),
                            "rationale": "implementation path from AI PGMI draft",
                            "trigger": "AI PGMI draft",
                            "gap": "path is not yet bound to semantic module",
                            "response": "bind path to module",
                        }
                        for path, item in zip(paths, module_impls) if path in files_by_path
                    ],
                })
            if not specs:
                continue
            effective_goal_id = str(goal_id or "").strip() or None
            if not first_goal or not effective_goal_id:
                created = self.kernel.execute({
                    "actor": actor, "actor_kind": "AI",
                    "operation": "create_goal", "project_id": project_id, "reason": reason,
                    "parameters": {
                        "title": str(goal.get("title") or f"AI PGMI Goal {goal_key}"),
                        "description": str(goal.get("description") or ""),
                    },
                })
                if not created.get("ok"):
                    raise ValueError(f"create_goal rejected: {created.get('error')}")
                effective_goal_id = str(created["target"])
            for spec in specs:
                spec["goal_id"] = effective_goal_id
            declaration = self.kernel.execute({
                "actor": actor, "actor_kind": "AI",
                "operation": "declare_modules", "project_id": project_id, "reason": reason,
                "parameters": {"goal_id": effective_goal_id, "modules": specs},
            })
            if not declaration.get("ok"):
                raise ValueError(f"declare_modules rejected: {declaration.get('error')}")
            self.semantic.annotate(
                "goal",
                effective_goal_id,
                meaning=str(problem.get("title") or "AI proposed Problem"),
                engineering_problem=str(problem.get("definition") or ""),
                engineering_goal=str(goal.get("title") or ""),
                mathematical_problem=str(problem.get("formalization") or ""),
                origin_type="AI_PGMI",
                origin_id=str(document.get("draft_id") or ""),
                trigger="AI PGMI draft",
                gap="Problem is AI-proposed and requires Human confirmation",
                response="record proposal as Goal annotation; do not write semantic_problems",
                provenance="AI",
                created_by=actor,
            )
            applied_goals.append({
                "goal_key": goal_key,
                "goal_id": effective_goal_id,
                "declared_count": len(specs),
                "command_id": declaration.get("command_id"),
            })
            first_goal = False
        if applied_goals:
            self.kernel.execute({
                "actor": actor, "actor_kind": "AI",
                "operation": "derive_module_relations", "project_id": project_id, "reason": reason,
                "parameters": {},
            })
        return {
            "ok": True,
            "project_id": project_id,
            "draft_id": document.get("draft_id"),
            "problem": {
                "status": "proposed_needs_human_confirmation",
                "written_to_semantic_problems": False,
                "note": "AI can propose P, but Human confirmation is still required.",
            },
            "applied_goals": applied_goals,
            "applied_goal_count": len(applied_goals),
            "declared_module_count": sum(item["declared_count"] for item in applied_goals),
            "skipped_modules": skipped_modules,
        }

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
            file_id = str(row["reference_id"]) if row["reference_type"] == "file" else symbols.get(str(row["reference_id"]))
            if file_id:
                result.setdefault(str(row["module_id"]), set()).add(file_id)
        return result

    @staticmethod
    def _draft_markdown(draft: dict[str, Any]) -> str:
        lines = [
            f"# AI PGMI 草案：{draft.get('project_name', draft.get('project_id'))}",
            "",
            f"- Draft ID：`{draft.get('draft_id')}`",
            f"- 状态：`{draft.get('status')}`",
            "- 规则：AI 可以提出 P，但不能把 P 自动确认为 `semantic_problem`；G/M/I 可由 Agent 落库。",
            "",
            "## P · AI 提议问题",
            "",
            f"- 标题：{draft['problem'].get('title', '')}",
            f"- 定义：{draft['problem'].get('definition', '')}",
            f"- 状态：{draft['problem'].get('status', '')}",
        ]
        if draft["problem"].get("evidence_paths"):
            lines.append("- 文档证据：" + "、".join(draft["problem"]["evidence_paths"]))
        lines.extend(["", "## G · 目标", ""])
        for goal in draft.get("goals") or []:
            lines.append(f"- `{goal['goal_key']}` {goal.get('title', '')}：{goal.get('description', '')}")
        lines.extend(["", "## M / I · 模块与实现路径", ""])
        for module in draft.get("modules") or []:
            lines.append(f"### {module.get('module_key')} · {module.get('name')}")
            lines.append(f"- 职责：{module.get('function', '')}")
            for impl in draft.get("implementations") or []:
                if impl.get("module_key") == module.get("module_key"):
                    lines.append(f"- I：`{impl.get('path')}`")
            lines.append("")
        warnings = (draft.get("evidence") or {}).get("warnings") or []
        if warnings:
            lines.extend(["## 警告", ""] + [f"- {item}" for item in warnings] + [""])
        return "\n".join(lines)
