"""ON 侧语义维护质量检查：把 Workspace 语义层与代码对拍。

单轮维护里 ON 组多付的钱，买到的是"下一轮能少走弯路"。所以除了成本与功能正确性，
还必须回答：**维护完之后 Workspace 还准不准**。这个脚本做四件事：

1. 登记新鲜度：本次改动的每个文件，索引里的 content_hash/size 是否等于磁盘真实值；
2. 模块覆盖：app/ 下的源文件有没有被任何模块绑定（列出未绑定的）；
3. 描述一致性：本次改动文件所属模块的职责描述，有没有跟上代码（是否提到续借）；
4. 关系一致性：语义层的 depends_on 边 vs 用 AST 实测的导入图，列出缺边/多边。

只用只读查询与 AST，不写任何数据。
"""

from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

#: 本机控制台是 GBK，中文输出会变乱码；统一成 UTF-8 且不因编码失败中断。
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BASE = Path(__file__).resolve().parent


def find_workspace_root(start: Path) -> Path:
    """向上搜索工作区根。

    历史坑：这里原来写 ``parents[2]``，从 ``TASKS/EXPERIMENT_TOOLKIT`` 越级到了
    ``deepseek-harness``，拼出的 DB 路径不存在，脚本因此从未跑成。
    """

    for candidate in (start, *start.parents):
        if (candidate / "CORE" / "index").is_dir() and (candidate / "DASHBOARD" / "data").is_dir():
            return candidate
    raise SystemExit(f"找不到工作区根（从 {start} 向上搜索 CORE/index 与 DASHBOARD/data 失败）")


ROOT = find_workspace_root(BASE)
INDEX_DB = ROOT / "DASHBOARD" / "data" / "index.sqlite3"

#: 默认指向第二轮 ON 臂产物；可用 --arm / --project-id 覆盖。
DEFAULT_ARM = ROOT / "PROJECTS" / "_experiment_sandbox" / "libflow-ab" / "on" / "libflow"
DEFAULT_PROJECT_ID = "P-000015"

ARM = DEFAULT_ARM
PROJECT_ID = DEFAULT_PROJECT_ID

RENEW_WORDS = ("续借", "renew")


def changed_files(arm: Path) -> list[str]:
    result = subprocess.run(
        ["git", "diff", "--name-only", "HEAD~1..HEAD"], cwd=arm,
        capture_output=True, text=True, encoding="utf-8",
    )
    return [line.strip() for line in (result.stdout or "").splitlines() if line.strip()]


def module_rows(connection: sqlite3.Connection) -> dict[str, dict]:
    """模块 → {name, function, files[path], goals}。"""

    modules: dict[str, dict] = {}
    for row in connection.execute(
        "SELECT m.module_id, m.name, m.function FROM semantic_modules m "
        "JOIN semantic_project_objects o ON o.object_id = m.module_id "
        "WHERE o.project_id = ? AND o.object_type = 'module' ORDER BY m.module_id",
        (PROJECT_ID,),
    ):
        modules[str(row["module_id"])] = {
            "name": str(row["name"]), "function": str(row["function"] or ""), "files": [], "goals": [],
        }
    for module_id, info in modules.items():
        for row in connection.execute(
            "SELECT si.reference_type, si.reference_id FROM semantic_relations sr "
            "JOIN semantic_implementations si ON si.implementation_id = sr.target_id "
            "WHERE sr.source_id = ? AND sr.relation_type = 'realized_by' AND sr.state = 'active' "
            "AND si.state = 'active'",
            (module_id,),
        ):
            if str(row["reference_type"]) != "file":
                continue
            file_row = connection.execute(
                "SELECT current_path FROM files WHERE file_id = ?", (row["reference_id"],)
            ).fetchone()
            if file_row:
                info["files"].append(str(file_row["current_path"]))
        info["goals"] = [
            str(r["target_id"]) for r in connection.execute(
                "SELECT target_id FROM semantic_relations WHERE source_id = ? "
                "AND relation_type = 'implements' AND state = 'active'", (module_id,),
            )
        ]
    return modules


def declared_edges(connection: sqlite3.Connection, modules: dict[str, dict]) -> set[tuple[str, str]]:
    edges = set()
    for row in connection.execute(
        "SELECT source_id, target_id FROM semantic_relations "
        "WHERE relation_type = 'depends_on' AND state = 'active'"
    ):
        source, target = str(row["source_id"]), str(row["target_id"])
        if source in modules and target in modules:
            edges.add((modules[source]["name"], modules[target]["name"]))
    return edges


def import_edges(arm: Path, modules: dict[str, dict]) -> tuple[set[tuple[str, str]], list[str]]:
    """用 AST 实测导入图，映射到模块名。"""

    all_files = {
        path.relative_to(arm).as_posix(): path for path in (arm / "app").rglob("*.py")
    }
    def module_path(relative: str) -> str:
        trimmed = relative[:-3] if relative.endswith(".py") else relative
        if trimmed.endswith("/__init__"):
            trimmed = trimmed[: -len("/__init__")]
        return trimmed.replace("/", ".")

    path_to_module = {
        module_path(relative): relative for relative in all_files
    }
    file_to_modules: dict[str, set[str]] = {}
    for module_id, info in modules.items():
        for relative in info["files"]:
            file_to_modules.setdefault(relative, set()).add(info["name"])

    edges: set[tuple[str, str]] = set()
    unresolved: list[str] = []
    for relative, path in all_files.items():
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:
            continue
        package_parts = Path(relative).with_suffix("").parts[:-1]
        for node in ast.walk(tree):
            targets: list[str] = []
            if isinstance(node, ast.Import):
                targets = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    keep = len(package_parts) - (node.level - 1)
                    base = ".".join([*package_parts[:keep], *(node.module or "").split(".")]).strip(".")
                else:
                    base = node.module or ""
                if base:
                    targets.append(base)
                    targets.extend(f"{base}.{alias.name}" for alias in node.names)
            for target in targets:
                resolved = path_to_module.get(target)
                if resolved is None:
                    # from app.domain import rules → app.domain.rules
                    for candidate in (target, f"{target}.__init__"):
                        if candidate in path_to_module:
                            resolved = path_to_module[candidate]
                            break
                if resolved is None:
                    continue
                for source_name in file_to_modules.get(relative, set()):
                    for target_name in file_to_modules.get(resolved, set()):
                        if source_name != target_name:
                            edges.add((source_name, target_name))
    return edges, unresolved


