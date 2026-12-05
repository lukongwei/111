"""从 Workspace 里彻底清掉实验项目的登记（不可逆）。

为什么需要它：实验夹具删掉之后，`projects` 里还留着指向已删除路径的行，
以及它们名下的文件、符号、关系、语义对象、命令与事件历史。这些悬空登记
会让后续扫描/查询看到不存在的项目。

安全护栏：
    - 目标项目 id 是**显式白名单**，且逐个断言 root_path 含 `_experiment_sandbox`；
    - 断言永远不会碰到白名单以外的项目（尤其 AI Workspace 自身与真实项目）；
    - 默认 dry-run，只有 --force 才真的执行；所有删除在一个事务里。

用法：
    python purge_experiment_projects.py                 # dry-run，只打印计划
    python purge_experiment_projects.py --force         # 执行
"""

from __future__ import annotations

import argparse
from pathlib import Path
import re
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[2]
INDEX_DB = ROOT / "DASHBOARD" / "data" / "index.sqlite3"
sys.path.insert(0, str(ROOT))

#: 显式白名单：只清这几个实验项目。
EXPERIMENT_PROJECTS = ["P-000011", "P-000012", "P-000013", "P-000014", "P-000015", "P-000016"]
#: 必须包含 `_experiment_sandbox` 才算实验项目——防止白名单写错时误删。
PATH_MARKER = "_experiment_sandbox"
#: 永不删除的项目（AI Workspace 自身 + 真实项目）。
NEVER_DELETE = [f"P-{index:06d}" for index in range(1, 11)]

#: 直接按 project_id 清理的表，顺序 = 先子后父。
#: 注意 `scan_warnings` 没有 project_id（它挂在 run_id 上），单独按 run_id 清。
BY_PROJECT = [
    "agent_behavior_log", "gateway_file_usage", "file_text_fts", "relations",
    "index_runs", "directories", "change_log", "decision_log",
    "operation_log", "token_audit", "gateway_usage", "agent_sessions",
    "workspace_commands", "workspace_events", "semantic_implementations",
    "semantic_project_objects",
]


def scope(connection: sqlite3.Connection, projects: list[str]) -> dict:
    placeholders = ",".join("?" for _ in projects)
    query = f"SELECT file_id FROM files WHERE project_id IN ({placeholders})"
    file_ids = [str(row[0]) for row in connection.execute(query, projects)]
    query = f"SELECT symbol_id FROM symbols WHERE project_id IN ({placeholders})"
    symbol_ids = [str(row[0]) for row in connection.execute(query, projects)]
    query = (f"SELECT object_type, object_id FROM semantic_project_objects "
             f"WHERE project_id IN ({placeholders})")
    objects = [(str(r[0]), str(r[1])) for r in connection.execute(query, projects)]
    implementation_ids = [oid for kind, oid in objects if kind == "implementation"]
    goal_ids = [oid for kind, oid in objects if kind == "goal"]
    module_ids = [oid for kind, oid in objects if kind == "module"]
    problem_ids = [oid for kind, oid in objects if kind == "problem"]
    object_ids = [oid for _, oid in objects]
    run_ids = [str(row[0]) for row in connection.execute(
        f"SELECT run_id FROM index_runs WHERE project_id IN ({placeholders})", projects)]
    return {
        "projects": projects,
        "file_ids": file_ids, "symbol_ids": symbol_ids, "run_ids": run_ids,
        "implementation_ids": implementation_ids, "goal_ids": goal_ids,
        "module_ids": module_ids, "problem_ids": problem_ids, "object_ids": object_ids,
    }


