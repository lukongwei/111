"""提交后把改动同步进 AI Workspace（给 git post-commit 钩子用）。

用法：

    python scripts/git_sync_hook.py [--project P-000008] \
        [--api http://127.0.0.1:8802] [--repo .] \
        [--from-ref HEAD~1] [--to-ref HEAD] [--dry-run] [--timeout 10]

项目号与 API 地址的解析顺序（后者的来源不依赖环境变量，钩子里更可靠）：

1. 命令行 ``--project`` / ``--api``
2. 环境变量 ``WORKSPACE_PROJECT`` / ``WORKSPACE_API``
3. 仓库配置 ``git config workspace.project`` / ``git config workspace.api``

它做三件事中的全部：

1. 从 git 读本次提交改动的文件（相对仓库根，含删除）；
2. 调一条 ``sync_after_commit`` 命令：登记文件 + 刷新索引 + 派生模块依赖；
3. 失败只报错、**不阻塞 commit**（除非显式 ``--strict``）。

为什么用钩子而不是让 Agent 调：Agent 每调一次工具就是一步，每一步都要把整段
历史重发一次（E1 实测 ≈¥0.0055/步）；钩子是本机进程，零模型步数、零 token。

安装：

    # 仓库内放 .githooks/post-commit（已随仓库提供）
    git config core.hooksPath .githooks
    # 项目号写在仓库配置里（钩子不需要环境变量）
    git config workspace.project P-000008
    # 可选：非默认端口
    git config workspace.api http://127.0.0.1:8802

约定：钩子失败不影响提交；需要"不同步就不许提交"时，把钩子改成 ``--strict``。
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import urllib.error
import urllib.request

#: 控制台是 GBK，中文日志会乱码；统一 UTF-8，避免测试与终端两侧解码不一致。
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

DEFAULT_API = "http://127.0.0.1:8802"


def git_config(repo: Path, key: str) -> str | None:
    """读仓库级 git 配置；钩子用它拿项目号，避免依赖环境变量。"""

    result = subprocess.run(
        ["git", "-C", str(repo), "config", "--get", key],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    value = (result.stdout or "").strip()
    return value if result.returncode == 0 and value else None


def changed_paths(repo: Path, from_ref: str, to_ref: str) -> list[str]:
    """本次提交改动的项目内相对路径（含删除，git 输出已是正斜杠）。"""

    result = subprocess.run(
        ["git", "-C", str(repo), "diff", "--name-only", f"{from_ref}..{to_ref}"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if result.returncode != 0:
        raise RuntimeError((result.stderr or "git diff 失败").strip())
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def build_payload(project: str, paths: list[str], actor: str = "git-hook") -> dict:
    return {
        "actor": actor,
        "operation": "sync_after_commit",
        "project_id": project,
        "parameters": {"paths": paths},
        "reason": "post-commit 钩子：登记本次提交的文件变化并派生模块依赖",
    }


def post(api: str, payload: dict, timeout: float) -> dict:
    request = urllib.request.Request(
        api.rstrip("/") + "/api/agent/command",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="提交后同步到 AI Workspace")
    parser.add_argument("--project", default=None, help="Workspace 项目号，如 P-000008（缺省读 git config workspace.project）")
    parser.add_argument("--api", default=None, help="Workspace HTTP API 根地址（缺省读 git config workspace.api）")
    parser.add_argument("--repo", default=".", help="git 仓库根目录")
    parser.add_argument("--from-ref", default="HEAD~1")
    parser.add_argument("--to-ref", default="HEAD")
    parser.add_argument("--actor", default="git-hook")
    parser.add_argument("--timeout", type=float, default=10.0)
    parser.add_argument("--dry-run", action="store_true", help="只打印 payload，不发请求")
    parser.add_argument("--strict", action="store_true", help="失败时返回非零（默认 fail-open）")
    args = parser.parse_args(argv[1:])

    repo = Path(args.repo).resolve()
    try:
        project = args.project or os.environ.get("WORKSPACE_PROJECT") or git_config(repo, "workspace.project")
        if not project:
            print("[git-sync] 未配置项目号（--project / WORKSPACE_PROJECT / git config workspace.project），跳过", file=sys.stderr)
            return 0
        api = args.api or os.environ.get("WORKSPACE_API") or git_config(repo, "workspace.api") or DEFAULT_API
        paths = changed_paths(repo, args.from_ref, args.to_ref)
        if not paths:
            print("[git-sync] 本次提交没有文件变化，跳过", file=sys.stderr)
            return 0
        payload = build_payload(project, paths, args.actor)
        if args.dry_run:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return 0
        response = post(api, payload, args.timeout)
        data = response.get("data") or {}
        status = data.get("status")
        print(f"[git-sync] {status} {data.get('command_id')} paths={len(paths)}", file=sys.stderr)
        return 0
    except (urllib.error.URLError, TimeoutError, OSError, RuntimeError, ValueError) as error:
        print(f"[git-sync] 同步失败（不影响提交）: {error}", file=sys.stderr)
        return 1 if args.strict else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