def check() -> dict:
    arm = ARM
    connection = sqlite3.connect(INDEX_DB)
    connection.row_factory = sqlite3.Row
    result: dict = {"arm": str(arm), "project_id": PROJECT_ID}
    try:
        modules = module_rows(connection)
        names = [info["name"] for info in modules.values()]
        duplicates = sorted({name for name in names if names.count(name) > 1})

        # 1) 登记新鲜度
        changed = changed_files(arm)
        stale, missing, fresh = [], [], 0
        for relative in changed:
            path = arm / relative
            row = connection.execute(
                "SELECT file_id, content_hash, size, status FROM files "
                "WHERE project_id = ? AND current_path = ?", (PROJECT_ID, relative),
            ).fetchone()
            if row is None or row["status"] != "active":
                missing.append(relative)
                continue
            if not path.is_file():
                continue
            content = path.read_bytes()
            if hashlib.sha256(content).hexdigest() != row["content_hash"] or len(content) != row["size"]:
                stale.append(relative)
            else:
                fresh += 1
        result["changed_files"] = len(changed)
        result["index_fresh"] = fresh
        result["index_stale"] = stale
        result["index_missing"] = missing

        # 2) 模块覆盖
        app_files = sorted(
            path.relative_to(arm).as_posix() for path in (arm / "app").rglob("*.py")
        )
        bound = {relative for info in modules.values() for relative in info["files"]}
        unbound = [relative for relative in app_files if relative not in bound]
        result["app_files"] = len(app_files)
        result["unbound_files"] = unbound
        result["duplicate_modules"] = duplicates

        # 3) 描述一致性：本次改动文件所属模块，描述里有没有跟上
        touched_modules = sorted({
            info["name"] for info in modules.values()
            if set(info["files"]) & set(changed)
        })
        not_updated = [
            name for name in touched_modules
            if not any(
                word in modules[mid]["function"]
                for mid in modules
                if modules[mid]["name"] == name
                for word in RENEW_WORDS
            )
        ]
        result["touched_modules"] = touched_modules
        result["descriptions_missing_renew"] = not_updated

        # 4) 关系一致性
        declared = declared_edges(connection, modules)
        measured, _ = import_edges(arm, modules)
        result["declared_depends_on"] = sorted(declared)
        result["missing_edges"] = sorted(measured - declared)
        result["extra_edges"] = sorted(declared - measured)
        result["modules"] = {
            mid: {"name": info["name"], "files": sorted(info["files"]),
                  "function": info["function"][:80]}
            for mid, info in modules.items()
        }
    finally:
        connection.close()
    return result


def main(argv: list[str]) -> int:
    global ARM, PROJECT_ID
    arm = DEFAULT_ARM
    project_id = DEFAULT_PROJECT_ID
    out = BASE / "grade_semantics.json"
    args = list(argv[1:])
    while args:
        token = args.pop(0)
        if token in {"--arm", "--project-id", "--out"} and not args:
            print(f"{token} 需要一个值", file=sys.stderr)
            return 2
        if token == "--arm":
            arm = Path(args.pop(0)).expanduser().resolve()
        elif token == "--project-id":
            project_id = args.pop(0)
        elif token == "--out":
            out = Path(args.pop(0))
        else:
            print(f"无法识别的参数: {token}", file=sys.stderr)
            print("用法: grade_semantics.py [--arm <臂目录>] [--project-id <P-0000xx>] "
                  "[--out <json>]", file=sys.stderr)
            return 2
    ARM = arm
    PROJECT_ID = project_id
    if not INDEX_DB.is_file():
        print(f"索引数据库不存在: {INDEX_DB}", file=sys.stderr)
        return 1
    if not (ARM / "app").is_dir():
        print(f"臂目录不可用（缺少 app/）: {ARM}", file=sys.stderr)
        return 1

    data = check()
    print(f"=== ON 臂语义维护质量（{data['project_id']}）===")
    print(f"  本次改动文件 {data['changed_files']}；索引新鲜 {data['index_fresh']}、"
          f"陈旧 {len(data['index_stale'])}、未登记 {len(data['index_missing'])}")
    if data["index_stale"]:
        print(f"    陈旧: {data['index_stale']}")
    if data["index_missing"]:
        print(f"    未登记: {data['index_missing']}")
    print(f"  模块 {len(data['modules'])} 个；重名 {data['duplicate_modules'] or '无'}")
    print(f"  未被绑定文件 ({len(data['unbound_files'])}): {data['unbound_files']}")
    print(f"  本次触及模块 ({len(data['touched_modules'])}): {data['touched_modules']}")
    print(f"    描述里未跟上的: {data['descriptions_missing_renew'] or '无'}")
    print(f"  语义声明 depends_on {len(data['declared_depends_on'])} 条；"
          f"实测导入图缺边 {len(data['missing_edges'])}、多边 {len(data['extra_edges'])}")
    if data["missing_edges"]:
        print(f"    缺边: {data['missing_edges']}")
    if data["extra_edges"]:
        print(f"    多边: {data['extra_edges']}")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n明细: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