def count_plan(connection: sqlite3.Connection, plan: dict) -> dict[str, int]:
    projects = plan["projects"]
    ids = plan["object_ids"]
    ph = ",".join("?" for _ in projects)
    counts: dict[str, int] = {}
    for table in BY_PROJECT:
        counts[table] = connection.execute(
            f"SELECT COUNT(*) FROM {table} WHERE project_id IN ({ph})", projects
        ).fetchone()[0]
    if plan["file_ids"]:
        fph = ",".join("?" for _ in plan["file_ids"])
        counts["file_paths"] = connection.execute(
            f"SELECT COUNT(*) FROM file_paths WHERE file_id IN ({fph})", plan["file_ids"]
        ).fetchone()[0]
        counts["gateway_file_usage"] += connection.execute(
            f"SELECT COUNT(*) FROM gateway_file_usage WHERE file_id IN ({fph})",
            plan["file_ids"],
        ).fetchone()[0]
    counts["files"] = connection.execute(
        f"SELECT COUNT(*) FROM files WHERE project_id IN ({ph})", projects).fetchone()[0]
    counts["symbols"] = connection.execute(
        f"SELECT COUNT(*) FROM symbols WHERE project_id IN ({ph})", projects).fetchone()[0]
    if plan["run_ids"]:
        rph = ",".join("?" for _ in plan["run_ids"])
        counts["scan_warnings"] = connection.execute(
            f"SELECT COUNT(*) FROM scan_warnings WHERE run_id IN ({rph})", plan["run_ids"],
        ).fetchone()[0]
    if ids:
        oph = ",".join("?" for _ in ids)
        for table in ("semantic_history", "semantic_tags", "semantic_annotations",
                      "workspace_ownership"):
            counts[table] = connection.execute(
                f"SELECT COUNT(*) FROM {table} WHERE object_id IN ({oph})", ids).fetchone()[0]
        if plan["implementation_ids"]:
            iph = ",".join("?" for _ in plan["implementation_ids"])
            counts["semantic_drift"] = connection.execute(
                f"SELECT COUNT(*) FROM semantic_drift WHERE implementation_id IN ({iph})",
                plan["implementation_ids"],
            ).fetchone()[0]
        counts["semantic_relations"] = connection.execute(
            f"SELECT COUNT(*) FROM semantic_relations WHERE source_id IN ({oph}) "
            f"OR target_id IN ({oph})", [*ids, *ids]).fetchone()[0]
        for table, values in (("semantic_modules", plan["module_ids"]),
                              ("semantic_goals", plan["goal_ids"]),
                              ("semantic_implementations", plan["implementation_ids"]),
                              ("semantic_problems", plan["problem_ids"])):
            if values:
                vph = ",".join("?" for _ in values)
                column = {"semantic_modules": "module_id", "semantic_goals": "goal_id",
                          "semantic_implementations": "implementation_id",
                          "semantic_problems": "problem_id"}[table]
                counts[table] = connection.execute(
                    f"SELECT COUNT(*) FROM {table} WHERE {column} IN ({vph})", values
                ).fetchone()[0]
            else:
                counts[table] = 0
    counts["projects"] = len(projects)
    return counts


#: 本次会删到行的全部表。Workspace 把**整个历史/审计层**都做成了 append-only
#: （commands / events / ownership / 各类 log / 语义历史 / 语义关系都装了
#: `*_no_update` + `*_no_delete` 触发器），所以彻底清除必须临时摘掉这些保护，
#: 删完立刻装回——见 `purge()` 的 try/finally 与还原断言。
TOUCHED_TABLES = [
    "file_paths", "gateway_file_usage", "files", "symbols", "relations",
    "scan_warnings", "index_runs", "directories", "file_text_fts",
    "semantic_relations", "semantic_history", "semantic_tags", "semantic_annotations",
    "workspace_ownership", "semantic_drift",
    "semantic_modules", "semantic_goals", "semantic_implementations", "semantic_problems",
    "semantic_project_objects",
    "agent_behavior_log", "change_log", "decision_log", "operation_log", "token_audit",
    "gateway_usage", "agent_sessions", "workspace_commands", "workspace_events", "projects",
]


def append_only_triggers(connection: sqlite3.Connection, tables: list[str]) -> list[tuple[str, str]]:
    """找出这些表上的 append-only 触发器。"""

    found: list[tuple[str, str]] = []
    wanted = set(tables)
    for row in connection.execute(
        "SELECT name, sql, tbl_name FROM sqlite_master WHERE type = 'trigger'"
    ):
        name, sql, table = str(row[0]), str(row[1] or ""), str(row[2])
        if table in wanted and ("append-only" in sql or name.endswith("_no_update")
                                or name.endswith("_no_delete")):
            found.append((name, sql))
    return found


