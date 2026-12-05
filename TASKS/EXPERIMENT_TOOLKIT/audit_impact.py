"""量化审计：Workspace 的语义层与 impact 查询到底准不准。

三件事：
1. 结构审计：模块重复、未绑定文件、关系方向 vs AST 实测导入图；
2. impact 区分度：对每个模块查一次影响面，看不同模块返回的候选集是不是几乎一样；
3. impact 精度/召回：与真实（直接导入 / 传递闭包）下游集合对比。

只读。
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
import sys

BASE = Path(__file__).resolve().parent
ROOT = BASE.parents[2]
sys.path.insert(0, str(ROOT))

from CORE.index import IndexDatabase  # noqa: E402
from CORE.kernel import WorkspaceKernel  # noqa: E402

ARM = BASE / "on" / "libflow"
INDEX_DB = ROOT / "DASHBOARD" / "data" / "index.sqlite3"
PROJECT_ID = "P-000015"


def semantic_modules(connection) -> dict[str, dict]:
    modules: dict[str, dict] = {}
    for row in connection.execute(
        "SELECT m.module_id, m.name FROM semantic_modules m "
        "JOIN semantic_project_objects o ON o.object_id = m.module_id "
        "WHERE o.project_id = ? AND o.object_type = 'module' ORDER BY m.module_id",
        (PROJECT_ID,),
    ):
        modules[str(row["module_id"])] = {"name": str(row["name"]), "files": []}
    for module_id, info in modules.items():
        for row in connection.execute(
            "SELECT si.reference_type, si.reference_id FROM semantic_relations sr "
            "JOIN semantic_implementations si ON si.implementation_id = sr.target_id "
            "WHERE sr.source_id = ? AND sr.relation_type = 'realized_by' "
            "AND sr.state = 'active' AND si.state = 'active'",
            (module_id,),
        ):
            if str(row["reference_type"]) != "file":
                continue
            file_row = connection.execute(
                "SELECT current_path FROM files WHERE file_id = ?", (row["reference_id"],)
            ).fetchone()
            if file_row:
                info["files"].append(str(file_row["current_path"]))
    return modules


def true_graph(arm: Path, modules: dict[str, dict]) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    """(直接导入边, 传递闭包)，都映射到模块名。"""

    files = {path.relative_to(arm).as_posix(): path for path in (arm / "app").rglob("*.py")}

    def as_module(relative: str) -> str:
        trimmed = relative[:-3] if relative.endswith(".py") else relative
        if trimmed.endswith("/__init__"):
            trimmed = trimmed[: -len("/__init__")]
        return trimmed.replace("/", ".")

    path_to_module = {as_module(relative): relative for relative in files}
    file_to_modules: dict[str, set[str]] = {}
    for info in modules.values():
        for relative in info["files"]:
            file_to_modules.setdefault(relative, set()).add(info["name"])

    direct: dict[str, set[str]] = {info["name"]: set() for info in modules.values()}
    for relative, path in files.items():
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:
            continue
        package = Path(relative).with_suffix("").parts[:-1]
        for node in ast.walk(tree):
            targets: list[str] = []
            if isinstance(node, ast.Import):
                targets = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    keep = len(package) - (node.level - 1)
                    base = ".".join([*package[:keep], *(node.module or "").split(".")]).strip(".")
                else:
                    base = node.module or ""
                if base:
                    targets.append(base)
                    targets.extend(f"{base}.{alias.name}" for alias in node.names)
            for target in targets:
                resolved = path_to_module.get(target)
                if resolved is None:
                    for candidate in (f"{target}.__init__", target):
                        if candidate in path_to_module:
                            resolved = path_to_module[candidate]
                            break
                if resolved is None:
                    continue
                for source in file_to_modules.get(relative, set()):
                    for destination in file_to_modules.get(resolved, set()):
                        if source != destination:
                            direct.setdefault(source, set()).add(destination)

    closure = {name: set() for name in direct}
    for name in direct:
        pending, seen = list(direct.get(name, ())), set()
        while pending:
            current = pending.pop()
            if current in seen:
                continue
            seen.add(current)
            pending.extend(direct.get(current, ()))
        closure[name] = seen
    return direct, closure


def main() -> int:
    database = IndexDatabase(INDEX_DB)
    try:
        connection = database.connection
        kernel = WorkspaceKernel(database)
        modules = semantic_modules(connection)
        names = [info["name"] for info in modules.values()]
        duplicates = sorted({name for name in names if names.count(name) > 1})
        direct, closure = true_graph(ARM, modules)

        app_files = sorted(
            path.relative_to(ARM).as_posix() for path in (ARM / "app").rglob("*.py")
        )
        bound = {relative for info in modules.values() for relative in info["files"]}
        unbound = [relative for relative in app_files
                   if relative not in bound and not relative.endswith("__init__.py")]

        print("=" * 70)
        print("一、结构审计")
        print(f"  模块数 {len(modules)}；重名 {duplicates or '无'}")
        print(f"  未绑定源文件 {unbound or '无'}")
        if duplicates:
            for mid, info in modules.items():
                if info["name"] in duplicates:
                    print(f"    {mid}  {info['name']}  ← {info['files']}")

        print("=" * 70)
        print("二、impact 区分度（对每个模块查一次，比较候选集）")
        impact_sets: dict[str, set[str]] = {}
        for module_id, info in modules.items():
            candidates = kernel.impact(PROJECT_ID, "module", module_id)
            impact_sets[info["name"]] = {str(item["name"]) for item in candidates}
        for name in sorted(impact_sets):
            print(f"  {name:<20} → {len(impact_sets[name]):>2} 个候选: "
                  f"{', '.join(sorted(impact_sets[name]))[:80]}")
        # 区分度：不同输入得到同一集合的比例（越高说明越没法区分）
        sets = list(impact_sets.values())
        pairs = [(a, b) for i, a in enumerate(sets) for b in sets[i + 1:]]
        identical = sum(1 for a, b in pairs if a == b)
        union_all = set().union(*sets) if sets else set()
        print(f"  不同模块但候选集完全相同: {identical}/{len(pairs)} 对")
        print(f"  全部候选并集 {len(union_all)} 个模块（项目一共 {len(modules)} 个）")
        if sets:
            avg = sum(len(s) for s in sets) / len(sets)
            print(f"  平均候选数 {avg:.1f}；覆盖率 {avg / len(modules) * 100:.0f}%")

        print("=" * 70)
        print("三、impact 精度/召回（对上真实导入图）")
        rows = []
        for name in sorted(impact_sets):
            candidates = impact_sets[name]
            direct_true = direct.get(name, set())
            closure_true = closure.get(name, set())
            hit_direct = candidates & direct_true
            hit_closure = candidates & closure_true
            recall_d = len(hit_direct) / len(direct_true) if direct_true else None
            recall_c = len(hit_closure) / len(closure_true) if closure_true else None
            precision_c = len(hit_closure) / len(candidates) if candidates else None
            rows.append((name, len(direct_true), len(closure_true), len(candidates),
                         recall_d, recall_c, precision_c))
        print(f"  {'模块':<20}{'真直接':>6}{'真传递':>7}{'候选':>5}{'召回(直接)':>11}"
              f"{'召回(传递)':>11}{'精度(传递)':>11}")
        for name, nd, nc, nk, rd, rc, pc in rows:
            fmt = lambda v: "  -  " if v is None else f"{v:.0%}"
            print(f"  {name:<20}{nd:>6}{nc:>7}{nk:>5}{fmt(rd):>11}{fmt(rc):>11}{fmt(pc):>11}")
        recalls_d = [r[4] for r in rows if r[4] is not None]
        precisions = [r[6] for r in rows if r[6] is not None]
        if recalls_d:
            print(f"  平均召回(直接) {sum(recalls_d)/len(recalls_d):.0%}；"
                  f"平均精度(传递) {sum(precisions)/len(precisions):.0%}")

        payload = {
            "modules": len(modules), "duplicates": duplicates, "unbound": unbound,
            "impact_sets": {k: sorted(v) for k, v in impact_sets.items()},
            "identical_pairs": f"{identical}/{len(pairs)}",
            "avg_candidates": sum(len(s) for s in sets) / len(sets) if sets else 0,
            "table": rows,
        }
        (BASE / "audit_impact.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return 0
    finally:
        database.close()


if __name__ == "__main__":
    raise SystemExit(main())
