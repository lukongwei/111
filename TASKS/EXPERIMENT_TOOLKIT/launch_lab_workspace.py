"""在**隔离数据库**上启动一个 Workspace backend 实例（实验用）。

为什么需要它：实验的 ON 臂需要一个可以从零开始、可以反复重建的 Workspace 状态。
如果直接用 `DASHBOARD/data/index.sqlite3`，任何"重置"都会连带清掉 AI Workspace 自己的
索引和 append-only 审计表（文件级还原绕过触发器）。

本脚本通过 `make_handler(workspace_root, database_path=...)` 把实例指向实验专用库，
**不修改 `config/system.toml`、不碰正式库**。前端静态资源仍从仓库目录提供。

用法：

    python TASKS/EXPERIMENT_TOOLKIT/launch_lab_workspace.py \
        --database C:\\dsh-lab\\e1\\ws\\index.sqlite3 --port 8802
"""

from __future__ import annotations

import argparse
from http.server import ThreadingHTTPServer
from pathlib import Path
import sys

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from DASHBOARD.backend.server import make_handler  # noqa: E402


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="在隔离数据库上运行 Workspace backend")
    parser.add_argument("--database", required=True, help="实验专用 index 数据库路径")
    parser.add_argument("--experiment-database", default=None, help="可选：实验 Debug Cache 路径")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8802)
    args = parser.parse_args(argv[1:])

    database = Path(args.database).expanduser().resolve()
    database.parent.mkdir(parents=True, exist_ok=True)
    experiments = (
        Path(args.experiment_database).expanduser().resolve()
        if args.experiment_database
        else database.with_name("experiments.sqlite3")
    )
    handler = make_handler(REPO, database_path=database, experiment_database_path=experiments)
    server = ThreadingHTTPServer((args.host, args.port), handler)
    print(f"[lab-workspace] http://{args.host}:{args.port}  db={database}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