def purge(connection: sqlite3.Connection, plan: dict) -> None:
    """按外键依赖顺序删除。

    两个必须处理的坑（都踩过）：

    1. 外键顺序：`symbols.file_id → files.file_id`，所以 **symbols 必须先于 files 删**；
       同理 modules 先于 goals、change_log 先于 decision_log、agent_behavior_log 先于 agent_sessions。
    2. **append-only 触发器**：`semantic_relations` 与 `semantic_history` 上装了
       `*_no_update` / `*_no_delete` 触发器，连 UPDATE/DELETE 都会被 ABORT。
       这是"语义历史不得静默删除"的设计。要彻底清除必须**临时摘掉触发器、删完立刻装回**，
       因此这里用 try/finally 保证还原，并在返回前断言触发器确实回来了。
    """

    guarded = TOUCHED_TABLES
    saved_triggers = append_only_triggers(connection, guarded)
    print(f"将临时摘掉 {len(saved_triggers)} 个 append-only 触发器，删完立即装回")
    projects, ids = plan["projects"], plan["object_ids"]
    ph = ",".join("?" for _ in projects)

    def run(sql: str, params: list) -> None:
        connection.execute(sql, params)

    try:
        for name, _sql in saved_triggers:
            connection.execute(f"DROP TRIGGER IF EXISTS {name}")

        # 1) 断开自引用外键
        run(f"UPDATE symbols SET parent_symbol_id = NULL WHERE project_id IN ({ph})", projects)

        # 2) 文件相关：file_paths / gateway_file_usage / symbols 都引用 files，必须先删
        if plan["file_ids"]:
            fph = ",".join("?" for _ in plan["file_ids"])
            run(f"DELETE FROM file_paths WHERE file_id IN ({fph})", plan["file_ids"])
            run(f"DELETE FROM gateway_file_usage WHERE file_id IN ({fph})", plan["file_ids"])
        run(f"DELETE FROM symbols WHERE project_id IN ({ph})", projects)
        run(f"DELETE FROM files WHERE project_id IN ({ph})", projects)

        # 3) 扫描记录：scan_warnings 引用 index_runs
        if plan["run_ids"]:
            rph = ",".join("?" for _ in plan["run_ids"])
            run(f"DELETE FROM scan_warnings WHERE run_id IN ({rph})", plan["run_ids"])
        run(f"DELETE FROM index_runs WHERE project_id IN ({ph})", projects)

        # 4) 语义层
        if ids:
            oph = ",".join("?" for _ in ids)
            run(f"UPDATE semantic_relations SET supersedes_relation_id = NULL "
                f"WHERE source_id IN ({oph}) OR target_id IN ({oph})", [*ids, *ids])
            run(f"DELETE FROM semantic_relations WHERE source_id IN ({oph}) "
                f"OR target_id IN ({oph})", [*ids, *ids])
            for table in ("semantic_history", "semantic_tags", "semantic_annotations",
                          "workspace_ownership"):
                run(f"DELETE FROM {table} WHERE object_id IN ({oph})", ids)
            if plan["implementation_ids"]:
                iph = ",".join("?" for _ in plan["implementation_ids"])
                run(f"DELETE FROM semantic_drift WHERE implementation_id IN ({iph})",
                    plan["implementation_ids"])
            # modules 必须先于 goals（primary_goal_id 外键）
            for table, column, values in (
                ("semantic_modules", "module_id", plan["module_ids"]),
                ("semantic_goals", "goal_id", plan["goal_ids"]),
                ("semantic_implementations", "implementation_id", plan["implementation_ids"]),
                ("semantic_problems", "problem_id", plan["problem_ids"]),
            ):
                if values:
                    vph = ",".join("?" for _ in values)
                    run(f"DELETE FROM {table} WHERE {column} IN ({vph})", values)

        # 5) 其余按 project_id 的表（子先父后）
        run(f"DELETE FROM agent_behavior_log WHERE project_id IN ({ph})", projects)
        run(f"DELETE FROM change_log WHERE project_id IN ({ph})", projects)
        run(f"DELETE FROM decision_log WHERE project_id IN ({ph})", projects)
        run(f"DELETE FROM workspace_events WHERE project_id IN ({ph})", projects)
        run(f"DELETE FROM workspace_commands WHERE project_id IN ({ph})", projects)
        for table in ("operation_log", "token_audit", "gateway_usage", "agent_sessions",
                      "directories", "file_text_fts", "relations",
                      "semantic_implementations", "semantic_project_objects"):
            run(f"DELETE FROM {table} WHERE project_id IN ({ph})", projects)
        # 6) 最后删项目本身
        run(f"DELETE FROM projects WHERE project_id IN ({ph})", projects)
    finally:
        # 无论成败，触发器必须装回去——否则 append-only 保护会永久失效
        for name, sql in saved_triggers:
            if not connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'trigger' AND name = ?", (name,)
            ).fetchone():
                connection.execute(sql)
        # 再拿权威 schema 核一遍：缺的补上，补不齐就大声报错
        restored_now = ensure_triggers(connection)
        if restored_now:
            print(f"  （按权威 schema 补回触发器: {restored_now}）")
    expected_names = set(schema_triggers())
    present_names = {row[0] for row in connection.execute(
        "SELECT name FROM sqlite_master WHERE type = 'trigger'")}
    missing = expected_names - present_names
    if missing:
        raise RuntimeError(f"append-only 触发器仍然缺失：{sorted(missing)}")


