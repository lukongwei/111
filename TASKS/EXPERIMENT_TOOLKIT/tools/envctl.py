"""实验环境快照 / 一键重置 / 一致性校验。

为什么必须要有它：
    做重复实验时，如果只把代码 reset 回同一个 commit，Workspace 的状态
    （语义层、事件表、索引哈希）会继续累积 —— 第二次运行的起点已经不同，
    "重复"就不是重复。这个脚本把**代码 + 数据库**一起冻结、一起还原。

用法：

    python envctl.py snapshot --arm <夹具目录> --out <快照目录>
    python envctl.py verify   --arm <夹具目录> --from <快照目录>
    python envctl.py reset    --arm <夹具目录> --from <快照目录> [--force]

reset 是**破坏性**操作：会丢弃夹具里所有未提交改动、未跟踪文件，并把
Workspace 数据库整体还原。默认只做 dry-run，必须显式加 --force 才真的执行。
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[4]  # tools → libflow-ab → _experiment_sandbox → PROJECTS → workspace
INDEX_DB = ROOT / "DASHBOARD" / "data" / "index.sqlite3"

#: 安全护栏：只允许在实验沙盒里做破坏性操作。
SANDBOX_MARKER = "_experiment_sandbox"


def run(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def tree_hash(arm: Path) -> str:
    """夹具工作树的内容哈希（排除 .git / 缓存 / 本地库）。"""

    digest = hashlib.sha256()
    for path in sorted(arm.rglob("*")):
        if not path.is_file():
            continue
        parts = set(path.parts)
        if ".git" in parts or "__pycache__" in parts or ".pytest_cache" in parts:
            continue
        if path.suffix in {".sqlite3", ".pyc"}:
            continue
        digest.update(path.relative_to(arm).as_posix().encode())
        digest.update(sha256_file(path).encode())
    return digest.hexdigest()


def db_fingerprint(path: Path) -> str:
    """数据库的**逻辑**指纹。

    不能比字节：SQLite 的 backup 副本与处于 WAL 状态的活动文件在页布局上不同，
    字节哈希天然不等。用 iterdump()（schema + 行，按 rowid 顺序）算逻辑指纹。
    """

    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        digest = hashlib.sha256()
        for line in connection.iterdump():
            digest.update(line.encode("utf-8"))
            digest.update(b"\n")
        return digest.hexdigest()
    finally:
        connection.close()


def git_state(arm: Path) -> dict:
    return {
        "head": run(["git", "rev-parse", "HEAD"], arm).stdout.strip(),
        "branch": run(["git", "rev-parse", "--abbrev-ref", "HEAD"], arm).stdout.strip(),
        "dirty": bool(run(["git", "status", "--porcelain"], arm).stdout.strip()),
    }


def project_ids() -> list[str]:
    if not INDEX_DB.is_file():
        return []
    connection = sqlite3.connect(f"file:{INDEX_DB}?mode=ro", uri=True)
    try:
        return [str(row[0]) for row in connection.execute(
            "SELECT project_id FROM projects ORDER BY project_id")]
    finally:
        connection.close()


def snapshot(arm: Path, out: Path) -> dict:
    if not INDEX_DB.is_file():
        raise SystemExit(f"找不到 Workspace 索引库: {INDEX_DB}")
    out.mkdir(parents=True, exist_ok=True)
    database_copy = out / "index.sqlite3"
    source = sqlite3.connect(str(INDEX_DB))
    target = sqlite3.connect(str(database_copy))
    try:
        source.backup(target)  # 一致快照，不受并发写影响
    finally:
        target.close()
        source.close()
    manifest = {
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "arm": str(arm),
        "git": git_state(arm),
        "tree_hash": tree_hash(arm),
        "index_db": str(INDEX_DB),
        "index_db_fingerprint": db_fingerprint(INDEX_DB),
        "index_db_file_sha256": sha256_file(database_copy),
        "projects": project_ids(),
    }
    (out / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def verify(arm: Path, origin: Path) -> dict:
    manifest = json.loads((origin / "manifest.json").read_text(encoding="utf-8"))
    current_tree = tree_hash(arm)
    current_git = git_state(arm)
    database_copy = origin / "index.sqlite3"
    current_db = db_fingerprint(INDEX_DB) if INDEX_DB.is_file() else None
    expected_db = manifest.get("index_db_fingerprint")
    return {
        "tree_match": current_tree == manifest["tree_hash"],
        "head_match": current_git["head"] == manifest["git"]["head"],
        "clean": not current_git["dirty"],
        # 快照里没有库、或目标库不存在，都必须判失败——否则两边都是 None 会"假通过"
        "index_db_match": bool(expected_db) and current_db is not None and current_db == expected_db,
        "expected": manifest,
        "current": {"git": current_git, "tree_hash": current_tree, "index_db_fingerprint": current_db},
    }


def reset(arm: Path, origin: Path, force: bool) -> int:
    manifest = json.loads((origin / "manifest.json").read_text(encoding="utf-8"))
    if SANDBOX_MARKER not in str(arm.resolve()):
        print(f"拒绝执行：{arm} 不在实验沙盒内（缺少 '{SANDBOX_MARKER}'）", file=sys.stderr)
        return 2
    if str(manifest["arm"]) != str(arm):
        print(f"拒绝执行：快照记录的是 {manifest['arm']}，与目标 {arm} 不一致", file=sys.stderr)
        return 2

    plan = [
        f"git -C {arm} checkout -- .",
        f"git -C {arm} checkout {manifest['git']['head'][:12]}",
        f"git -C {arm} clean -fdx",
        f"把 {origin / 'index.sqlite3'} 覆盖回 {INDEX_DB}",
    ]
    print("将要执行：")
    for line in plan:
        print(f"  - {line}")
    if not force:
        print("\n这是 dry-run。确认无误后加 --force 真正执行。")
        return 0

    run(["git", "checkout", "--", "."], arm)
    run(["git", "checkout", manifest["git"]["head"]], arm)
    run(["git", "clean", "-fdx"], arm)
    if (origin / "index.sqlite3").is_file():
        for suffix in ("", "-wal", "-shm"):
            stray = Path(str(INDEX_DB) + suffix)
            if stray.exists():
                stray.unlink()
        shutil.copy2(origin / "index.sqlite3", INDEX_DB)

    report = verify(arm, origin)
    ok = report["tree_match"] and report["head_match"] and report["clean"] and report["index_db_match"]
    print(json.dumps({
        "tree_match": report["tree_match"], "head_match": report["head_match"],
        "clean": report["clean"], "index_db_match": report["index_db_match"],
    }, ensure_ascii=False, indent=2))
    print("重置" + ("成功：环境已回到快照时刻" if ok else "**未完全还原，请检查**"))
    return 0 if ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="实验环境快照/重置/校验")
    sub = parser.add_subparsers(dest="command", required=True)

    take = sub.add_parser("snapshot", help="冻结当前环境")
    take.add_argument("--arm", required=True)
    take.add_argument("--out", required=True)

    check = sub.add_parser("verify", help="校验当前环境是否等于快照")
    check.add_argument("--arm", required=True)
    check.add_argument("--from", dest="origin", required=True)

    restore = sub.add_parser("reset", help="把环境还原到快照（破坏性）")
    restore.add_argument("--arm", required=True)
    restore.add_argument("--from", dest="origin", required=True)
    restore.add_argument("--force", action="store_true")

    args = parser.parse_args()
    arm = Path(args.arm)
    if args.command == "snapshot":
        manifest = snapshot(arm, Path(args.out))
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
        return 0
    if args.command == "verify":
        report = verify(arm, Path(args.origin))
        print(json.dumps({
            "tree_match": report["tree_match"], "head_match": report["head_match"],
            "clean": report["clean"], "index_db_match": report["index_db_match"],
        }, ensure_ascii=False, indent=2))
        return 0 if all((report["tree_match"], report["head_match"], report["clean"],
                         report["index_db_match"])) else 1
    return reset(arm, Path(args.origin), args.force)


if __name__ == "__main__":
    raise SystemExit(main())
