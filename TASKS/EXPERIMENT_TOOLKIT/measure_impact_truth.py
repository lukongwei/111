"""用**正确方向**实测 impact：谁依赖于我（反向依赖闭包），不是我依赖谁。

上一版测量把正向导入闭包当成 ground truth，于是"不 import 任何模块"的
domain_enums 被算成精度 0%，得出"impact 是噪声"的错误结论。
正确口径：

    truth_reverse(X) = { Y | X ∈ forward_closure(Y) }

同时对比两种配置，判断新加的阈值/跳数限制是帮忙还是帮倒忙：
  current = 现行（MAX_HOPS=2, MIN_SCORE=0.55, 测试文件的 imports 不传播）
  legacy  = 旧行为（无跳数/分数限制）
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
from CORE.kernel import impact as impact_module  # noqa: E402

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


def forward_graph(arm: Path, modules) -> dict[str, set[str]]:
    """模块 → 它直接 import 的模块（只看 app/ 下的生产代码）。"""

    files = {p.relative_to(arm).as_posix(): p for p in (arm / "app").rglob("*.py")}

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
            targets: list[str] = []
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
    return direct


def reverse_truth(direct: dict[str, set[str]]) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    """直接反向依赖 / 传递反向依赖。"""

    direct_reverse: dict[str, set[str]] = {name: set() for name in direct}
    for source, targets in direct.items():
        for target in targets:
            direct_reverse.setdefault(target, set()).add(source)
    closure: dict[str, set[str]] = {}
    for name in direct:
        pending, seen = list(direct_reverse.get(name, ())), set()
        while pending:
            current = pending.pop()
            if current in seen:
                continue
            seen.add(current)
            pending.extend(direct_reverse.get(current, ()))
        closure[name] = seen
    return direct_reverse, closure


def evaluate(project_id, arm, label, database, kernel, config: str, modules, truth_direct, truth_closure):
    if config == "legacy":
        impact_module.MAX_HOPS = 99
        impact_module.MIN_SCORE = 0.0
        impact_module.RELATION_WEIGHTS = {"imports": 0.80, "tests": 0.90, "calls": 0.90, "contains": 0.70}
    elif config == "imports_only":
        # 变体：calls 不参与传播（导入关系足够表达"谁依赖我"），看精度能否上去
        impact_module.MAX_HOPS = 2
        impact_module.MIN_SCORE = 0.55
        impact_module.RELATION_WEIGHTS = {"imports": 0.80, "tests": 0.90, "calls": 0.0, "contains": 0.70}
    else:
        impact_module.MAX_HOPS = 2
        impact_module.MIN_SCORE = 0.55
        impact_module.RELATION_WEIGHTS = {"imports": 0.80, "tests": 0.90, "calls": 0.90, "contains": 0.70}
    rows = []
    for module_id, info in modules.items():
        candidates = {str(item["name"]) for item in kernel.impact(project_id, "module", module_id)}
        real = truth_closure.get(info["name"], set())
        hit = candidates & real
        rows.append({
            "name": info["name"], "n": len(candidates), "truth": len(real),
            "precision": len(hit) / len(candidates) if candidates else None,
            "recall": len(hit) / len(real) if real else None,
            "missed": sorted(real - candidates),
        })
    precisions = [r["precision"] for r in rows if r["precision"] is not None]
    recalls = [r["recall"] for r in rows if r["recall"] is not None]
    avg_n = sum(r["n"] for r in rows) / len(rows) if rows else 0
    print(f"\n  [{config}] 平均候选 {avg_n:.1f}；"
          f"平均精度 {sum(precisions)/len(precisions):.0%}；"
          f"平均召回 {sum(recalls)/len(recalls):.0%}" if precisions and recalls else f"  [{config}] 无数据")
    print(f"    {'模块':<24}{'候选':>5}{'真实反向依赖':>13}{'精度':>8}{'召回':>8}")
    for r in rows:
        fmt = lambda v: "    -" if v is None else f"{v:>7.0%}"
        print(f"    {r['name']:<24}{r['n']:>5}{r['truth']:>13}{fmt(r['precision'])}{fmt(r['recall'])}")
    missed = {r["name"]: r["missed"] for r in rows if r["missed"]}
    if missed:
        print(f"    漏掉的反向依赖: {missed}")
    return {"config": config, "avg_candidates": avg_n,
            "precision": sum(precisions)/len(precisions) if precisions else None,
            "recall": sum(recalls)/len(recalls) if recalls else None, "rows": rows}


def main() -> int:
    database = IndexDatabase(INDEX_DB)
    try:
        for project_id, arm, label in TARGETS:
            if not arm.is_dir():
                continue
            index = IndexService(database)
            index.index_code(project_id)
            kernel = WorkspaceKernel(database)
            modules = semantic_modules(database.connection, project_id)
            direct = forward_graph(arm, modules)
            _, closure = reverse_truth(direct)
            print("=" * 78)
            print(f"{label}（{project_id}）  模块 {len(modules)} 个")
            evaluate(project_id, arm, label, database, kernel, "legacy", modules, direct, closure)
            evaluate(project_id, arm, label, database, kernel, "current", modules, direct, closure)
            evaluate(project_id, arm, label, database, kernel, "imports_only", modules, direct, closure)
    finally:
        database.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