def schema_triggers() -> dict[str, str]:
    """源码声明的权威触发器集合：{名字: 建表语句}。

    为什么必须拿它核对：我踩过一次——临时摘掉 append-only 触发器后，
    自己的"已还原"检查是拿**同一份 saved 列表**比的，结果 4 个触发器被摘掉后
    没有装回去、检查却通过了，语义层的保护静默失效。
    所以这里改成**对权威 schema 核对**，缺一个就补，补不齐就报错。
    """

    from CORE.index.database import SCHEMA

    pattern = re.compile(r"CREATE TRIGGER IF NOT EXISTS (\w+).*?;", re.S)
    return {match.group(1): match.group(0) for match in pattern.finditer(SCHEMA)}


def ensure_triggers(connection: sqlite3.Connection) -> list[str]:
    """补齐权威 schema 里的触发器（逐条 execute，不用 executescript——
    后者会先提交待处理事务，会破坏"整段回滚"的原子性）。"""

    expected = schema_triggers()
    present = {row[0] for row in connection.execute(
        "SELECT name FROM sqlite_master WHERE type = 'trigger'")}
    restored = []
    for name, statement in expected.items():
        if name not in present:
            connection.execute(statement)
            restored.append(name)
    return sorted(restored)


def main() -> int:
    parser = argparse.ArgumentParser(description="清掉实验项目在 Workspace 里的登记")
    parser.add_argument("--force", action="store_true", help="真正执行（默认 dry-run）")
    args = parser.parse_args()

    if not INDEX_DB.is_file():
        raise SystemExit(f"找不到索引库 {INDEX_DB}")
    connection = sqlite3.connect(str(INDEX_DB))
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        rows = {
            str(r[0]): str(r[1]) for r in connection.execute(
                "SELECT project_id, root_path FROM projects")
        }
        targets = [pid for pid in EXPERIMENT_PROJECTS if pid in rows]
        # 护栏 1：白名单目标必须都带实验沙盒标记
        for pid in targets:
            if PATH_MARKER not in rows[pid]:
                raise SystemExit(f"拒绝执行：{pid} 的路径不含 {PATH_MARKER} -> {rows[pid]}")
        # 护栏 2：白名单绝不能与"永不删除"重叠
        overlap = set(targets) & set(NEVER_DELETE)
        if overlap:
            raise SystemExit(f"拒绝执行：目标与保护名单重叠 {overlap}")

        print(f"目标项目 {len(targets)} 个（按路径断言过属于实验沙盒）：")
        for pid in targets:
            print(f"  {pid}  {rows[pid]}")

        plan = scope(connection, targets)
        counts = count_plan(connection, plan)
        print("\n将删除的行数：")
        for table, number in sorted(counts.items(), key=lambda item: -item[1]):
            if number:
                print(f"  {table:<28} {number}")

        if not args.force:
            print("\n这是 dry-run。确认无误后加 --force 执行。")
            return 0

        with connection:
            purge(connection, plan)
        remaining = [str(r[0]) for r in connection.execute(
            "SELECT project_id FROM projects ORDER BY project_id")]
        print(f"\n执行完成。剩余项目 {len(remaining)} 个：{', '.join(remaining)}")
        if set(remaining) & set(targets):
            print("**警告：仍有目标项目残留**", file=sys.stderr)
            return 1
        return 0
    finally:
        connection.close()


if __name__ == "__main__":
    raise SystemExit(main())
