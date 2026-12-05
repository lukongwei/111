"""注册本机常用项目到当前 Workspace Index。

只在通过 ``IndexService`` 注册、扫描和建立 Python 代码索引；
不直接写 SQLite 表，也不修改项目文件。
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from CORE.common.config import load_config
from CORE.index import IndexDatabase, IndexService


PROJECTS: tuple[tuple[str, Path], ...] = (
    ("输入法优化 (Documents)", Path(r"C:\Users\0\Documents\ChatGPT\输入法优化")),
    ("整理电脑", Path(r"C:\Users\0\Documents\ChatGPT\整理电脑")),
    ("B站项目整理", Path(r"D:\创作\项目\B站项目整理")),
    ("Study-Mate-1.0.0", Path(r"D:\创作\项目\study-mate\Study-Mate-1.0.0")),
    ("study-mate-gpt-host", Path(r"D:\创作\项目\study-mate\study-mate-gpt-host")),
    ("理论编写", Path(r"D:\创作\项目\理论编写")),
    ("输入法优化 (D盘)", Path(r"D:\创作\项目\输入法优化")),
    ("AI视频洞察", Path(r"D:\创作\项目\AI视频洞察")),
    ("AI Workspace", REPO_ROOT),
)

SKIPPED: tuple[tuple[str, Path, str], ...] = ()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="注册本机常用项目到 Workspace Index")
    parser.add_argument("--workspace", default=str(REPO_ROOT))
    parser.add_argument("--database", default=None)
    args = parser.parse_args(argv)

    workspace = Path(args.workspace).resolve()
    database_path = Path(args.database) if args.database else load_config(workspace).index_database

    with IndexDatabase(database_path) as database:
        index = IndexService(database)
        for name, path in PROJECTS:
            if not path.is_dir():
                print(f"跳过不存在: {name} -> {path}")
                continue
            project = index.register_project(name, path)
            scan = index.scan_project(project.project_id)
            code = index.index_code(project.project_id)
            counts = {
                "files": database.connection.execute(
                    "SELECT COUNT(*) FROM files WHERE project_id = ? AND status = 'active'",
                    (project.project_id,),
                ).fetchone()[0],
                "symbols": database.connection.execute(
                    "SELECT COUNT(*) FROM symbols WHERE project_id = ?",
                    (project.project_id,),
                ).fetchone()[0],
                "relations": database.connection.execute(
                    "SELECT COUNT(*) FROM relations WHERE project_id = ?",
                    (project.project_id,),
                ).fetchone()[0],
            }
            print(
                f"{project.project_id}\t{project.name}\t{project.root_path}\t"
                f"scan={scan.status}\tcode={code}\tcounts={counts}"
            )
        for name, path, reason in SKIPPED:
            print(f"未注册: {name} -> {path}\n  原因: {reason}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
