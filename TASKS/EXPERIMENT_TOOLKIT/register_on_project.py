"""把 ON 臂的空项目注册进 Workspace（只注册与建索引，不写任何语义）。

语义层必须由 ON 臂的 Agent 在工作过程中自己写出来——这是本次实验的处理：
"长期维护中的 Workspace" 是由维护者一行一行维护出来的，不是预先喂进去的。
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from CORE.index import IndexDatabase, IndexService  # noqa: E402

ON_ARM = ROOT / "PROJECTS" / "_experiment_sandbox" / "libflow-ab" / "on" / "libflow"
INDEX_DB = ROOT / "DASHBOARD" / "data" / "index.sqlite3"


def main() -> int:
    ON_ARM.mkdir(parents=True, exist_ok=True)
    database = IndexDatabase(INDEX_DB)
    try:
        index = IndexService(database)
        project = index.register_project("libflow-workspace", ON_ARM)
        scan = index.scan_project(project.project_id)
        code = index.index_code(project.project_id)
        modules = database.connection.execute(
            "SELECT COUNT(*) FROM semantic_project_objects WHERE project_id = ? "
            "AND object_type = 'module'", (project.project_id,),
        ).fetchone()[0]
        print(f"project_id={project.project_id}")
        print(f"root={ON_ARM}")
        print(f"扫描文件={scan.scanned_count} 符号={code.get('symbols')} 关系={code.get('relations')}")
        print(f"现有语义模块数={modules}（应为 0：语义要由 Agent 自己写）")
        return 0
    finally:
        database.close()


if __name__ == "__main__":
    raise SystemExit(main())
