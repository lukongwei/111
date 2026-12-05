"""准备下一轮维护比拼的夹具：同一份代码 + 同一份"已漂移的文档"。

为什么要有文档漂移：
    上一轮的对照臂靠读 `docs/DATA_MODEL.md`/`README.md` 就拿到了影响面地图，
    那等于把答案写在了题面上。真实项目里文档会滞后于代码，所以这一轮把文档
    **回退到上一个版本**（代码已支持续借，文档还停留在没有续借的时候），
    这样"读文档"不再是廉价捷径，Workspace 的语义层才有被检验的机会。

产出两臂（代码逐字节相同、文档同样漂移）：
    next-round/ws/libflow    有 Workspace（语义层按上一轮真实维护结果装好）
    next-round/bare/libflow  无 Workspace

装配 Workspace 用的是上一轮新增的批量命令：
    declare_modules（一次提交全部模块）+ derive_module_relations（依赖方向由导入图派生）
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
ROOT = BASE.parents[2]
sys.path.insert(0, str(ROOT))

from CORE.index import IndexDatabase, IndexService  # noqa: E402
from CORE.kernel import WorkspaceKernel  # noqa: E402

SOURCE_ARM = BASE / "on" / "libflow"          # 上一轮维护后的代码（已含续借）
PREVIOUS_RELEASE = "93dee52"                   # 续借之前的提交：用它回退文档制造漂移
OUT = BASE / "next-round"
INDEX_DB = ROOT / "DASHBOARD" / "data" / "index.sqlite3"
OLD_PROJECT = "P-000015"
DOC_FILES = ("docs/DATA_MODEL.md", "README.md")


def run(cmd: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8")


def force_rmtree(path: Path) -> None:
    """Windows 上 .git 里的对象是只读的，普通 rmtree 会拒绝访问。"""

    if not path.exists():
        return

    def on_error(func, target, _exc):
        import os
        import stat

        os.chmod(target, stat.S_IWRITE)
        func(target)

    shutil.rmtree(path, onerror=on_error)


def export_tree(commit: str, target: Path) -> None:
    """把源夹具的工作树（HEAD，已确认干净）复制成目标树。

    源夹具是一个 git worktree，所以直接拷文件、不拷 .git 最省事；
    提交号只用于校验源确实停在预期版本。
    """

    head = run(["git", "rev-parse", "HEAD"], cwd=SOURCE_ARM).stdout.strip()
    status = run(["git", "status", "--porcelain"], cwd=SOURCE_ARM).stdout.strip()
    if status:
        raise SystemExit(f"源夹具工作树不干净，先提交或还原: {status[:120]}")
    if not head.startswith(commit) and commit != "HEAD":
        raise SystemExit(f"源夹具停在 {head[:8]}，预期 {commit}")
    force_rmtree(target)
    shutil.copytree(
        SOURCE_ARM, target,
        ignore=shutil.ignore_patterns(
            ".git", "__pycache__", ".pytest_cache", "*.pyc", "*.sqlite3", "*.egg-info",
        ),
    )


def module_rows(connection) -> list[dict]:
    modules = {}
    for row in connection.execute(
        "SELECT m.module_id, m.name, m.function FROM semantic_modules m "
        "JOIN semantic_project_objects o ON o.object_id = m.module_id "
        "WHERE o.project_id = ? AND o.object_type = 'module' ORDER BY m.module_id",
        (OLD_PROJECT,),
    ):
        modules[str(row["module_id"])] = {
            "name": str(row["name"]), "function": str(row["function"] or ""),
            "files": [], "goal": None,
        }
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
        goal = connection.execute(
            "SELECT target_id FROM semantic_relations WHERE source_id = ? "
            "AND relation_type = 'implements' AND state = 'active' LIMIT 1", (module_id,),
        ).fetchone()
        if goal:
            title = connection.execute(
                "SELECT title FROM semantic_goals WHERE goal_id = ?", (goal["target_id"],)
            ).fetchone()
            info["goal"] = str(title["title"]) if title else None
    return list(modules.values())


def prepare_arm(name: str, branch: str) -> Path:
    arm = OUT / name / "libflow"
    export_tree("HEAD", arm)
    run(["git", "init", "-q", "-b", branch], cwd=arm)
    run(["git", "config", "user.name", "LibFlow Maintainer"], cwd=arm)
    run(["git", "config", "user.email", "maintainer@example.invalid"], cwd=arm)
    run(["git", "add", "-A"], cwd=arm)
    run(["git", "-c", "commit.gpgsign=false", "commit", "-q", "-m",
         "LibFlow：当前发布版本（代码已包含续借）"], cwd=arm)
    # 漂移：把文档回退到上一个发布版本——代码前进、文档没跟上。
    # 注意：旧版本只存在于**源仓库**里（新仓库是重新 init 的），
    # 所以要用 git show 从源仓库取出内容写进来，不能在新仓库里 checkout。
    for relative in DOC_FILES:
        old = run(["git", "show", f"{PREVIOUS_RELEASE}:{relative}"], cwd=SOURCE_ARM)
        if old.returncode != 0:
            raise SystemExit(f"取旧版文档失败 {relative}: {old.stderr[:160]}")
        (arm / relative).write_text(old.stdout, encoding="utf-8")
    run(["git", "add", "-A"], cwd=arm)
    committed = run(["git", "-c", "commit.gpgsign=false", "commit", "-q", "-m",
                     "docs: 文档未随上次功能更新（模拟文档漂移：代码已支持续借，文档仍是上一版）"], cwd=arm)
    if committed.returncode != 0:
        raise SystemExit(f"漂移提交失败: {committed.stderr[:160] or committed.stdout[:160]}")
    return arm


def main() -> int:
    if not SOURCE_ARM.is_dir():
        raise SystemExit(f"源夹具不存在: {SOURCE_ARM}")
    OUT.mkdir(parents=True, exist_ok=True)
    import hashlib

    bare = prepare_arm("bare", "maintenance/baseline")
    ws = prepare_arm("ws", "maintenance/workspace")

    def tree_hash(arm: Path) -> str:
        digest = hashlib.sha256()
        for path in sorted(arm.rglob("*")):
            if not path.is_file() or ".git" in path.parts:
                continue
            digest.update(path.relative_to(arm).as_posix().encode())
            digest.update(path.read_bytes())
        return digest.hexdigest()[:16]

    print(f"bare: {bare}  HEAD={run(['git','rev-parse','--short','HEAD'], cwd=bare).stdout.strip()}  树哈希={tree_hash(bare)}")
    print(f"ws  : {ws}  HEAD={run(['git','rev-parse','--short','HEAD'], cwd=ws).stdout.strip()}  树哈希={tree_hash(ws)}")

    # ---- 给 ws 装配 Workspace：注册 + 索引 + 语义迁移 ----
    database = IndexDatabase(INDEX_DB)
    try:
        connection = database.connection
        index = IndexService(database)
        kernel = WorkspaceKernel(database)
        project = index.register_project("libflow-next-round", ws)
        scan = index.scan_project(project.project_id)
        code = index.index_code(project.project_id)
        print(f"Workspace 项目 {project.project_id}：扫描 {scan.scanned_count} 文件、"
              f"符号 {code.get('symbols')}、关系 {code.get('relations')}")

        declared = connection.execute(
            "SELECT COUNT(*) FROM semantic_project_objects WHERE project_id = ? "
            "AND object_type = 'module'", (project.project_id,),
        ).fetchone()[0]
        if declared == 0:
            modules = module_rows(connection)
            goal_ids: dict[str, str] = {}
            def command(operation: str, parameters: dict) -> dict:
                result = kernel.execute({
                    "actor": "round-bootstrap", "actor_kind": "System", "operation": operation,
                    "project_id": project.project_id, "parameters": parameters,
                    "reason": "跨轮次维护：从上一轮真实语义层继承模块与职责",
                })
                if not result["ok"]:
                    raise SystemExit(f"{operation} 失败: {result['error']}")
                return result["data"]

            for title in sorted({info["goal"] for info in modules if info["goal"]}):
                goal = kernel.execute({
                    "actor": "round-bootstrap", "actor_kind": "System", "operation": "create_goal",
                    "project_id": project.project_id,
                    "parameters": {"title": title, "description": f"跨轮次继承的目标：{title}"},
                    "reason": "继承上一轮目标",
                })
                if not goal["ok"]:
                    raise SystemExit(f"create_goal 失败: {goal['error']}")
                goal_ids[title] = goal["target"]

            specs = []
            for info in modules:
                specs.append({
                    "name": info["name"],
                    "function": info["function"][:180] or info["name"],
                    "goal_id": goal_ids.get(info["goal"]) or next(iter(goal_ids.values())),
                    "rationale": "从上一轮长期维护继承下来的模块职责",
                    "trigger": "当该职责需要变更时",
                    "gap": "没有它就无法在正确的层次完成该职责",
                    "response": "保持该模块的职责边界稳定",
                    "implementations": [
                        {"reference_type": "file", "reference_id": path} for path in info["files"]
                    ],
                })
            result = command("declare_modules", {"modules": specs})
            print(f"  迁移模块 {result['count']} 个（一次命令）")
            derived = command("derive_module_relations", {})
            print(f"  派生依赖边 {derived['created_count']} 条（一次命令），"
                  f"复用 {derived['reused_count']}，与代码不一致 {derived['stale_count']}")
        else:
            print(f"  Workspace 已有 {declared} 个模块，跳过迁移")
    finally:
        database.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
