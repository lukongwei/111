"""Read-only impact candidate derivation for the Workspace Kernel.

Impact candidates are always derived from existing engineering relations and
semantic implementation mappings.  They are never persisted as facts.
"""

from __future__ import annotations

import heapq
from typing import Any

from CORE.index.database import IndexDatabase
from CORE.semantic.service import SemanticService


RELATION_WEIGHTS = {
    "imports": 0.80,
    "tests": 0.90,
    "calls": 0.90,
    "contains": 0.70,
}
REVERSE_WEIGHT_FACTOR = 0.90
MAX_EVIDENCE = 5

#: 最多传播几跳。跳数不设上限时，任何模块一两跳就能摸到全图，候选集饱和、失去区分度。
MAX_HOPS = 2

#: 低于这个分数的不作为候选。0.8(直接导入) × 0.9(反向) ≈ 0.72 仍保留，
#: 两跳之外的弱边（≤0.55）被截掉。
MIN_SCORE = 0.55


class ImpactService:
    """Derive read-only module candidates for a project object."""

    def __init__(self, database: IndexDatabase, semantic: SemanticService | None = None) -> None:
        self.database = database
        self.connection = database.connection
        self.semantic = semantic or SemanticService(database)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def impact(self, project_id: str, object_type: str, object_id: str) -> list[dict[str, Any]]:
        project_id = str(project_id or "").strip()
        object_type = str(object_type or "").strip().lower()
        object_id = str(object_id or "").strip()
        if not project_id:
            raise ValueError("project_id must not be empty")
        if not object_id:
            raise ValueError("object_id must not be empty")
        self._project_exists(project_id)

        source_modules, source_files = self._resolve_source(project_id, object_type, object_id)
        file_impacts = self._related_files(project_id, source_files)
        candidate_modules = self._modules_for_files(project_id, set(file_impacts))
        candidate_modules -= source_modules

        candidates: list[dict[str, Any]] = []
        for module_id in sorted(candidate_modules):
            if not self._module_in_project(project_id, module_id):
                continue
            module = self.semantic.get("module", module_id).data
            module_files: dict[str, dict[str, Any]] = {}
            for file_id, impact in file_impacts.items():
                if module_id in self._modules_for_files(project_id, {file_id}):
                    module_files[file_id] = impact
            if not module_files:
                continue
            best_file_id = max(
                module_files,
                key=lambda fid: (float(module_files[fid]["score"]), fid),
            )
            best = module_files[best_file_id]
            relation_types = sorted({
                relation for impact in module_files.values() for relation in impact["relations"]
            })
            evidence: list[dict[str, Any]] = []
            for file_id in sorted(module_files):
                for item in module_files[file_id].get("evidence", []):
                    if item not in evidence:
                        evidence.append(item)
            candidates.append({
                "object_type": "module",
                "object_id": module_id,
                "module_id": module_id,
                "title": str(module.get("name") or ""),
                "name": str(module.get("name") or ""),
                "score": round(float(best["score"]), 4),
                "hops": best.get("hops"),
                "direct": int(best.get("hops") or 99) <= 1,
                "reason": self._reason(module, module_files, relation_types),
                "relation_types": relation_types,
                "related_files": sorted(module_files),
                "related_file_paths": self._file_paths(project_id, set(module_files)),
                "evidence": evidence[:MAX_EVIDENCE],
            })

        candidates.sort(key=lambda item: (-float(item["score"]), str(item["object_id"])))
        return candidates

    # ------------------------------------------------------------------
    # Source resolution
    # ------------------------------------------------------------------

    def _resolve_source(
        self, project_id: str, object_type: str, object_id: str,
    ) -> tuple[set[str], set[str]]:
        if object_type == "module":
            self.semantic.get("module", object_id)
            modules = {object_id}
            return modules, self._files_for_modules(project_id, modules)
        if object_type == "implementation":
            self.semantic.get("implementation", object_id)
            modules = self._modules_for_implementation(object_id)
            return modules, self._files_for_implementation(project_id, object_id)
        if object_type == "goal":
            self.semantic.get("goal", object_id)
            modules = self._modules_for_goal(object_id)
            return modules, self._files_for_modules(project_id, modules)
        if object_type == "problem":
            self.semantic.get("problem", object_id)
            modules = self._modules_for_problem(object_id)
            return modules, self._files_for_modules(project_id, modules)
        if object_type == "file":
            row = self.connection.execute(
                "SELECT 1 FROM files WHERE file_id = ? AND project_id = ?",
                (object_id, project_id),
            ).fetchone()
            if row is None:
                raise KeyError(f"unknown file in project: {object_id}")
            files = {object_id}
            return self._modules_for_files(project_id, files), files
        if object_type == "symbol":
            row = self.connection.execute(
                "SELECT file_id FROM symbols WHERE symbol_id = ? AND project_id = ?",
                (object_id, project_id),
            ).fetchone()
            if row is None:
                raise KeyError(f"unknown symbol in project: {object_id}")
            files = {str(row[0])}
            return self._modules_for_files(project_id, files), files
        raise ValueError(f"unsupported impact object type: {object_type}")

    # ------------------------------------------------------------------
    # Semantic implementation mapping
    # ------------------------------------------------------------------

    def _modules_for_implementation(self, implementation_id: str) -> set[str]:
        rows = self.connection.execute(
            "SELECT source_id FROM semantic_relations "
            "WHERE source_type = 'module' AND relation_type = 'realized_by' "
            "AND target_type = 'implementation' AND target_id = ? AND state = 'active'",
            (implementation_id,),
        ).fetchall()
        return {str(row[0]) for row in rows}

    def _modules_for_goal(self, goal_id: str) -> set[str]:
        rows = self.connection.execute(
            "SELECT source_id FROM semantic_relations "
            "WHERE source_type = 'module' AND relation_type = 'implements' "
            "AND target_type = 'goal' AND target_id = ? AND state = 'active'",
            (goal_id,),
        ).fetchall()
        return {str(row[0]) for row in rows}

    def _modules_for_problem(self, problem_id: str) -> set[str]:
        rows = self.connection.execute(
            "SELECT sr2.source_id FROM semantic_relations sr1 "
            "JOIN semantic_relations sr2 ON sr2.target_type = 'goal' AND sr2.target_id = sr1.target_id "
            "WHERE sr1.source_type = 'problem' AND sr1.source_id = ? "
            "AND sr1.relation_type = 'derives' AND sr1.state = 'active' "
            "AND sr2.source_type = 'module' AND sr2.relation_type = 'implements' AND sr2.state = 'active'",
            (problem_id,),
        ).fetchall()
        return {str(row[0]) for row in rows}

    def _files_for_implementation(self, project_id: str, implementation_id: str) -> set[str]:
        row = self.connection.execute(
            "SELECT reference_type, reference_id, project_id FROM semantic_implementations "
            "WHERE implementation_id = ? AND state = 'active'",
            (implementation_id,),
        ).fetchone()
        if row is None:
            return set()
        if row["project_id"] not in (None, project_id):
            return set()
        reference_type = str(row["reference_type"] or "")
        reference_id = str(row["reference_id"] or "")
        if reference_type == "file":
            return {reference_id}
        if reference_type == "symbol":
            symbol = self.connection.execute(
                "SELECT file_id FROM symbols WHERE symbol_id = ? AND project_id = ?",
                (reference_id, project_id),
            ).fetchone()
            return {str(symbol[0])} if symbol is not None else set()
        return set()

    def _files_for_modules(self, project_id: str, module_ids: set[str]) -> set[str]:
        files: set[str] = set()
        for module_id in module_ids:
            rows = self.connection.execute(
                "SELECT si.implementation_id, si.reference_type, si.reference_id, si.project_id "
                "FROM semantic_relations sr "
                "JOIN semantic_implementations si ON si.implementation_id = sr.target_id "
                "WHERE sr.source_type = 'module' AND sr.source_id = ? "
                "AND sr.relation_type = 'realized_by' AND sr.target_type = 'implementation' "
                "AND sr.state = 'active' AND si.state = 'active'",
                (module_id,),
            ).fetchall()
            for row in rows:
                if row["project_id"] not in (None, project_id):
                    continue
                reference_type = str(row["reference_type"] or "")
                reference_id = str(row["reference_id"] or "")
                if reference_type == "file":
                    files.add(reference_id)
                elif reference_type == "symbol":
                    symbol = self.connection.execute(
                        "SELECT file_id FROM symbols WHERE symbol_id = ? AND project_id = ?",
                        (reference_id, project_id),
                    ).fetchone()
                    if symbol is not None:
                        files.add(str(symbol[0]))
        return files

    def _modules_for_files(self, project_id: str, file_ids: set[str]) -> set[str]:
        modules: set[str] = set()
        for file_id in file_ids:
            rows = self.connection.execute(
                "SELECT DISTINCT sr.source_id FROM semantic_relations sr "
                "JOIN semantic_implementations si ON si.implementation_id = sr.target_id "
                "WHERE sr.source_type = 'module' AND sr.relation_type = 'realized_by' "
                "AND sr.target_type = 'implementation' AND sr.state = 'active' AND si.state = 'active' "
                "AND ("
                "  (si.reference_type = 'file' AND si.reference_id = ?) "
                "  OR (si.reference_type = 'symbol' AND si.reference_id IN "
                "      (SELECT symbol_id FROM symbols WHERE file_id = ? AND project_id = ?))"
                ")",
                (file_id, file_id, project_id),
            ).fetchall()
            modules.update(str(row[0]) for row in rows)
        return modules

    def _file_paths(self, project_id: str, file_ids: set[str]) -> list[str]:
        if not file_ids:
            return []
        placeholders = ",".join("?" for _ in file_ids)
        rows = self.connection.execute(
            f"SELECT file_id, current_path FROM files WHERE project_id = ? AND file_id IN ({placeholders})",
            (project_id, *sorted(file_ids)),
        ).fetchall()
        by_id = {str(row["file_id"]): str(row["current_path"]) for row in rows}
        return [by_id[file_id] for file_id in sorted(file_ids) if file_id in by_id]

    def _module_in_project(self, project_id: str, module_id: str) -> bool:
        if self.connection.execute(
            "SELECT 1 FROM semantic_project_objects "
            "WHERE project_id = ? AND object_type = 'module' AND object_id = ?",
            (project_id, module_id),
        ).fetchone() is not None:
            return True
        return self.connection.execute(
            "SELECT 1 FROM semantic_relations sr "
            "JOIN semantic_implementations si ON si.implementation_id = sr.target_id "
            "WHERE sr.source_type = 'module' AND sr.source_id = ? "
            "AND sr.relation_type = 'realized_by' AND sr.state = 'active' "
            "AND si.project_id = ?",
            (module_id, project_id),
        ).fetchone() is not None

    # ------------------------------------------------------------------
    # Engineering relation expansion
    # ------------------------------------------------------------------

    def _related_files(self, project_id: str, source_files: set[str]) -> dict[str, dict[str, Any]]:
        if not source_files:
            return {}
        symbols = {
            str(row["symbol_id"]): str(row["file_id"])
            for row in self.connection.execute(
                "SELECT symbol_id, file_id FROM symbols WHERE project_id = ? ORDER BY symbol_id",
                (project_id,),
            ).fetchall()
        }

        def resolve(node_type: str, node_id: str) -> str | None:
            if node_type == "file":
                return node_id
            if node_type == "symbol":
                return symbols.get(node_id)
            return None

        adjacency: dict[str, list[tuple[str, str, str, float]]] = {}
        # 测试文件的 imports 不能当作模块间依赖：一个测试文件往往导入七八个模块，
        # 那不代表这些模块彼此相关，只会把候选集撑成"整个项目"。
        # tests 边本身保留——它是"改动会波及这些测试"的有效证据。
        file_names = {
            str(row["file_id"]): str(row["file_name"])
            for row in self.connection.execute(
                "SELECT file_id, file_name FROM files WHERE project_id = ?", (project_id,)
            ).fetchall()
        }

        def is_test(file_id: str) -> bool:
            name = file_names.get(file_id, "")
            return name.startswith("test_") or name.endswith("_test.py")

        rows = self.connection.execute(
            "SELECT source_type, source_id, relation_type, target_type, target_id "
            "FROM relations WHERE project_id = ? AND relation_type IN ('imports', 'tests', 'calls', 'contains') "
            "ORDER BY relation_id",
            (project_id,),
        ).fetchall()
        for row in rows:
            relation_type = str(row["relation_type"])
            source_file = resolve(str(row["source_type"]), str(row["source_id"]))
            target_file = resolve(str(row["target_type"]), str(row["target_id"]))
            if source_file is None or target_file is None or source_file == target_file:
                continue
            if relation_type == "imports" and is_test(source_file):
                continue
            weight = RELATION_WEIGHTS.get(relation_type, 0.5)
            adjacency.setdefault(source_file, []).append(
                (target_file, relation_type, "forward", weight)
            )
            adjacency.setdefault(target_file, []).append(
                (source_file, relation_type, "reverse", weight * REVERSE_WEIGHT_FACTOR)
            )

        best: dict[str, float] = {file_id: 1.0 for file_id in source_files}
        hops: dict[str, int] = {file_id: 0 for file_id in source_files}
        evidence: dict[str, list[dict[str, Any]]] = {file_id: [] for file_id in source_files}
        relations: dict[str, set[str]] = {file_id: set() for file_id in source_files}
        heap: list[tuple[float, str]] = [(-1.0, file_id) for file_id in sorted(source_files)]
        while heap:
            negative_score, current = heapq.heappop(heap)
            current_score = -negative_score
            if current_score < best.get(current, 0.0):
                continue
            current_hops = hops.get(current, 0)
            if current_hops >= MAX_HOPS:
                continue
            for target, relation_type, direction, weight in adjacency.get(current, []):
                candidate_score = current_score * weight
                if candidate_score < MIN_SCORE:
                    continue
                if candidate_score <= best.get(target, 0.0):
                    continue
                best[target] = candidate_score
                hops[target] = current_hops + 1
                relations.setdefault(target, set()).add(relation_type)
                item = {
                    "source_file": current,
                    "target_file": target,
                    "relation_type": relation_type,
                    "direction": direction,
                    "score": round(candidate_score, 4),
                    "hops": current_hops + 1,
                }
                bucket = evidence.setdefault(target, [])
                bucket.append(item)
                if len(bucket) > MAX_EVIDENCE:
                    del bucket[:-MAX_EVIDENCE]
                heapq.heappush(heap, (-candidate_score, target))

        return {
            file_id: {
                "score": round(score, 4),
                "hops": hops.get(file_id, 0),
                "relations": sorted(relations.get(file_id, set())),
                "evidence": evidence.get(file_id, []),
            }
            for file_id, score in best.items()
            if file_id not in source_files and score >= MIN_SCORE
        }

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _project_exists(self, project_id: str) -> None:
        if self.connection.execute(
            "SELECT 1 FROM projects WHERE project_id = ?", (project_id,)
        ).fetchone() is None:
            raise KeyError(f"unknown project: {project_id}")

    @staticmethod
    def _reason(
        module: dict[str, Any],
        module_files: dict[str, dict[str, Any]],
        relation_types: list[str],
    ) -> str:
        name = str(module.get("name") or module.get("module_id") or "module")
        file_ids = ", ".join(sorted(module_files))
        types = ", ".join(relation_types) if relation_types else "engineering relation"
        return f"module '{name}' is realized by related file(s) {file_ids} via {types}"
