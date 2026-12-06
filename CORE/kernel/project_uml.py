"""Chinese UML/view models derived from existing project facts.

The builder is read-only. It turns Index facts and Semantic Layer mappings
into three small diagrams that the browser can render without external assets.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from CORE.index.database import IndexDatabase
from CORE.index.service import IndexService
from CORE.kernel.module_planner import ModulePlanner, ModulePlannerConfig
from CORE.semantic.service import SemanticService


KIND_LABELS = {
    "problem": "问题 P",
    "goal": "目标 G",
    "module": "模块 M",
    "implementation": "实现 I",
    "file": "文件",
    "class": "类",
    "method": "方法",
}

RELATION_LABELS = {
    "imports": "导入",
    "calls": "调用",
    "contains": "包含",
    "tests": "测试",
    "realized_by": "由实现",
    "implements": "实现目标",
    "derives": "推导",
    "depends_on": "依赖",
    "supports": "支持",
    "related_to": "相关",
    "conflict": "冲突",
    "part_of": "属于",
}


class ProjectUmlService:
    """Build Chinese, path-aware UML-style diagrams for one project."""

    def __init__(
        self,
        database: IndexDatabase,
        index: IndexService | None = None,
        semantic: SemanticService | None = None,
        planner: ModulePlanner | None = None,
    ) -> None:
        self.database = database
        self.connection = database.connection
        self.index = index or IndexService(database)
        self.semantic = semantic or SemanticService(database)
        self.planner = planner or ModulePlanner(database, index=self.index, semantic=self.semantic)

    def build(self, project_id: str, max_nodes: int = 24) -> dict[str, Any]:
        project_id = str(project_id or "").strip()
        if not project_id:
            raise ValueError("project_id must not be empty")
        max_nodes = int(max_nodes)
        if max_nodes < 6 or max_nodes > 80:
            raise ValueError("max_nodes must be between 6 and 80")
        project = self.index.get_project(project_id)
        files = self._file_map(project_id)
        symbols = self._symbol_map(project_id)
        modules, planner_edges = self._modules(project_id, files, symbols)
        semantic_diagram = self._semantic_diagram(project_id, modules, max_nodes)
        module_diagram = self._module_diagram(project_id, modules, planner_edges, max_nodes)
        file_diagram = self._file_diagram(project_id, files, symbols, max_nodes)
        class_diagram = self._class_diagram(project_id, max_nodes)
        return {
            "project": {
                "project_id": project_id,
                "name": project.name,
                "root_path": str(project.root_path),
            },
            "summary": {
                "file_count": len(files),
                "module_count": len(modules),
                "diagram_count": 4,
                "max_nodes": max_nodes,
            },
            "purpose": "把项目从代码文件清单翻译成四张中文 UML 图：为什么存在、由哪些模块承担、物理文件在哪、类与方法怎么组织。",
            "diagrams": [semantic_diagram, module_diagram, file_diagram, class_diagram],
            "reading_guide": [
                "先把图看成 G=(V,E)：圆角框是节点 V，箭头是关系 E。",
                "节点的 degree 表示与它相连的关系数；度数越高，说明它越处在项目关系中心。",
                "P→G→M→I 是解释链；M 是语义模块，不等于单个文件；I 节点会把同一模块的文件聚合显示。",
                "路径始终是项目相对路径，可在代码浏览中继续追踪。",
            ],
        }

    # ------------------------------------------------------------------
    # Fact maps
    # ------------------------------------------------------------------
    def _file_map(self, project_id: str) -> dict[str, dict[str, Any]]:
        return {
            str(row["file_id"]): {
                "file_id": str(row["file_id"]),
                "path": str(row["current_path"]).replace("\\", "/"),
                "language": row["language"],
                "size": int(row["size"]),
            }
            for row in self.connection.execute(
                "SELECT file_id, current_path, language, size FROM files "
                "WHERE project_id = ? AND status = 'active' ORDER BY current_path",
                (project_id,),
            ).fetchall()
        }

    def _symbol_map(self, project_id: str) -> dict[str, str]:
        return {
            str(row["symbol_id"]): str(row["file_id"])
            for row in self.connection.execute(
                "SELECT symbol_id, file_id FROM symbols WHERE project_id = ?",
                (project_id,),
            ).fetchall()
        }

    # ------------------------------------------------------------------
    # Module extraction: semantic modules first, planner fallback second
    # ------------------------------------------------------------------
    def _modules(
        self,
        project_id: str,
        files: dict[str, dict[str, Any]],
        symbols: dict[str, str],
    ) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
        modules: dict[str, dict[str, Any]] = {}
        rows = self.connection.execute(
            "SELECT m.module_id, m.name, m.function, m.primary_goal_id, "
            "si.implementation_id, si.reference_type, si.reference_id, si.project_id "
            "FROM semantic_modules m "
            "JOIN semantic_relations sr ON sr.source_type = 'module' "
            "AND sr.source_id = m.module_id AND sr.relation_type = 'realized_by' "
            "AND sr.target_type = 'implementation' AND sr.state = 'active' "
            "AND NOT EXISTS (SELECT 1 FROM semantic_relations superseding "
            "WHERE superseding.supersedes_relation_id = sr.relation_id) "
            "JOIN semantic_implementations si ON si.implementation_id = sr.target_id "
            "WHERE m.state <> 'deprecated' AND si.state <> 'deprecated' "
            "AND (si.project_id IS NULL OR si.project_id = ?) "
            "ORDER BY m.module_id",
            (project_id,),
        ).fetchall()
        for row in rows:
            module_id = str(row["module_id"])
            path_info = self._resolve_reference(
                str(row["reference_type"]), str(row["reference_id"]), files, symbols
            )
            entry = modules.setdefault(module_id, {
                "module_id": module_id,
                "name": str(row["name"]),
                "purpose": str(row["function"] or row["name"]),
                "goal_id": str(row["primary_goal_id"] or "") or None,
                "paths": set(),
                "file_ids": set(),
            })
            if path_info is not None:
                file_id, path = path_info
                entry["paths"].add(path)
                entry["file_ids"].add(file_id)
        for entry in modules.values():
            entry["paths"] = sorted(entry["paths"])
            entry["file_ids"] = sorted(entry["file_ids"])
            entry["source"] = "semantic"
        if modules:
            return modules, []

        proposal = self.planner.propose(
            project_id,
            config=ModulePlannerConfig(
                max_files_per_module=6,
                target_lines_per_module=1500,
                max_lines_per_module=2200,
                max_tokens_per_module=30000,
            ),
        )
        planner_edges: list[dict[str, Any]] = []
        for item in proposal.get("modules") or []:
            module_id = str(item["module_key"])
            modules[module_id] = {
                "module_id": module_id,
                "name": str(item["suggested_name"]),
                "purpose": str(item["responsibility"]),
                "goal_id": None,
                "paths": [str(file["path"]) for file in item.get("files") or []],
                "file_ids": [str(file_id) for file_id in item.get("file_ids") or []],
                "source": "planner",
            }
            for neighbor in item.get("neighbor_modules") or []:
                planner_edges.append({
                    "source": module_id,
                    "target": str(neighbor["module_key"]),
                    "label": "代码关系",
                    "relation_type": "imports",
                    "weight": float(neighbor.get("weight") or 0.0),
                })
        return modules, planner_edges

    @staticmethod
    def _resolve_reference(
        reference_type: str,
        reference_id: str,
        files: dict[str, dict[str, Any]],
        symbols: dict[str, str],
    ) -> tuple[str, str] | None:
        if reference_type == "file":
            file_id = reference_id
        elif reference_type == "symbol":
            file_id = symbols.get(reference_id, "")
        else:
            return None
        item = files.get(file_id)
        return (file_id, str(item["path"])) if item is not None else None

    # ------------------------------------------------------------------
    # Diagram 1: P -> G -> M -> I
    # ------------------------------------------------------------------
    def _semantic_diagram(
        self,
        project_id: str,
        modules: dict[str, dict[str, Any]],
        max_nodes: int,
    ) -> dict[str, Any]:
        relations = self._live_semantic_relations()
        goals = {
            str(row["goal_id"]): dict(row)
            for row in self.connection.execute(
                "SELECT * FROM semantic_goals WHERE state <> 'deprecated'"
            ).fetchall()
        }
        problems = {
            str(row["problem_id"]): dict(row)
            for row in self.connection.execute(
                "SELECT * FROM semantic_problems WHERE state <> 'deprecated'"
            ).fetchall()
        }
        module_limit = max(1, (max_nodes - 2) // 2)
        selected = sorted(
            modules.values(),
            key=lambda item: (-len(item.get("file_ids") or []), item["module_id"]),
        )[:module_limit]
        selected_ids = {item["module_id"] for item in selected}

        goal_edges: dict[str, set[str]] = defaultdict(set)
        for relation in relations:
            if (
                relation["source_type"] == "module"
                and str(relation["source_id"]) in selected_ids
                and relation["target_type"] == "goal"
                and str(relation["target_id"]) in goals
            ):
                goal_edges[str(relation["source_id"])].add(str(relation["target_id"]))
        for item in selected:
            if item.get("goal_id") in goals:
                goal_edges[item["module_id"]].add(str(item["goal_id"]))

        selected_goal_ids = sorted({goal_id for ids in goal_edges.values() for goal_id in ids})[:1]
        problem_edges: dict[str, set[str]] = defaultdict(set)
        for relation in relations:
            if (
                relation["source_type"] == "problem"
                and relation["target_type"] == "goal"
                and str(relation["target_id"]) in selected_goal_ids
                and str(relation["source_id"]) in problems
            ):
                problem_edges[str(relation["source_id"])].add(str(relation["target_id"]))
        selected_problem_ids = sorted(problem_edges)[:1]

        nodes_by_id: dict[str, dict[str, Any]] = {}

        def add_node(node_id: str, label: str, kind: str, level: int, purpose: str,
                     paths: list[str] | None = None, meta: dict[str, Any] | None = None) -> None:
            nodes_by_id[node_id] = {
                "id": node_id,
                "label": label,
                "kind": kind,
                "kind_label": KIND_LABELS.get(kind, kind),
                "level": level,
                "purpose": purpose or "尚未填写说明",
                #: 前端优先展示 function（这个节点"负责什么"），而不是名字/文件名。
                "function": purpose or "尚未填写说明",
                "paths": sorted(set(paths or [])),
                "degree": 0,
                "meta": meta or {},
            }
        for problem_id in selected_problem_ids:
            item = problems[problem_id]
            add_node(
                problem_id,
                str(item.get("title") or problem_id),
                "problem",
                0,
                str(item.get("definition") or item.get("formalization") or "已声明问题"),
            )
        for goal_id in selected_goal_ids:
            item = goals[goal_id]
            add_node(
                goal_id,
                str(item.get("title") or goal_id),
                "goal",
                1,
                str(item.get("description") or "已声明目标"),
            )
        for item in selected:
            add_node(
                item["module_id"],
                str(item["name"]),
                "module",
                2,
                str(item["purpose"]),
                [str(path) for path in item.get("paths") or []],
                {"file_count": len(item.get("paths") or []), "source": item.get("source")},
            )
            add_node(
                f"IG:{item['module_id']}",
                f"I · {item['name']}",
                "implementation",
                3,
                "聚合该模块的物理实现文件；路径可直接定位到代码。",
                [str(path) for path in item.get("paths") or []],
                {"module_id": item["module_id"], "file_count": len(item.get("paths") or [])},
            )

        edges: list[dict[str, Any]] = []
        for problem_id, goal_ids in problem_edges.items():
            for goal_id in sorted(goal_ids & set(selected_goal_ids)):
                edges.append(self._edge(problem_id, goal_id, "derives", "推导出目标"))
        for module_id, goal_ids in goal_edges.items():
            for goal_id in sorted(goal_ids & set(selected_goal_ids)):
                edges.append(self._edge(goal_id, module_id, "implements", "由模块承担"))
        for item in selected:
            edges.append(self._edge(
                item["module_id"],
                f"IG:{item['module_id']}",
                "realized_by",
                f"由 {len(item.get('paths') or [])} 个文件实现",
            ))

        self._apply_degrees(nodes_by_id, edges)
        truncated = len(modules) > len(selected)
        return {
            "id": "semantic",
            "title": "P → G → M → I 语义追溯图",
            "uml_type": "UML 组件/依赖图（简化）",
            "layout": "layered",
            "purpose": "回答这段代码为什么存在：从问题 P，到目标 G，到模块 M，再到物理实现 I。",
            "math_hint": "把 P、G、M、I 看成四类节点集合；箭头表示关系。I 节点不是单个文件，而是同一模块实现文件的等价类/商集。",
            "nodes": sorted(nodes_by_id.values(), key=lambda item: (int(item["level"]), item["id"])),
            "edges": edges,
            "legend": [
                {"label": "问题 P", "kind": "problem"},
                {"label": "目标 G", "kind": "goal"},
                {"label": "模块 M", "kind": "module"},
                {"label": "实现 I（文件聚合）", "kind": "implementation"},
            ],
            "truncated": truncated,
            "note": (
                f"为保持可读性，只展示 {len(selected)} 个模块；其余模块可在代码浏览或语义页继续查看。"
                if truncated else "已展示当前项目的全部可追溯模块。"
            ),
        }

    def _live_semantic_relations(self) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT * FROM semantic_relations sr WHERE sr.state = 'active' "
            "AND NOT EXISTS (SELECT 1 FROM semantic_relations superseding "
            "WHERE superseding.supersedes_relation_id = sr.relation_id) "
            "ORDER BY sr.relation_id"
        ).fetchall()
        return [dict(row) for row in rows]

    # ------------------------------------------------------------------
    # Diagram 2: module component graph
    # ------------------------------------------------------------------
    def _module_diagram(
        self,
        project_id: str,
        modules: dict[str, dict[str, Any]],
        planner_edges: list[dict[str, Any]],
        max_nodes: int,
    ) -> dict[str, Any]:
        if not modules:
            return self._empty_diagram(
                "modules", "模块组件图", "UML 组件图",
                "当前项目还没有可用模块。请先建立语义模块，或运行模块边界建议。",
            )
        file_to_module: dict[str, str] = {}
        for module_id, item in modules.items():
            for file_id in item.get("file_ids") or []:
                file_to_module[str(file_id)] = module_id
        edge_counts: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)
        for item in planner_edges:
            source = str(item.get("source"))
            target = str(item.get("target"))
            if source in modules and target in modules and source != target:
                pair = (source, target) if source < target else (target, source)
                edge_counts[pair]["代码关系"] += 1
        if file_to_module:
            files = self._file_map(project_id)
            symbols = self._symbol_map(project_id)
            for (left_file, right_file), relations in self._file_edges(project_id, files, symbols).items():
                left = file_to_module.get(left_file)
                right = file_to_module.get(right_file)
                if left is None or right is None or left == right:
                    continue
                pair = (left, right) if left < right else (right, left)
                for relation, count in relations.items():
                    edge_counts[pair][RELATION_LABELS.get(relation, relation)] += int(count)
        for relation in self._live_semantic_relations():
            if (
                relation["source_type"] == "module"
                and relation["target_type"] == "module"
                and relation["relation_type"] == "depends_on"
            ):
                source, target = str(relation["source_id"]), str(relation["target_id"])
                if source in modules and target in modules and source != target:
                    pair = (source, target) if source < target else (target, source)
                    edge_counts[pair]["语义依赖"] += 1

        degree: Counter[str] = Counter()
        for (left, right), counts in edge_counts.items():
            degree[left] += sum(counts.values())
            degree[right] += sum(counts.values())
        selected = sorted(
            modules.values(),
            key=lambda item: (-degree[item["module_id"]], -len(item.get("paths") or []), item["module_id"]),
        )[:max_nodes]
        selected_ids = {item["module_id"] for item in selected}
        nodes = []
        for item in selected:
            nodes.append({
                "id": item["module_id"],
                "label": item["name"],
                "kind": "module",
                "kind_label": KIND_LABELS["module"],
                "level": 0,
                "purpose": item["purpose"],
                "paths": item["paths"],
                "degree": degree[item["module_id"]],
                "meta": {"file_count": len(item["paths"]), "source": item.get("source")},
            })
        edges = []
        for (left, right), counts in sorted(edge_counts.items()):
            if left not in selected_ids or right not in selected_ids:
                continue
            description = "、".join(f"{name} {count}" for name, count in sorted(counts.items()))
            edges.append(self._edge(left, right, "depends_on", description))
        truncated = len(modules) > len(selected)
        return {
            "id": "modules",
            "title": "模块组件图",
            "uml_type": "UML 组件图",
            "layout": "circular",
            "purpose": "回答系统由哪些模块组成、谁依赖谁：节点是语义模块 M，箭头是模块间工程依赖。",
            "math_hint": "把模块看成图 G=(V,E) 的节点；边越少越接近低耦合。节点 degree 越高，说明它越处在依赖网络中心。",
            "nodes": nodes,
            "edges": edges,
            "legend": [{"label": "语义模块 M", "kind": "module"}],
            "truncated": truncated,
            "note": (
                f"为保持可读性，只展示依赖度最高的 {len(selected)} 个模块。"
                if truncated else "已展示当前项目的全部模块。"
            ),
        }

    # ------------------------------------------------------------------
    # File-level relations shared by module and file diagrams
    # ------------------------------------------------------------------
    def _file_edges(
        self,
        project_id: str,
        files: dict[str, dict[str, Any]],
        symbols: dict[str, str],
    ) -> dict[tuple[str, str], Counter[str]]:
        counts: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)

        def owner(object_type: str, object_id: str) -> str | None:
            if object_type == "file" and object_id in files:
                return object_id
            if object_type == "symbol":
                file_id = symbols.get(object_id)
                return file_id if file_id in files else None
            return None

        rows = self.connection.execute(
            "SELECT source_type, source_id, relation_type, target_type, target_id "
            "FROM relations WHERE project_id = ? "
            "AND relation_type IN ('imports', 'calls', 'tests', 'contains') "
            "ORDER BY relation_id",
            (project_id,),
        ).fetchall()
        for row in rows:
            left = owner(str(row["source_type"]), str(row["source_id"]))
            right = owner(str(row["target_type"]), str(row["target_id"]))
            if left is None or right is None or left == right:
                continue
            pair = (left, right) if left < right else (right, left)
            counts[pair][str(row["relation_type"])] += 1
        return counts

    # ------------------------------------------------------------------
    # Diagram 3: file dependency graph
    # ------------------------------------------------------------------
    def _file_diagram(
        self,
        project_id: str,
        files: dict[str, dict[str, Any]],
        symbols: dict[str, str],
        max_nodes: int,
    ) -> dict[str, Any]:
        if not files:
            return self._empty_diagram(
                "files", "文件依赖图", "UML 依赖图（简化）",
                "当前项目还没有已索引文件。",
            )
        edge_counts = self._file_edges(project_id, files, symbols)
        degree: Counter[str] = Counter()
        for (left, right), counts in edge_counts.items():
            degree[left] += sum(counts.values())
            degree[right] += sum(counts.values())
        selected = sorted(
            files.values(),
            key=lambda item: (-degree[item["file_id"]], item["path"]),
        )[:max_nodes]
        selected_ids = {item["file_id"] for item in selected}
        purposes = self._implementation_meanings(project_id, symbols)
        nodes = []
        for item in selected:
            file_id = item["file_id"]
            language = item.get("language") or "未知语言"
            purpose = purposes.get(file_id) or f"{language} 代码文件；在关系图中有 {degree[file_id]} 条连接。"
            nodes.append({
                "id": file_id,
                "label": item["path"].split("/")[-1],
                "kind": "file",
                "kind_label": KIND_LABELS["file"],
                "level": 0,
                "purpose": purpose,
                "paths": [item["path"]],
                "degree": degree[file_id],
                "meta": {"language": language, "size": item["size"]},
            })
        edges = []
        for (left, right), counts in sorted(edge_counts.items()):
            if left not in selected_ids or right not in selected_ids:
                continue
            relations = "、".join(
                f"{RELATION_LABELS.get(relation, relation)} {count}"
                for relation, count in sorted(counts.items())
            )
            edges.append(self._edge(left, right, "related_to", relations))
        truncated = len(files) > len(selected)
        return {
            "id": "files",
            "title": "文件依赖图",
            "uml_type": "UML 依赖图（简化）",
            "layout": "circular",
            "purpose": "回答物理上谁依赖谁：节点是真实文件，箭头是导入、调用、测试和包含关系。",
            "math_hint": "这是最接近代码事实的图：V 是文件，E 是代码关系。先看高度数节点，它们通常是修改时的高影响区域。",
            "nodes": nodes,
            "edges": edges,
            "legend": [{"label": "文件", "kind": "file"}],
            "truncated": truncated,
            "note": (
                f"为保持可读性，只展示关系度最高的 {len(selected)} 个文件。"
                if truncated else "已展示当前项目的全部文件。"
            ),
        }

    def _implementation_meanings(self, project_id: str, symbols: dict[str, str]) -> dict[str, str]:
        meanings: dict[str, str] = {}
        rows = self.connection.execute(
            "SELECT reference_type, reference_id, observed_meaning "
            "FROM semantic_implementations WHERE state <> 'deprecated' "
            "AND (project_id IS NULL OR project_id = ?) ORDER BY implementation_id",
            (project_id,),
        ).fetchall()
        for row in rows:
            reference_type = str(row["reference_type"])
            reference_id = str(row["reference_id"])
            file_id = reference_id if reference_type == "file" else symbols.get(reference_id)
            if file_id and file_id not in meanings:
                meanings[file_id] = str(row["observed_meaning"] or "")
        return meanings

    # ------------------------------------------------------------------
    # Shared shaping helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _edge(source: str, target: str, relation_type: str, label: str) -> dict[str, Any]:
        return {
            "id": f"{source}->{target}:{relation_type}",
            "source": source,
            "target": target,
            "relation_type": relation_type,
            "relation_label": RELATION_LABELS.get(relation_type, relation_type),
            "label": label,
        }

    @staticmethod
    def _apply_degrees(nodes: dict[str, dict[str, Any]], edges: list[dict[str, Any]]) -> None:
        for edge in edges:
            source = edge.get("source")
            target = edge.get("target")
            if source in nodes:
                nodes[source]["degree"] = int(nodes[source]["degree"]) + 1
            if target in nodes:
                nodes[target]["degree"] = int(nodes[target]["degree"]) + 1

    # ------------------------------------------------------------------
    # Diagram 4: class diagram
    # ------------------------------------------------------------------
    def _class_diagram(self, project_id: str, max_nodes: int) -> dict[str, Any]:
        rows = self.connection.execute(
            "SELECT s.symbol_id, s.name, s.qualified_name, s.signature, s.docstring, "
            "s.start_line, s.end_line, f.current_path "
            "FROM symbols s JOIN files f ON f.file_id = s.file_id "
            "WHERE s.project_id = ? AND s.kind = 'class' AND f.status = 'active' "
            "ORDER BY s.qualified_name",
            (project_id,),
        ).fetchall()
        if not rows:
            return self._empty_diagram(
                "classes", "类图（Class Diagram）", "UML 类图",
                "当前项目没有可解析的 Python 类；类图依赖 AST 的 class / method 符号。",
            )
        classes: list[tuple[Any, list[Any]]] = []
        for row in rows:
            methods = self.connection.execute(
                "SELECT symbol_id, name, signature, start_line FROM symbols "
                "WHERE parent_symbol_id = ? ORDER BY start_line",
                (str(row["symbol_id"]),),
            ).fetchall()
            classes.append((row, methods))
        # 方法多的类更值得看；类数与方法数一起受 max_nodes 约束。
        classes.sort(key=lambda item: len(item[1]), reverse=True)
        max_classes = max(1, min(len(classes), max(2, max_nodes // 4)))
        selected = classes[:max_classes]
        method_slots = max(1, (max_nodes - len(selected)) // max(1, len(selected)))
        nodes: dict[str, dict[str, Any]] = {}
        edges: list[dict[str, Any]] = []
        for row, methods in selected:
            class_id = str(row["symbol_id"])
            path = str(row["current_path"]).replace("\\", "/")
            title = str(row["qualified_name"] or row["name"])
            doc = str(row["docstring"] or "").strip().splitlines()
            description = (doc[0].strip() if doc else "") or str(row["signature"] or "")
            nodes[class_id] = {
                "id": class_id,
                "label": title,
                "kind": "class",
                "kind_label": KIND_LABELS["class"],
                "level": 0,
                "purpose": description or "类（没有 docstring）",
                "function": description or "类（没有 docstring）",
                "paths": [path],
                "degree": 0,
                "meta": {"method_count": len(methods), "file": path},
            }
            for method in methods[:method_slots]:
                method_id = str(method["symbol_id"])
                signature = str(method["signature"] or method["name"])
                nodes[method_id] = {
                    "id": method_id,
                    "label": str(method["name"]),
                    "kind": "method",
                    "kind_label": KIND_LABELS["method"],
                    "level": 1,
                    "purpose": signature,
                    "function": signature,
                    "paths": [path],
                    "degree": 0,
                    "meta": {"class": title},
                }
                edges.append(self._edge(class_id, method_id, "contains", "内含方法"))
        self._apply_degrees(nodes, edges)
        return {
            "id": "classes",
            "title": "类图（Class Diagram）",
            "uml_type": "UML 类图（类 / 方法）",
            "layout": "layered",
            "purpose": "回答代码是怎么组织的：每个类负责什么、暴露了哪些方法。",
            "math_hint": "类图是二分图：类节点连接方法节点；同一文件里的多个类共享同一个宿主文件。",
            "nodes": sorted(nodes.values(), key=lambda item: (int(item["level"]), str(item["label"]))),
            "edges": edges,
            "legend": [{"label": "类", "kind": "class"}, {"label": "方法", "kind": "method"}],
            "truncated": len(classes) > len(selected),
            "note": (
                f"为保持可读性，只展示方法数最多的 {len(selected)} 个类；其余类可在代码浏览中查看。"
                if len(classes) > len(selected) else "已展示当前项目的全部可解析类。"
            ),
        }

    @staticmethod
    def _empty_diagram(diagram_id: str, title: str, uml_type: str, reason: str) -> dict[str, Any]:
        return {
            "id": diagram_id,
            "title": title,
            "uml_type": uml_type,
            "layout": "circular",
            "purpose": reason,
            "math_hint": "当前没有足够的节点或关系，因此图为空。",
            "nodes": [],
            "edges": [],
            "legend": [],
            "truncated": False,
            "note": reason,
        }
