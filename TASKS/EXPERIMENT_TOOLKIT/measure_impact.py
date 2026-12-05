"""重建代码索引并实测 impact 的区分度/精度/召回。

用法：python measure_impact.py

对两个项目各做一次：
  1. `index_code` 重建（用新的"按导入绑定匹配 calls"逻辑）；
  2. 对每个语义模块查一次 impact；
  3. 与代码真实导入图（AST 实测）对拍，输出精度/召回/候选数。
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
ROOT = BASE.parents[2]
sys.path.insert(0, str(ROOT))

from CORE.index import IndexDatabase, IndexService  # noqa: E402
from CORE.kernel import WorkspaceKernel  # noqa: E402

INDEX_DB = ROOT / "DASHBOARD" / "data" / "index.sqlite3"
TARGETS = [
    ("P-000014", BASE.parent / "minitaskflow-ab" / "on" / "minitaskflow", "MiniTaskFlow"),
    ("P-000015", BASE / "on" / "libflow", "LibFlow"),
]


def semantic_modules(connection, project_id):
    modules = {}
    for row in connection.execute(
        "SELECT m.module_id, m.name FROM semantic_modules m "
        "JOIN semantic_project_objects o ON o.object_id = m.module_id "
        "WHERE o.project_id = ? AND o.object_type = 'module' ORDER BY m.module_id",
        (project_id,),
    ):
        modules[str(row["module_id"])] = {"name": str(row["name"]), "files": []}
    for module_id, info in modules.items():
        for row in connection.execute(
            "SELECT si.reference_type, si.reference_id FROM semantic_relations sr "
            "JOIN semantic_implementations si ON si.implementation_id = sr.target_id "
            "WHERE sr.source_id = ? AND sr.relation_type = 'realized_by' "
            "AND sr.state = 'active' AND si.state = 'active'", (module_id,),
        ):
            if str(row["reference_type"]) != "file":
                continue
            file_row = connection.execute(
                "SELECT current_path FROM files WHERE file_id = ?", (row["reference_id"],)
            ).fetchone()
            if file_row:
                info["files"].append(str(file_row["current_path"]))
    return modules


def closure_graph(arm: Path, modules) -> dict[str, set[str]]:
    files = {p.relative_to(arm).as_posix(): p for p in arm.rglob("*.py")
             if "tests" not in p.parts}

    def as_module(relative: str) -> str:
        trimmed = relative[:-3] if relative.endswith(".py") else relative
        if trimmed.endswith("/__init__"):
            trimmed = trimmed[: -len("/__init__")]
        return trimmed.replace("/", ".")

    path_to_module = {as_module(r): r for r in files}
    file_to_modules: dict[str, set[str]] = {}
    for info in modules.values():
        for relative in info["files"]:
            file_to_modules.setdefault(relative, set()).add(info["name"])
    direct: dict[str, set[str]] = {info["name"]: set() for info in modules.values()}
    for relative, path in files.items():
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
        except (SyntaxError, OSError):
            continue
        package = Path(relative).with_suffix("").parts[:-1]
        for node in ast.walk(tree):
            targets = []
            if isinstance(node, ast.Import):
                targets = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    keep = len(package) - (node.level - 1)
                    base = ".".join([*package[:keep], *(node.module or "").split(".")]).strip(".")
                else:
                    base = node.module or ""
                if base:
                    targets.append(base)
                    targets.extend(f"{base}.{a.name}" for a in node.names)
            for target in targets:
                resolved = path_to_module.get(target) or path_to_module.get(f"{target}.__init__")
                if resolved is None:
                    continue
                for source in file_to_modules.get(relative, set()):
                    for destination in file_to_modules.get(resolved, set()):
                        if source != destination:
                            direct[source].add(destination)
    closure = {}
    for name in direct:
        pending, seen = list(direct[name]), set()
        while pending:
            current = pending.pop()
            if current in seen:
                continue
            seen.add(current)
            pending.extend(direct.get(current, ()))
        closure[name] = seen
    return closure


def run(project_id: str, arm: Path, label: str, database: IndexDatabase) -> dict:
    connection = database.connection
    index = IndexService(database)
    code = index.index_code(project_id)
    kernel = WorkspaceKernel(database)
    modules = semantic_modules(connection, project_id)
    truth = closure_graph(arm, modules)

    rows = []
    for module_id, info in modules.items():
        candidates = {str(item["name"]) for item in kernel.impact(project_id, "module", module_id)}
        real = truth.get(info["name"], set())
        hit = candidates & real
        rows.append({
            "name": info["name"], "candidates": len(candidates), "truth": len(real),
            "precision": len(hit) / len(candidates) if candidates else None,
            "recall": len(hit) / len(real) if real else None,
            "direct": sum(1 for item in kernel.impact(project_id, "module", module_id) if item.get("direct")),
        })
    avg_candidates = sum(r["candidates"] for r in rows) / len(rows) if rows else 0
    precisions = [r["precision"] for r in rows if r["precision"] is not None]
    recalls = [r["recall"] for r in rows if r["recall"] is not None]
    print("=" * 74)
    print(f"{label}（{project_id}）  关系 {code.get('relations')} 条；模块 {len(modules)} 个")
    print(f"  {'模块':<18}{'候选':>5}{'其中直接':>9}{'真实下游':>9}{'精度':>8}{'召回':>8}")
    for r in rows:
        fmt = lambda v: "   -" if v is None else f"{v:>7.0%}"
        print(f"  {r['name']:<18}{r['candidates']:>5}{r['direct']:>9}{r['truth']:>9}"
              f"{fmt(r['precision'])}{fmt(r['recall'])}")
    print(f"  平均候选数 {avg_candidates:.1f}（项目共 {len(modules)} 个模块）")
    if precisions:
        print(f"  平均精度 {sum(precisions)/len(precisions):.0%}；"
              f"平均召回 {sum(recalls)/len(recalls):.0%}")
    return {"project": project_id, "avg_candidates": avg_candidates,
            "precision": sum(precisions)/len(precisions) if precisions else None,
            "recall": sum(recalls)/len(recalls) if recalls else None, "rows": rows}


def main() -> int:
    database = IndexDatabase(INDEX_DB)
    try:
        for project_id, arm, label in TARGETS:
            if not arm.is_dir():
                print(f"跳过 {label}：{arm} 不存在")
                continue
            run(project_id, arm, label, database)
    finally:
        database.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
