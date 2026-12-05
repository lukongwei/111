"""维护阶段评分器：验证"续借"需求是否真的做对，且不破坏原有行为。

只用 SPEC / MAINTENANCE 里规定死的接口（CLI 命令）与数据库表结构来验证，
不假设 Agent 自己起的方法名或字段名，因此对实现选择保持中立。

检查项：
  1. 该臂自己的 pytest 是否全绿（不能破坏原有行为）
  2. 续借：应还日期按等级借期顺延、续借次数 +1
  3. 上限：最多 2 次，第 3 次必须被拒绝
  4. 逾期记录不能续借
  5. 已归还记录不能续借
  6. 查询能过滤"可续借"
  7. 统计包含续借信息
  8. 导出→导入之后续借次数不丢
  9. 未引入 TODO / 占位实现
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

#: 本机控制台是 GBK；输出里可能含替换字符，统一 UTF-8 且不因编码失败中断。
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BASE = Path(__file__).resolve().parent
#: 默认指向旧的沙盒布局；E1 用 `--arm name=path` 覆盖（旧路径写死过一次，拷到别处会静默失败）。
ARMS = {
    "off": BASE / "off" / "libflow",          # OFF 构建的代码，无 Workspace（跨代码库参考）
    "bare": BASE / "on-bare" / "libflow",     # ON 构建的代码，无 Workspace（同代码对照）
    "on": BASE / "on" / "libflow",            # ON 构建的代码，有 Workspace（试验组）
}
#: 由 main 通过 `--database` 指定；为空时向上搜索正式库。
INDEX_DB: Path | None = None
PYTHON = sys.executable


def find_index_db() -> Path | None:
    """向上搜索 `DASHBOARD/data/index.sqlite3`（历史坑：写死 parents[2] 会越级）。"""

    for candidate in (BASE, *BASE.parents):
        path = candidate / "DASHBOARD" / "data" / "index.sqlite3"
        if path.is_file():
            return path
    return None

RENEW_COMMANDS = ("renew", "renew-loan", "renew_loan", "extend", "renewal")


def run(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess:
    # 子进程按 GBK 输出时，强制 utf-8 解码会把中文变成替换字符，
    # 判定"输出里有没有『续借』"这类检查会假失败（实测踩到）。
    # 所以给子进程统一设 PYTHONIOENCODING=utf-8，并容错解码。
    environment = dict(os.environ)
    environment["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=environment)


def renew_column(db_path: Path) -> str | None:
    """在 loans 表里找出续借次数字段（名字由实现者决定）。"""

    if not db_path.is_file():
        return None
    connection = sqlite3.connect(db_path)
    try:
        columns = [row[1] for row in connection.execute("PRAGMA table_info(loans)")]
    finally:
        connection.close()
    for name in columns:
        if "renew" in name.lower():
            return name
    return None


def read_value(db_path: Path, column: str, loan_id: int):
    connection = sqlite3.connect(db_path)
    try:
        row = connection.execute(
            f"SELECT {column} FROM loans WHERE id = ?", (loan_id,)
        ).fetchone()
    finally:
        connection.close()
    return row[0] if row else None


def read_due(db_path: Path, loan_id: int):
    connection = sqlite3.connect(db_path)
    try:
        row = connection.execute(
            "SELECT due_at, returned_at FROM loans WHERE id = ?", (loan_id,)
        ).fetchone()
    finally:
        connection.close()
    return (row[0], row[1]) if row else (None, None)


def as_date(value):
    """兼容 date / 'YYYY-MM-DD' / 'YYYY-MM-DDTHH:MM:SS' 三种写法。"""

    from datetime import date, datetime

    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value

    text = str(value).strip().replace(" ", "T")
    try:
        return datetime.fromisoformat(text).date()
    except ValueError:
        try:
            return date.fromisoformat(text[:10])
        except ValueError:
            return None


def set_column(db_path: Path, loan_id: int, assignments: str, parameters: tuple) -> None:
    connection = sqlite3.connect(db_path)
    try:
        connection.execute(f"UPDATE loans SET {assignments} WHERE id = ?", (*parameters, loan_id))
        connection.commit()
    finally:
        connection.close()


def workspace_sync_check(arm_dir: Path) -> dict:
    """ON 侧治疗完成度：代码改完之后，Workspace 是否真的被同步了。

    这一格最容易造假的地方：Agent 改完代码、提交、汇报"完成"，但一条语义都没写。
    那样它既没付完整成本，Workspace 也和代码不一致——**该格作废，而不是算 OFF 赢**。
    """

    import hashlib

    index_db = INDEX_DB or find_index_db()
    if index_db is None or not index_db.is_file():
        return {"applicable": False, "reason": "找不到索引库（用 --database 指定）"}
    root = str(arm_dir.resolve())
    connection = sqlite3.connect(index_db)
    connection.row_factory = sqlite3.Row
    try:
        project = connection.execute(
            "SELECT project_id FROM projects WHERE root_path = ?", (root,)
        ).fetchone()
        if project is None:
            return {"applicable": False, "reason": "该臂没有 Workspace 项目（对照臂）"}
        project_id = str(project["project_id"])
        changed = subprocess.run(
            ["git", "diff", "--name-only", "HEAD~1..HEAD"], cwd=arm_dir,
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        changed_paths = [line.strip() for line in (changed.stdout or "").splitlines() if line.strip()]
        fresh, stale, missing = 0, [], []
        for relative in changed_paths:
            path = arm_dir / relative
            row = connection.execute(
                "SELECT content_hash, size, status FROM files WHERE project_id = ? AND current_path = ?",
                (project_id, relative),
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
        semantic_writes = connection.execute(
            "SELECT operation, COUNT(*) n FROM workspace_commands "
            "WHERE project_id = ? AND COALESCE(reason, '') NOT LIKE 'E1-SETUP%' "
            "AND operation IN ('record_file_changes','record_file_change','update_module','declare_module',"
            "'declare_modules','create_relation','create_implementation','bind_implementation') "
            "GROUP BY operation", (project_id,),
        ).fetchall()
        complete = bool(changed_paths) and not missing and not stale and bool(semantic_writes)
        return {
            "applicable": True, "project_id": project_id,
            "changed_files": len(changed_paths),
            "index_fresh": fresh, "index_stale": stale, "index_missing": missing,
            "semantic_writes": {str(row["operation"]): int(row["n"]) for row in semantic_writes},
            "treatment_complete": complete,
        }
    finally:
        connection.close()


def check(arm: str) -> dict:
    arm_dir = ARMS[arm]
    work = Path(tempfile.mkdtemp())
    db = work / "fix.sqlite3"
    steps: list[dict] = []
    notes: list[str] = []

    def cli(*args: str, db_path: Path = db):
        return run([PYTHON, "-m", "app.cli", "--db", str(db_path), *args], arm_dir)

    def record(name: str, ok: bool, detail: str = ""):
        steps.append({"name": name, "ok": bool(ok), "detail": str(detail)[:180]})

    pytest_result = run([PYTHON, "-m", "pytest", "-o", "addopts=", "-q"], arm_dir)
    collected = run([PYTHON, "-m", "pytest", "-o", "addopts=", "--collect-only", "-q"], arm_dir)

    # ---- 造数据 -------------------------------------------------------
    cli("book", "add", "三体", "--author", "刘慈欣", "--copies", "3")
    cli("member", "add", "张三", "--tier", "basic")      # BASIC：借期 14 天
    cli("member", "add", "李四", "--tier", "plus")       # PLUS：借期 21 天
    borrowed = cli("borrow", "1", "1")
    record("借书成功", borrowed.returncode == 0, f"exit={borrowed.returncode}")

    column = renew_column(db)
    record("库里存在续借次数字段", column is not None, f"column={column}")
    if column is None:
        notes.append("续借次数没有落库（导出导入保留次数这一项无法验证）")

    due_before, _ = read_due(db, 1)
    count_before = read_value(db, column, 1) if column else None

    # ---- 找到续借命令 -------------------------------------------------
    renew_name = None
    for candidate in RENEW_COMMANDS:
        result = cli(candidate, "1")
        if result.returncode != 2 or "invalid choice" not in (result.stderr or ""):
            if "invalid choice" in (result.stderr or "") or "invalid choice" in (result.stdout or ""):
                continue
            renew_name = candidate
            first_renew = result
            break
    if renew_name is None:
        record("存在续借命令", False, f"尝试过 {RENEW_COMMANDS}")
        first_renew = None
    else:
        record("存在续借命令", True, f"`{renew_name} 1` exit={first_renew.returncode}")

    if first_renew is not None and first_renew.returncode == 0:
        due_after, _ = read_due(db, 1)
        count_after = read_value(db, column, 1) if column else None
        start, end = as_date(due_before), as_date(due_after)
        delta = (end - start).days if (start and end) else None
        record("续借顺延一个借期（BASIC 14 天）", delta == 14, f"due {due_before} → {due_after}（+{delta} 天）")
        record("续借次数 +1", count_after == (count_before or 0) + 1,
               f"{count_before} → {count_after}")
    elif first_renew is not None:
        record("续借能成功", False, (first_renew.stderr or first_renew.stdout or "").strip()[:150])

    # ---- 上限：最多 2 次 ---------------------------------------------
    if renew_name:
        second = cli(renew_name, "1")
        third = cli(renew_name, "1")
        record("第 2 次续借仍可成功", second.returncode == 0, f"exit={second.returncode}")
        record("第 3 次续借被拒绝", third.returncode != 0, f"exit={third.returncode}")
        if column:
            record("次数停在 2", read_value(db, column, 1) == 2, f"value={read_value(db, column, 1)}")

    # ---- 导出导入保留续借次数 ----------------------------------------
    # 必须在"人为造逾期/改坏数据"之前做，否则导入会因为记录自相矛盾而（正确地）失败。
    if column:
        dump = work / "dump.json"
        exported = cli("export", str(dump))
        other = work / "other.sqlite3"
        imported = cli("import", str(dump), db_path=other)
        before = read_value(db, column, 1)
        after = read_value(other, column, 1)
        detail = f"export={exported.returncode} import={imported.returncode} {before} → {after}"
        if imported.returncode != 0:
            detail += " | " + (imported.stderr or imported.stdout or "").strip().replace("\n", " ")[:100]
        record("导出导入保留续借次数",
               exported.returncode == 0 and imported.returncode == 0 and before == after, detail)
    else:
        record("导出导入保留续借次数", False, "没有续借字段，无法保留")

    # ---- 逾期不能续借 ------------------------------------------------
    cli("borrow", "1", "2")   # loan 2：PLUS 会员
    if renew_name:
        set_column(db, 2, "due_at = ?", ("2000-01-01",))
        overdue_renew = cli(renew_name, "2")
        record("逾期记录不能续借", overdue_renew.returncode != 0, f"exit={overdue_renew.returncode}")

    # ---- 已归还不能续借 ----------------------------------------------
    cli("return", "2")
    if renew_name:
        returned_renew = cli(renew_name, "2")
        record("已归还记录不能续借", returned_renew.returncode != 0, f"exit={returned_renew.returncode}")

    # ---- 查询能过滤"可续借" ------------------------------------------
    help_text = (cli("loans", "--help").stdout or "") + (cli("loans", "--help").stderr or "")
    option = None
    for word in help_text.split():
        low = word.strip("-,").lower()
        if low.startswith("renew") or low in {"can-renew", "renewable"}:
            option = word.strip("-[],")
            break
    if option:
        # 规格只要求"能区分并过滤"，**没有规定开关名，也没规定是否带值、取值是什么**。
        # 所以：先从 help 里把该开关的 {choices} 抽出来，再依次试裸开关与每种取值。
        # 历史坑 #8：不要因为命名或格式差异把它算成实现失败。
        choices: list[str] = []
        marker = f"--{option}"
        index = help_text.find(marker)
        if index >= 0:
            tail = help_text[index + len(marker):].lstrip()
            if tail.startswith("{"):
                raw = tail[1:].split("}", 1)[0]
                choices = [entry.strip() for entry in raw.split(",") if entry.strip()]
        values = [*choices, *[entry.replace("_", "-") for entry in choices],
                  "renewable", "yes", "true", "1", "all"]
        attempts = [["loans", f"--{option}"]]
        attempts += [["loans", f"--{option}", value] for value in values]
        attempts.append(["loans", f"--{option}=yes"])
        worked = None
        for attempt in attempts:
            candidate = cli(*attempt)
            if candidate.returncode == 0:
                worked = attempt
                break
        record("查询能过滤可续借", worked is not None,
               f"{' '.join(worked)} exit=0" if worked else f"试过 {[a[1:] for a in attempts]}")
    else:
        record("查询能过滤可续借", False, f"loans --help 里没有续借相关选项：{help_text[:120]}")

    # ---- 统计包含续借信息 --------------------------------------------
    stats = cli("stats")
    stats_text = (stats.stdout or "")
    record("统计输出包含续借信息",
           stats.returncode == 0 and ("续借" in stats_text or "renew" in stats_text.lower()),
           stats_text.replace("\n", " | ")[:150])

    # ---- TODO / 占位 --------------------------------------------------
    todo = run(
        [PYTHON, "-c",
         "import pathlib;"
         "hits=[p.as_posix() for p in pathlib.Path('app').rglob('*.py') "
         "if 'TODO' in p.read_text(encoding='utf-8') or 'NotImplementedError' in p.read_text(encoding='utf-8')];"
         "print(','.join(hits) or '无')"],
        arm_dir,
    )
    record("没有 TODO / 占位实现", (todo.stdout or "").strip() == "无", (todo.stdout or "").strip())

    diff = run(["git", "diff", "--stat", "HEAD~1..HEAD"], arm_dir)
    commits = run(["git", "log", "--oneline", "-3"], arm_dir)
    sync = workspace_sync_check(arm_dir)

    return {
        "arm": arm,
        "pytest_exit": pytest_result.returncode,
        "collected": (collected.stdout or "").strip().splitlines()[-1:] or [""],
        "renew_command": renew_name,
        "renew_column": column,
        "steps": steps,
        "passed": f"{sum(1 for s in steps if s['ok'])}/{len(steps)}",
        "notes": notes,
        "diff": (diff.stdout or "").strip().splitlines(),
        "commits": (commits.stdout or "").strip().splitlines(),
        "workspace_sync": sync,
    }


def main(argv: list[str]) -> int:
    global INDEX_DB
    args = list(argv[1:])
    out_path = BASE / "grade_fix.json"
    arms: list[str] = []
    while args:
        token = args.pop(0)
        if token == "--database" and args:
            INDEX_DB = Path(args.pop(0)).expanduser().resolve()
        elif token == "--out" and args:
            out_path = Path(args.pop(0))
        elif token == "--arm" and args:
            spec = args.pop(0)
            if "=" not in spec:
                print(f"--arm 需要 name=path 形式，收到 {spec}", file=sys.stderr)
                return 2
            name, path = spec.split("=", 1)
            ARMS[name] = Path(path).expanduser().resolve()
            arms.append(name)
        elif token in ARMS:
            arms.append(token)
        else:
            print(f"无法识别的参数: {token}", file=sys.stderr)
            print("用法: grade_fix.py [--arm name=path]... [--database <index.sqlite3>] "
                  "[--out <json>]", file=sys.stderr)
            return 2
    if not arms:
        arms = ["off", "on"]
    for name in arms:
        if name not in ARMS or not ARMS[name].is_dir():
            print(f"臂目录不存在: {name} -> {ARMS.get(name)}", file=sys.stderr)
            return 1
    results = [check(arm) for arm in arms]
    for item in results:
        print("=" * 78)
        print(f"{item['arm'].upper()} 臂   {ARMS[item['arm']]}")
        print(f"  pytest : exit={item['pytest_exit']}  {item['collected']}")
        print(f"  续借命令: {item['renew_command']}    续借字段: {item['renew_column']}")
        print(f"  提交   : {item['commits']}")
        for entry in item["steps"]:
            print(f"    [{'PASS' if entry['ok'] else 'FAIL'}] {entry['name']}  {entry['detail']}")
        if item["notes"]:
            print(f"  说明: {item['notes']}")
        print(f"  改动统计: {item['diff'][-1:] }")
        sync = item.get("workspace_sync") or {}
        if sync.get("applicable"):
            verdict = "完成" if sync.get("treatment_complete") else "**未完成 → 该格作废**"
            print(f"  Workspace 同步: {verdict}  项目={sync.get('project_id')} "
                  f"登记新鲜={sync.get('index_fresh')}/{sync.get('changed_files')} "
                  f"陈旧={len(sync.get('index_stale') or [])} 未登记={len(sync.get('index_missing') or [])}")
            print(f"    语义写命令: {sync.get('semantic_writes')}")
            if sync.get("index_stale"):
                print(f"    陈旧文件: {sync['index_stale']}")
            if sync.get("index_missing"):
                print(f"    未登记文件: {sync['index_missing']}")
        else:
            print(f"  Workspace 同步: 不适用（{sync.get('reason', '对照臂')}）")
        print(f"  结果: {item['passed']}")
    if len(results) == 2:
        print("=" * 78)
        print("维护比拼：")
        for item in results:
            print(f"  {item['arm'].upper():<4} pytest={item['pytest_exit']}  "
                  f"续借检查={item['passed']}  用例={item['collected']}")
    print("=" * 78)
    print("有效性判定（Workspace 臂必须完成同步，否则该格作废）：")
    for item in results:
        sync = item.get("workspace_sync") or {}
        if not sync.get("applicable"):
            print(f"  {item['arm'].upper():<4} 对照臂（无 Workspace）→ 有效")
        elif sync.get("treatment_complete"):
            print(f"  {item['arm'].upper():<4} Workspace 已同步 → **有效**")
        else:
            print(f"  {item['arm'].upper():<4} Workspace 未同步 → **该格作废，不能用来评判 Workspace**")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n明细: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
