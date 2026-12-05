"""Deterministic module-boundary proposals derived from existing Index facts.

This module deliberately reuses the existing IndexService, SemanticService and
SQLite schema.  It does not create a second project store and it never writes
engineering facts.  The output is a read-only proposal for a human to review;
accepted boundaries can then be persisted through the normal WorkspaceKernel
``declare_modules`` command.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from math import log1p
from pathlib import Path
from typing import Any, Iterable

from CORE.index.database import IndexDatabase
from CORE.index.service import IndexService
from CORE.semantic.service import SemanticService


#: Planning weights are intentionally separate from ContextEngine weights.
#: Tests are useful evidence, but they should not force production files into
#: the same module, so the planning weight for ``tests`` is deliberately low.
PLANNER_RELATION_WEIGHTS = {
    "imports": 0.80,
    "calls": 0.90,
    "contains": 0.70,
    "tests": 0.35,
}

CODE_SUFFIXES = frozenset({
    ".py", ".pyi", ".js", ".jsx", ".ts", ".tsx", ".java", ".go", ".rs",
    ".c", ".h", ".cc", ".cpp", ".hpp", ".cs", ".rb", ".php", ".kt", ".kts",
    ".swift", ".scala", ".sh", ".ps1",
})

IGNORED_DIRECTORIES = frozenset({
    ".git", "__pycache__", ".venv", "venv", "node_modules", ".mypy_cache",
    ".pytest_cache", ".ruff_cache", "dist", "build", "target",
})

PREFIX_RESPONSIBILITIES = {
    "CORE/index": "项目事实索引、搜索、Symbol 与代码关系",
    "CORE/gateway": "受控访问、项目隔离、预算与审计边界",
    "CORE/context": "上下文筛选、关系扩展、Token 整形与按需读取",
    "CORE/semantic": "Problem / Goal / Module / Implementation 语义事实与历史",
    "CORE/kernel": "命令、事件、所有权、影响候选与写侧一致性",
    "CORE/agent_bridge": "Agent 会话、工具 action、策略模式与行为日志",
    "CORE/experiments": "A/B 实验、Trace、Debug Cache 与统计分析",
    "CORE/audit": "操作、决策、变更与 Token 审计",
    "CORE/maintenance": "项目根目录、扫描失败与孤儿数据健康检查",
    "CORE/protocol": "跨层结构化请求与响应模型",
    "DASHBOARD/backend": "控制台 HTTP API、查询编排与展示适配",
    "DASHBOARD/frontend": "浏览器界面与交互",
    "scripts": "运维、引导与演示脚本",
    "tests": "自动化回归测试",
    "UML": "架构图解与文档生成",
}


@dataclass(frozen=True)
class ModulePlannerConfig:
    """Hard limits and resolution used for one deterministic proposal."""

    max_files_per_module: int = 6
    target_lines_per_module: int = 1500
    max_lines_per_module: int = 2000
    max_tokens_per_module: int = 30000
    resolution: float = 1.0
    min_edge_weight: float = 0.05
    directory_affinity_weight: float = 0.10
    cochange_weight: float = 0.50
    include_tests: bool = False
    max_file_read_bytes: int = 1_000_000

    def validated(self) -> "ModulePlannerConfig":
        if not 1 <= self.max_files_per_module <= 100:
            raise ValueError("max_files_per_module must be between 1 and 100")
        if self.target_lines_per_module < 1:
            raise ValueError("target_lines_per_module must be positive")
        if self.max_lines_per_module < 1:
            raise ValueError("max_lines_per_module must be positive")
        if self.max_tokens_per_module < 1:
            raise ValueError("max_tokens_per_module must be positive")
        if not 0.0 < self.resolution <= 10.0:
            raise ValueError("resolution must be in (0, 10]")
        if self.min_edge_weight < 0:
            raise ValueError("min_edge_weight must be non-negative")
        if not 0.0 <= self.directory_affinity_weight <= 10.0:
            raise ValueError("directory_affinity_weight must be between 0 and 10")
        if not 0.0 <= self.cochange_weight <= 10.0:
            raise ValueError("cochange_weight must be between 0 and 10")
        return self


class ModulePlanner:
    """Build a constrained graph partition without persisting any result."""

    def __init__(
        self,
        database: IndexDatabase,
        index: IndexService | None = None,
        semantic: SemanticService | None = None,
    ) -> None:
        self.database = database
        self.connection = database.connection
        self.index = index or IndexService(database)
        self.semantic = semantic or SemanticService(database)

    def propose(
        self,
        project_id: str,
        *,
        path_prefixes: Iterable[str] | None = None,
        include_tests: bool | None = None,
        config: ModulePlannerConfig | None = None,
    ) -> dict[str, Any]:
        """Return a deterministic, read-only module-boundary proposal."""

        project_id = str(project_id or "").strip()
        if not project_id:
            raise ValueError("project_id must not be empty")
        self.index.get_project(project_id)
        limits = (config or ModulePlannerConfig()).validated()
        if include_tests is not None:
            limits = replace(limits, include_tests=bool(include_tests)).validated()

        prefixes = self._normalize_prefixes(path_prefixes)
        nodes = self._load_nodes(project_id, limits, prefixes)
        edges = self._load_edges(project_id, nodes, limits)
        communities = self._cluster(nodes, edges, limits)

        existing = self._existing_module_overlaps(project_id)
        modules = self._build_modules(project_id, nodes, edges, communities, limits, existing)
        self._attach_cross_module_edges(modules, nodes, edges)
        assignment = {
            file_id: module["module_key"]
            for module in modules
            for file_id in module["file_ids"]
        }
        modularity = self._modularity(communities, nodes, edges)
        total_weight = sum(float(edge["weight"]) for edge in edges.values())
        over_limit = [module["module_key"] for module in modules if module["over_limit"]]

        return {
            "project_id": project_id,
            "read_only": True,
            "algorithm": {
                "name": "constrained_agglomerative_modularity",
                "description": "按关系权重传播分数，并受文件数、行数与 Token 上限约束的确定性图划分",
                "resolution": limits.resolution,
                "relation_weights": dict(PLANNER_RELATION_WEIGHTS),
                "directory_affinity_weight": limits.directory_affinity_weight,
                "cochange_weight": limits.cochange_weight,
            },
            "limits": {
                "max_files_per_module": limits.max_files_per_module,
                "target_lines_per_module": limits.target_lines_per_module,
                "max_lines_per_module": limits.max_lines_per_module,
                "max_tokens_per_module": limits.max_tokens_per_module,
                "include_tests": limits.include_tests,
            },
            "summary": {
                "node_count": len(nodes),
                "edge_count": len(edges),
                "total_edge_weight": round(total_weight, 6),
                "module_count": len(modules),
                "assigned_files": len(assignment),
                "total_lines": sum(int(node["lines"]) for node in nodes.values()),
                "estimated_tokens": sum(int(node["tokens"]) for node in nodes.values()),
                "modularity": round(modularity, 6),
                "average_cohesion": self._weighted_average(modules, "cohesion"),
                "average_coupling": self._weighted_average(modules, "coupling"),
                "boundary_score": self._boundary_score(modules),
                "over_limit_modules": over_limit,
            },
            "modules": modules,
            "warnings": self._warnings(nodes, edges, modules, over_limit),
            "apply_hint": {
                "operation": "declare_modules",
                "note": "本接口本身只读；Agent 可调用 POST /api/agent/module-proposals/apply 自动创建 Goal、declare_modules、绑定实现并派生依赖。",
                "apply_endpoint": "POST /api/agent/module-proposals/apply",
            },
        }

    # ------------------------------------------------------------------
    # Graph nodes
    # ------------------------------------------------------------------
    def _load_nodes(
        self,
        project_id: str,
        config: ModulePlannerConfig,
        prefixes: tuple[str, ...],
    ) -> dict[str, dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT file_id, current_path, size, language FROM files "
            "WHERE project_id = ? AND status = 'active' ORDER BY current_path",
            (project_id,),
        ).fetchall()
        nodes: dict[str, dict[str, Any]] = {}
        for row in rows:
            path = str(row["current_path"]).replace("\\", "/")
            if not self._select_path(path, config.include_tests, prefixes):
                continue
            lines, tokens = self._file_stats(project_id, str(row["file_id"]), path, int(row["size"]), config)
            nodes[str(row["file_id"])] = {
                "file_id": str(row["file_id"]),
                "path": path,
                "parent_path": str(Path(path).parent).replace("\\", "/"),
                "language": row["language"],
                "size": int(row["size"]),
                "lines": lines,
                "tokens": tokens,
                "degree": 0.0,
                "is_test": self._is_test_path(path),
            }
        return nodes

    @staticmethod
    def _normalize_prefixes(path_prefixes: Iterable[str] | None) -> tuple[str, ...]:
        if path_prefixes is None:
            return ()
        values: list[str] = []
        for raw in path_prefixes:
            value = str(raw or "").replace("\\", "/").strip().strip("/")
            if not value or value == ".":
                continue
            parts = [part for part in value.split("/") if part not in ("", ".")]
            if not parts or ".." in parts:
                raise ValueError("path prefix must be a safe project-relative path")
            candidate = "/".join(parts)
            if candidate not in values:
                values.append(candidate)
        return tuple(values)

    @staticmethod
    def _select_path(path: str, include_tests: bool, prefixes: tuple[str, ...]) -> bool:
        suffix = Path(path).suffix.lower()
        if suffix not in CODE_SUFFIXES:
            return False
        parts = Path(path).parts
        if any(part in IGNORED_DIRECTORIES for part in parts):
            return False
        if not include_tests and ModulePlanner._is_test_path(path):
            return False
        if prefixes and not any(path == prefix or path.startswith(prefix + "/") for prefix in prefixes):
            return False
        return True

    @staticmethod
    def _is_test_path(path: str) -> bool:
        parts = [part.casefold() for part in Path(path).parts]
        name = Path(path).name.casefold()
        return (
            "tests" in parts
            or "test" in parts
            or name.startswith("test_")
            or name.endswith("_test.py")
        )

    def _file_stats(
        self, project_id: str, file_id: str, path: str, size: int, config: ModulePlannerConfig,
    ) -> tuple[int, int]:
        if size <= config.max_file_read_bytes:
            try:
                content = self.index.read_file_content(project_id, path, file_id)
                lines = len(content.splitlines())
                if content and not content.endswith(("\n", "\r")):
                    lines = max(1, lines)
                return max(1, lines), max(1, (len(content) + 3) // 4)
            except (KeyError, ValueError, OSError):
                pass
        # Deterministic fallback: average source line is about 40 bytes.
        lines = max(1, (size + 39) // 40)
        return lines, max(1, (size + 3) // 4)

    # ------------------------------------------------------------------
    # Graph edges
    # ------------------------------------------------------------------
    def _load_edges(
        self,
        project_id: str,
        nodes: dict[str, dict[str, Any]],
        config: ModulePlannerConfig,
    ) -> dict[tuple[str, str], dict[str, Any]]:
        if not nodes:
            return {}
        file_ids = set(nodes)
        symbol_owners = {
            str(row["symbol_id"]): str(row["file_id"])
            for row in self.connection.execute(
                "SELECT symbol_id, file_id FROM symbols WHERE project_id = ?",
                (project_id,),
            ).fetchall()
        }

        def owner(object_type: str, object_id: str) -> str | None:
            if object_type == "file" and object_id in file_ids:
                return object_id
            if object_type == "symbol":
                file_id = symbol_owners.get(object_id)
                return file_id if file_id in file_ids else None
            return None

        relation_counts: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)
        rows = self.connection.execute(
            "SELECT source_type, source_id, relation_type, target_type, target_id "
            "FROM relations WHERE project_id = ? "
            "AND relation_type IN ('imports', 'calls', 'contains', 'tests') "
            "ORDER BY relation_id",
            (project_id,),
        ).fetchall()
        for row in rows:
            source = owner(str(row["source_type"]), str(row["source_id"]))
            target = owner(str(row["target_type"]), str(row["target_id"]))
            if source is None or target is None or source == target:
                continue
            pair = (source, target) if source < target else (target, source)
            relation_counts[pair][str(row["relation_type"])] += 1

        edges: dict[tuple[str, str], dict[str, Any]] = {}

        def add_edge(a: str, b: str, weight: float, relation: str) -> None:
            if a == b or weight <= 0:
                return
            pair = (a, b) if a < b else (b, a)
            edge = edges.setdefault(pair, {"weight": 0.0, "relations": Counter()})
            edge["weight"] = float(edge["weight"]) + float(weight)
            edge["relations"][relation] += 1

        for pair, counts in relation_counts.items():
            for relation, count in counts.items():
                base = PLANNER_RELATION_WEIGHTS.get(relation, 0.0)
                if base <= 0:
                    continue
                relation_weight = base * (1.0 + log1p(max(0, count - 1)))
                add_edge(pair[0], pair[1], relation_weight, relation)

        self._add_directory_affinity(nodes, edges, add_edge, config.directory_affinity_weight)
        self._add_cochange_edges(project_id, nodes, add_edge, config.cochange_weight)

        filtered: dict[tuple[str, str], dict[str, Any]] = {}
        for pair, edge in edges.items():
            weight = float(edge["weight"])
            if weight < config.min_edge_weight:
                continue
            filtered[pair] = {
                "weight": round(weight, 6),
                "relations": dict(sorted(edge["relations"].items())),
            }
            nodes[pair[0]]["degree"] = float(nodes[pair[0]]["degree"]) + weight
            nodes[pair[1]]["degree"] = float(nodes[pair[1]]["degree"]) + weight
        return filtered

    @staticmethod
    def _add_directory_affinity(
        nodes: dict[str, dict[str, Any]],
        edges: dict[tuple[str, str], dict[str, Any]],
        add_edge,
        weight: float,
    ) -> None:
        if weight <= 0:
            return
        by_parent: dict[str, list[str]] = defaultdict(list)
        for file_id, node in sorted(nodes.items(), key=lambda item: item[1]["path"]):
            by_parent[str(node["parent_path"])].append(file_id)
        for file_ids in by_parent.values():
            for left, right in zip(file_ids, file_ids[1:]):
                add_edge(left, right, weight, "directory")

    def _add_cochange_edges(
        self,
        project_id: str,
        nodes: dict[str, dict[str, Any]],
        add_edge,
        weight: float,
    ) -> None:
        if weight <= 0:
            return
        try:
            rows = self.connection.execute(
                "SELECT COALESCE(NULLIF(TRIM(task), ''), substr(timestamp, 1, 10)) AS change_group, "
                "file_path, COUNT(*) AS occurrences "
                "FROM change_log WHERE project_id = ? AND file_path IS NOT NULL "
                "GROUP BY change_group, file_path",
                (project_id,),
            ).fetchall()
        except Exception:
            return
        path_to_file = {str(node["path"]): file_id for file_id, node in nodes.items()}
        groups: dict[str, dict[str, int]] = defaultdict(dict)
        frequencies: Counter[str] = Counter()
        for row in rows:
            path = str(row["file_path"]).replace("\\", "/")
            file_id = path_to_file.get(path)
            if file_id is None:
                continue
            group = str(row["change_group"])
            groups[group][file_id] = int(row["occurrences"])
            frequencies[file_id] += 1
        pair_counts: Counter[tuple[str, str]] = Counter()
        for files in groups.values():
            file_ids = sorted(files)
            for index, left in enumerate(file_ids):
                for right in file_ids[index + 1:]:
                    pair_counts[(left, right)] += 1
        for (left, right), count in pair_counts.items():
            denominator = max(1, min(frequencies[left], frequencies[right]))
            confidence = min(1.0, count / denominator)
            add_edge(left, right, weight * confidence, "cochange")

    # ------------------------------------------------------------------
    # Constrained graph partition
    # ------------------------------------------------------------------
    def _cluster(
        self,
        nodes: dict[str, dict[str, Any]],
        edges: dict[tuple[str, str], dict[str, Any]],
        config: ModulePlannerConfig,
    ) -> list[list[str]]:
        if not nodes:
            return []
        total_weight = sum(float(edge["weight"]) for edge in edges.values())
        if total_weight <= 0:
            return [[file_id] for file_id in sorted(nodes, key=lambda fid: nodes[fid]["path"])]

        community_of = {file_id: index for index, file_id in enumerate(
            sorted(nodes, key=lambda fid: nodes[fid]["path"])
        )}
        members: dict[int, list[str]] = {index: [file_id] for file_id, index in community_of.items()}
        volumes = {index: float(nodes[members[index][0]]["degree"]) for index in members}
        lines = {index: int(nodes[members[index][0]]["lines"]) for index in members}
        tokens = {index: int(nodes[members[index][0]]["tokens"]) for index in members}

        while True:
            between: dict[tuple[int, int], float] = defaultdict(float)
            for (left_id, right_id), edge in edges.items():
                left = community_of[left_id]
                right = community_of[right_id]
                if left == right:
                    continue
                pair = (left, right) if left < right else (right, left)
                between[pair] += float(edge["weight"])

            candidates: list[tuple[float, int, int]] = []
            for (left, right), connection in between.items():
                merged_files = len(members[left]) + len(members[right])
                merged_lines = lines[left] + lines[right]
                merged_tokens = tokens[left] + tokens[right]
                if merged_files > config.max_files_per_module:
                    continue
                if merged_lines > config.max_lines_per_module:
                    continue
                if merged_tokens > config.max_tokens_per_module:
                    continue
                # Louvain-style modularity gain for an undirected weighted graph.
                gain = (
                    connection / total_weight
                    - config.resolution * (volumes[left] * volumes[right]) / (2.0 * total_weight * total_weight)
                )
                # Soft preference for the 500..1500-line target.  The hard
                # max_lines/max_tokens limits still dominate correctness.
                overshoot = max(0, merged_lines - config.target_lines_per_module)
                gain -= 0.0005 * overshoot / max(1, config.target_lines_per_module)
                if gain > 1e-12:
                    candidates.append((gain, left, right))
            if not candidates:
                break
            candidates.sort(
                key=lambda item: (
                    -item[0],
                    min(nodes[file_id]["path"] for file_id in members[item[1]]),
                    min(nodes[file_id]["path"] for file_id in members[item[2]]),
                )
            )
            _, left, right = candidates[0]
            keep, drop = (left, right) if left < right else (right, left)
            members[keep].extend(members.pop(drop))
            members[keep].sort(key=lambda fid: nodes[fid]["path"])
            volumes[keep] = volumes[keep] + volumes.pop(drop)
            lines[keep] = lines[keep] + lines.pop(drop)
            tokens[keep] = tokens[keep] + tokens.pop(drop)
            for file_id in members[keep]:
                community_of[file_id] = keep

        result = [sorted(file_ids, key=lambda fid: nodes[fid]["path"]) for file_ids in members.values()]
        result.sort(key=lambda file_ids: nodes[file_ids[0]]["path"])
        return self._absorb_package_initializers(result, nodes, edges, config)

    def _absorb_package_initializers(
        self,
        communities: list[list[str]],
        nodes: dict[str, dict[str, Any]],
        edges: dict[tuple[str, str], dict[str, Any]],
        config: ModulePlannerConfig,
    ) -> list[list[str]]:
        """Attach lone ``__init__.py`` files to their strongest adjacent module.

        Package initializers are structural glue, not independent business
        modules.  This post-processing step reduces artificial one-file modules
        while still respecting all hard size limits.
        """

        communities = [list(file_ids) for file_ids in communities]
        while True:
            owner = {file_id: index for index, file_ids in enumerate(communities) for file_id in file_ids}
            merged = False
            for index, file_ids in enumerate(communities):
                if len(file_ids) != 1:
                    continue
                file_id = file_ids[0]
                if Path(nodes[file_id]["path"]).name != "__init__.py":
                    continue
                neighbor_weights: dict[int, float] = defaultdict(float)
                for (left, right), edge in edges.items():
                    if left == file_id:
                        other = right
                    elif right == file_id:
                        other = left
                    else:
                        continue
                    other_owner = owner.get(other)
                    if other_owner is None or other_owner == index:
                        continue
                    neighbor_weights[other_owner] += float(edge["weight"])
                candidates = []
                for target, weight in neighbor_weights.items():
                    combined_files = len(communities[target]) + 1
                    combined_lines = sum(int(nodes[fid]["lines"]) for fid in communities[target]) + int(nodes[file_id]["lines"])
                    combined_tokens = sum(int(nodes[fid]["tokens"]) for fid in communities[target]) + int(nodes[file_id]["tokens"])
                    if combined_files > config.max_files_per_module:
                        continue
                    if combined_lines > config.max_lines_per_module:
                        continue
                    if combined_tokens > config.max_tokens_per_module:
                        continue
                    candidates.append((weight, target))
                if not candidates:
                    continue
                candidates.sort(
                    key=lambda item: (
                        -item[0],
                        min(nodes[fid]["path"] for fid in communities[item[1]]),
                    )
                )
                target = candidates[0][1]
                communities[target].extend(file_ids)
                communities[target].sort(key=lambda fid: nodes[fid]["path"])
                communities.pop(index)
                merged = True
                break
            if not merged:
                break
        communities.sort(key=lambda file_ids: nodes[file_ids[0]]["path"])
        return communities

    # ------------------------------------------------------------------
    # Public result shaping
    # ------------------------------------------------------------------
    def _build_modules(
        self,
        project_id: str,
        nodes: dict[str, dict[str, Any]],
        edges: dict[tuple[str, str], dict[str, Any]],
        communities: list[list[str]],
        config: ModulePlannerConfig,
        existing: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        modules: list[dict[str, Any]] = []
        for index, file_ids in enumerate(communities, start=1):
            member_set = set(file_ids)
            internal: list[tuple[tuple[str, str], dict[str, Any]]] = []
            external: list[tuple[tuple[str, str], dict[str, Any]]] = []
            for pair, edge in edges.items():
                inside_left = pair[0] in member_set
                inside_right = pair[1] in member_set
                if inside_left and inside_right:
                    internal.append((pair, edge))
                elif inside_left or inside_right:
                    external.append((pair, edge))
            internal_weight = sum(float(edge["weight"]) for _, edge in internal)
            external_weight = sum(float(edge["weight"]) for _, edge in external)
            volume = sum(float(nodes[file_id]["degree"]) for file_id in file_ids)
            cohesion = (2.0 * internal_weight / volume) if volume > 0 else 0.0
            coupling = (external_weight / volume) if volume > 0 else 0.0
            line_count = sum(int(nodes[file_id]["lines"]) for file_id in file_ids)
            token_count = sum(int(nodes[file_id]["tokens"]) for file_id in file_ids)
            relation_totals: Counter[str] = Counter()
            for _, edge in internal:
                for relation, count in edge["relations"].items():
                    relation_totals[str(relation)] += int(count)
            top_relations = [name for name, _ in relation_totals.most_common(4)]
            name = self._suggest_name(file_ids, nodes)
            responsibility = self._suggest_responsibility(name, top_relations)
            evidence = [
                {
                    "source": nodes[pair[0]]["path"],
                    "target": nodes[pair[1]]["path"],
                    "relations": dict(edge["relations"]),
                    "weight": round(float(edge["weight"]), 4),
                }
                for pair, edge in sorted(
                    internal,
                    key=lambda item: (-float(item[1]["weight"]), nodes[item[0][0]]["path"], nodes[item[0][1]]["path"]),
                )[:5]
            ]
            overlaps = self._overlaps_for(file_ids, existing)
            module_key = f"MP-{index:03d}"
            over_limit = (
                len(file_ids) > config.max_files_per_module
                or line_count > config.max_lines_per_module
                or token_count > config.max_tokens_per_module
            )
            reasons = [
                f"内部关系权重 {internal_weight:.3f}，跨模块关系权重 {external_weight:.3f}，内聚度 {cohesion:.3f}，耦合度 {coupling:.3f}。",
                f"规模：{len(file_ids)} 个文件 / {line_count} 行 / 约 {token_count} Token；上限为 "
                f"{config.max_files_per_module} 文件 / {config.max_lines_per_module} 行 / {config.max_tokens_per_module} Token。",
            ]
            if top_relations:
                reasons.append("主要内部关系：" + "、".join(top_relations) + "。")
            if overlaps:
                reasons.append(
                    "与现有语义模块重叠最高的是 "
                    + f"{overlaps[0]['name']}（{overlaps[0]['overlap_files']} 个文件，{overlaps[0]['overlap_ratio']:.0%}）。"
                )
            modules.append({
                "module_key": module_key,
                "suggested_name": name,
                "responsibility": responsibility,
                "file_ids": file_ids,
                "files": [
                    {
                        "file_id": file_id,
                        "path": nodes[file_id]["path"],
                        "lines": nodes[file_id]["lines"],
                        "tokens": nodes[file_id]["tokens"],
                        "language": nodes[file_id]["language"],
                    }
                    for file_id in file_ids
                ],
                "file_count": len(file_ids),
                "line_count": line_count,
                "estimated_tokens": token_count,
                "internal_weight": round(internal_weight, 6),
                "external_weight": round(external_weight, 6),
                "cohesion": round(cohesion, 6),
                "coupling": round(coupling, 6),
                "boundary_score": round(cohesion * (1.0 - coupling), 6),
                "top_relations": top_relations,
                "evidence": evidence,
                "existing_module_overlaps": overlaps,
                "rationale": reasons,
                "over_limit": over_limit,
                "apply_hint": {
                    "operation": "declare_module",
                    "module_name": name,
                    "module_function": responsibility,
                    "file_ids": file_ids,
                },
            })
        return modules

    def _suggest_name(self, file_ids: list[str], nodes: dict[str, dict[str, Any]]) -> str:
        parents = Counter(nodes[file_id]["parent_path"] for file_id in file_ids)
        if len(parents) == 1:
            return parents.most_common(1)[0][0]
        common = self._common_prefix([nodes[file_id]["path"] for file_id in file_ids])
        if common:
            return common
        first, second = [parent for parent, _ in parents.most_common(2)]
        return f"{first} + {second}"

    @staticmethod
    def _common_prefix(paths: list[str]) -> str:
        if not paths:
            return ""
        split_paths = [Path(path).parts for path in paths]
        common: list[str] = []
        for parts in zip(*split_paths):
            if len(set(parts)) != 1:
                break
            common.append(parts[0])
        if len(common) >= 2:
            return "/".join(common[:-1]) if len(common) == len(split_paths[0]) else "/".join(common)
        return ""

    def _suggest_responsibility(self, name: str, top_relations: list[str]) -> str:
        for prefix, description in PREFIX_RESPONSIBILITIES.items():
            if name == prefix or name.startswith(prefix + "/"):
                return description
        if top_relations:
            return "边界候选：" + "、".join(top_relations) + " 关系较密的文件集合"
        return "边界候选：由规模约束与目录亲和关系形成的文件集合"

    def _attach_cross_module_edges(
        self,
        modules: list[dict[str, Any]],
        nodes: dict[str, dict[str, Any]],
        edges: dict[tuple[str, str], dict[str, Any]],
    ) -> None:
        owner: dict[str, str] = {}
        for module in modules:
            for file_id in module["file_ids"]:
                owner[file_id] = module["module_key"]
            module["neighbor_modules"] = []
        cross: dict[tuple[str, str], dict[str, Any]] = {}
        for (left_id, right_id), edge in edges.items():
            left = owner.get(left_id)
            right = owner.get(right_id)
            if left is None or right is None or left == right:
                continue
            pair = (left, right) if left < right else (right, left)
            item = cross.setdefault(pair, {"weight": 0.0, "relations": Counter()})
            item["weight"] += float(edge["weight"])
            for relation, count in edge["relations"].items():
                item["relations"][relation] += int(count)
        by_module: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for (left, right), item in cross.items():
            payload_left = {
                "module_key": right,
                "weight": round(float(item["weight"]), 6),
                "relations": dict(sorted(item["relations"].items())),
            }
            payload_right = {
                "module_key": left,
                "weight": round(float(item["weight"]), 6),
                "relations": dict(sorted(item["relations"].items())),
            }
            by_module[left].append(payload_left)
            by_module[right].append(payload_right)
        for module in modules:
            neighbors = sorted(
                by_module.get(module["module_key"], []),
                key=lambda item: (-float(item["weight"]), str(item["module_key"])),
            )[:5]
            module["neighbor_modules"] = neighbors

    def _modularity(
        self,
        communities: list[list[str]],
        nodes: dict[str, dict[str, Any]],
        edges: dict[tuple[str, str], dict[str, Any]],
    ) -> float:
        total_weight = sum(float(edge["weight"]) for edge in edges.values())
        if total_weight <= 0:
            return 0.0
        modularity = 0.0
        for file_ids in communities:
            member_set = set(file_ids)
            internal_weight = sum(
                float(edge["weight"])
                for pair, edge in edges.items()
                if pair[0] in member_set and pair[1] in member_set
            )
            volume = sum(float(nodes[file_id]["degree"]) for file_id in file_ids)
            modularity += internal_weight / total_weight - (volume / (2.0 * total_weight)) ** 2
        return modularity

    def _existing_module_overlaps(self, project_id: str) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT sm.module_id, sm.name, si.reference_id AS file_id "
            "FROM semantic_modules sm "
            "JOIN semantic_relations sr ON sr.source_type = 'module' AND sr.source_id = sm.module_id "
            "AND sr.relation_type = 'realized_by' AND sr.target_type = 'implementation' AND sr.state = 'active' "
            "JOIN semantic_implementations si ON si.implementation_id = sr.target_id "
            "WHERE si.reference_type = 'file' AND (si.project_id IS NULL OR si.project_id = ?) "
            "ORDER BY sm.module_id",
            (project_id,),
        ).fetchall()
        modules: dict[str, dict[str, Any]] = {}
        for row in rows:
            module_id = str(row["module_id"])
            entry = modules.setdefault(module_id, {"module_id": module_id, "name": str(row["name"]), "file_ids": set()})
            entry["file_ids"].add(str(row["file_id"]))
        return list(modules.values())

    @staticmethod
    def _overlaps_for(file_ids: list[str], existing: list[dict[str, Any]]) -> list[dict[str, Any]]:
        members = set(file_ids)
        overlaps: list[dict[str, Any]] = []
        for module in existing:
            overlap_files = len(members & module["file_ids"])
            if overlap_files <= 0:
                continue
            overlaps.append({
                "module_id": module["module_id"],
                "name": module["name"],
                "overlap_files": overlap_files,
                "overlap_ratio": round(overlap_files / max(1, len(members)), 4),
            })
        overlaps.sort(key=lambda item: (-item["overlap_files"], item["module_id"]))
        return overlaps[:3]

    @staticmethod
    def _weighted_average(modules: list[dict[str, Any]], key: str) -> float:
        total_files = sum(int(module["file_count"]) for module in modules)
        if total_files <= 0:
            return 0.0
        value = sum(float(module[key]) * int(module["file_count"]) for module in modules) / total_files
        return round(value, 6)

    @staticmethod
    def _boundary_score(modules: list[dict[str, Any]]) -> float:
        total_files = sum(int(module["file_count"]) for module in modules)
        if total_files <= 0:
            return 0.0
        value = sum(float(module["boundary_score"]) * int(module["file_count"]) for module in modules) / total_files
        return round(value, 6)

    @staticmethod
    def _warnings(
        nodes: dict[str, dict[str, Any]],
        edges: dict[tuple[str, str], dict[str, Any]],
        modules: list[dict[str, Any]],
        over_limit: list[str],
    ) -> list[str]:
        warnings: list[str] = []
        if not nodes:
            warnings.append("没有可分析的代码文件；可检查 path_prefixes、include_tests 或扩展名过滤。")
        elif not edges:
            warnings.append("代码文件之间没有可用关系边；结果主要由目录亲和关系形成。")
        if over_limit:
            warnings.append("以下模块自身超过硬限制，需要人工继续拆分：" + "、".join(over_limit))
        singletons = [module["module_key"] for module in modules if int(module["file_count"]) == 1]
        if singletons:
            warnings.append("存在单文件模块；可能是合理边界，也可能是弱关系导致的碎片：" + "、".join(singletons[:10]))
        return warnings
