"""幂等的 interest_tracker 演示引导脚本。

用法（在仓库根目录执行）：

    python scripts/bootstrap_interest_tracker.py
    python scripts/bootstrap_interest_tracker.py --reset
    python scripts/bootstrap_interest_tracker.py --database DASHBOARD/data/index.sqlite3

脚本只做三件事：

1. 注册 ``PROJECTS/interest_tracker``（重复注册同一根路径会复用原 Project）。
2. 扫描文件并建立 Python Symbol / Relation（``scan`` + ``index_code``）。
3. 幂等写入演示语义链，重复运行不会产生重复 Problem / Goal / Module /
   Implementation / Tag / Annotation。

脚本不会修改 ``PROJECTS/interest_tracker`` 内的任何文件，也不直接手写 SQLite
表；所有数据库写入都通过 ``IndexService`` 与 ``SemanticService`` 完成。
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from CORE.common.config import load_config
from CORE.index import IndexDatabase, IndexService
from CORE.semantic import SemanticService


DEFAULT_PROJECT_NAME = "interest_tracker"
DEFAULT_PROJECT_PATH = REPO_ROOT / "PROJECTS" / "interest_tracker"

PROBLEM_TITLE = "个性化内容推荐"
PROBLEM_DEFINITION = "用户在个性化内容推荐场景中阅读文章，需要判断文章是否值得推荐。"
PROBLEM_FORMALIZATION = "输入用户行为与文章内容，输出推荐文章排序。"
PROBLEM_CONSTRAINTS = "推荐结果必须可解释，兴趣评分公式必须稳定可复现。"

GOAL_TITLE = "Calculate user interest score"
GOAL_DESCRIPTION = (
    "定义兴趣评分公式，根据文章输入计算分数并给出最终推荐排序；"
    "该 Goal 说明哪些 Module 实现了评分与推荐。"
)

MODULE_NAME = "Interest Scoring"
MODULE_FUNCTION = (
    "实现兴趣评分公式，把文章输入转换为可解释的兴趣分数，并解释评分构成。"
)
MODULE_RATIONALE = (
    "兴趣评分模块存在的原因是：推荐系统需要把文章输入转成可解释分数，"
    "并连接最终推荐排序。"
)
MODULE_TRIGGER = "新增推荐目标或调整评分公式时。"
MODULE_GAP = "文章输入与最终推荐之间缺少明确的评分解释。"
MODULE_RESPONSE = "建立兴趣评分模块，暴露可追溯的评分构成。"

SUPPORT_MODULE_NAME = "Recommendation Pipeline"
SUPPORT_MODULE_FUNCTION = "编排文章输入并生成最终推荐排序。"
SUPPORT_MODULE_RATIONALE = "推荐管线消费上游分数并生成最终推荐；公式变化会影响排序结果。"
SUPPORT_MODULE_TRIGGER = "需要解释文章如何变成推荐列表时。"
SUPPORT_MODULE_GAP = "推荐流程缺少可追溯描述。"
SUPPORT_MODULE_RESPONSE = "建立推荐管线来承载候选过滤与排序。"

RELATION_TRIGGER = "需要把语义落到具体文件。"
RELATION_GAP = "语义与文件之间缺少可追溯关系。"

TAGS = ("核心", "评分", "推荐")
TAG_RATIONALE = "{tag}标签说明该评分模块在推荐链路中的作用。"

ANNOTATION_MEANING = "核心业务评分逻辑"
ANNOTATION_ENGINEERING_PROBLEM = "文章如何从输入走到最终推荐？"
ANNOTATION_ENGINEERING_GOAL = "让兴趣评分结果可解释、可追溯。"
ANNOTATION_MATHEMATICAL_PROBLEM = "f(文章, 用户行为) -> 兴趣分数"
ANNOTATION_TRIGGER = "需要解释推荐排序或修改评分公式时。"
ANNOTATION_GAP = "模块为什么存在、由哪些文件实现、测试在哪里都不清晰。"
ANNOTATION_RESPONSE = "该模块存在是为了把评分公式与调用方、测试和推荐排序串起来。"

# (module_name, relative_path, observed_meaning, realized_by_rationale)
IMPLEMENTATIONS = (
    (
        MODULE_NAME,
        "src/interest_tracker/scoring.py",
        "兴趣评分公式与可解释评分规则。",
        "评分规则由 scoring.py 负责。",
    ),
    (
        SUPPORT_MODULE_NAME,
        "src/interest_tracker/service.py",
        "编排文章输入并生成推荐。",
        "推荐编排由 service.py 负责。",
    ),
    (
        SUPPORT_MODULE_NAME,
        "src/interest_tracker/recommender.py",
        "对上游分数排序并输出最终推荐。",
        "推荐排序由 recommender.py 负责。",
    ),
)


def _find_object(
    semantic: SemanticService,
    object_type: str,
    column: str,
    value: Any,
    predicate: Any = None,
    project_id: str | None = None,
) -> dict[str, Any] | None:
    """按列值在语义对象中查找，找到即复用，保证幂等。"""

    for row in semantic.list_objects(object_type, limit=500, project_id=project_id):
        if row.get(column) == value and (predicate is None or predicate(row)):
            return row
    return None


def _active_relation(
    semantic: SemanticService,
    source_type: str,
    source_id: str,
    relation_type: str,
    target_type: str,
    target_id: str,
) -> bool:
    for relation in semantic.relations_for(source_type, source_id):
        if (
            relation.relation_type == relation_type
            and relation.target_type == target_type
            and relation.target_id == target_id
            and relation.state == "active"
        ):
            return True
    return False


def _file_id(database: IndexDatabase, project_id: str, relative_path: str) -> str:
    row = database.connection.execute(
        "SELECT file_id FROM files WHERE project_id = ? AND current_path = ? AND status = 'active'",
        (project_id, relative_path),
    ).fetchone()
    if row is None:
        raise KeyError(f"索引中找不到活动文件: {relative_path}")
    return str(row["file_id"])


def seed_demo_semantics(database: IndexDatabase, project_id: str) -> dict[str, Any]:
    """幂等写入问题 -> 目标 -> 模块 -> 实现链以及标签、注释。"""

    semantic = SemanticService(database)
    created = {"problems": 0, "goals": 0, "modules": 0, "implementations": 0,
               "relations": 0, "tags": 0, "annotations": 0}
    reused = {"problems": 0, "goals": 0, "modules": 0, "implementations": 0,
              "relations": 0, "tags": 0, "annotations": 0}

    # 1. Problem（Human provenance，标题唯一）
    problem = _find_object(semantic, "problem", "title", PROBLEM_TITLE, project_id=project_id)
    if problem is None:
        obj = semantic.create_problem(
            PROBLEM_TITLE, PROBLEM_DEFINITION, PROBLEM_FORMALIZATION,
            PROBLEM_CONSTRAINTS, human="Human", project_id=project_id,
        )
        problem = {"problem_id": obj.object_id, **obj.data}
        created["problems"] += 1
    else:
        reused["problems"] += 1
    problem_id = str(problem["problem_id"])
    semantic.link_project(project_id, "problem", problem_id)

    # 2. Goal（标题唯一）
    goal = _find_object(semantic, "goal", "title", GOAL_TITLE, project_id=project_id)
    if goal is None:
        obj = semantic.create_goal(
            GOAL_TITLE, GOAL_DESCRIPTION, provenance="AI", created_by="AI",
            project_id=project_id,
        )
        goal = {"goal_id": obj.object_id, **obj.data}
        created["goals"] += 1
    else:
        reused["goals"] += 1
    goal_id = str(goal["goal_id"])
    semantic.link_project(project_id, "goal", goal_id)

    # 3. Problem -derives-> Goal
    if not _active_relation(semantic, "problem", problem_id, "derives", "goal", goal_id):
        semantic.relate(
            "problem", problem_id, "derives", "goal", goal_id,
            "个性化内容推荐需要工程目标来量化兴趣。",
            "问题定义后。", "缺少工程目标。", "建立评分目标。",
            provenance="AI", created_by="AI",
        )
        created["relations"] += 1
    else:
        reused["relations"] += 1

    # 4. Module（名称 + primary_goal 唯一）
    def _module_lookup(name: str) -> dict[str, Any] | None:
        return _find_object(
            semantic, "module", "name", name,
            predicate=lambda row: row.get("primary_goal_id") == goal_id,
            project_id=project_id,
        )

    module = _module_lookup(MODULE_NAME)
    if module is None:
        obj = semantic.create_module(
            MODULE_NAME, MODULE_FUNCTION, goal_id, MODULE_RATIONALE,
            MODULE_TRIGGER, MODULE_GAP, MODULE_RESPONSE,
            provenance="AI", created_by="AI", project_id=project_id,
        )
        module = {"module_id": obj.object_id, **obj.data}
        created["modules"] += 1
    else:
        reused["modules"] += 1
    module_id = str(module["module_id"])
    semantic.link_project(project_id, "module", module_id)

    support = _module_lookup(SUPPORT_MODULE_NAME)
    if support is None:
        obj = semantic.create_module(
            SUPPORT_MODULE_NAME, SUPPORT_MODULE_FUNCTION, goal_id, SUPPORT_MODULE_RATIONALE,
            SUPPORT_MODULE_TRIGGER, SUPPORT_MODULE_GAP, SUPPORT_MODULE_RESPONSE,
            provenance="AI", created_by="AI", project_id=project_id,
        )
        support = {"module_id": obj.object_id, **obj.data}
        created["modules"] += 1
    else:
        reused["modules"] += 1
    support_id = str(support["module_id"])
    semantic.link_project(project_id, "module", support_id)

    modules_by_name = {MODULE_NAME: module_id, SUPPORT_MODULE_NAME: support_id}

    # 5. Implementation + module -realized_by-> implementation
    for module_name, relative_path, observed_meaning, rationale in IMPLEMENTATIONS:
        file_id = _file_id(database, project_id, relative_path)
        implementation = _find_object(
            semantic, "implementation", "reference_id", file_id,
            predicate=lambda row, pid=project_id: (
                row.get("reference_type") == "file" and row.get("project_id") == pid
            ),
            project_id=project_id,
        )
        if implementation is None:
            obj = semantic.create_implementation(
                "file", file_id, observed_meaning, project_id=project_id, created_by="System",
            )
            implementation = {"implementation_id": obj.object_id, **obj.data}
            created["implementations"] += 1
        else:
            reused["implementations"] += 1
        implementation_id = str(implementation["implementation_id"])
        target_module_id = modules_by_name[module_name]
        if not _active_relation(
            semantic, "module", target_module_id, "realized_by", "implementation", implementation_id
        ):
            semantic.relate(
                "module", target_module_id, "realized_by", "implementation", implementation_id,
                rationale, RELATION_TRIGGER, RELATION_GAP, f"登记 {relative_path} 的语义事实。",
                provenance="System", created_by="System",
            )
            created["relations"] += 1
        else:
            reused["relations"] += 1

    # 6. Tags（module + tag 唯一）
    for tag in TAGS:
        existing = [
            row for row in semantic.tags_for("module", module_id)
            if row.get("tag") == tag and row.get("state") == "active"
        ]
        if not existing:
            semantic.add_tag(
                "module", module_id, tag, TAG_RATIONALE.format(tag=tag),
                provenance="Human", actor="人工",
            )
            created["tags"] += 1
        else:
            reused["tags"] += 1

    # 7. Annotation（module + meaning 唯一）
    existing_annotations = [
        row for row in semantic.annotations_for("module", module_id)
        if row.get("meaning") == ANNOTATION_MEANING and row.get("state") == "active"
    ]
    if not existing_annotations:
        semantic.annotate(
            "module", module_id, ANNOTATION_MEANING,
            engineering_problem=ANNOTATION_ENGINEERING_PROBLEM,
            engineering_goal=ANNOTATION_ENGINEERING_GOAL,
            mathematical_problem=ANNOTATION_MATHEMATICAL_PROBLEM,
            origin_type="Manual",
            trigger=ANNOTATION_TRIGGER,
            gap=ANNOTATION_GAP,
            response=ANNOTATION_RESPONSE,
            provenance="Human", created_by="人工",
        )
        created["annotations"] += 1
    else:
        reused["annotations"] += 1

    return {
        "problem_id": problem_id,
        "goal_id": goal_id,
        "module_id": module_id,
        "support_module_id": support_id,
        "created": created,
        "reused": reused,
    }


def bootstrap(
    database_path: Path | str,
    project_path: Path | str = DEFAULT_PROJECT_PATH,
    project_name: str = DEFAULT_PROJECT_NAME,
) -> dict[str, Any]:
    """执行一次完整的注册 / 扫描 / 代码索引 / 语义播种。"""

    database_path = Path(database_path)
    project_root = Path(project_path).resolve()
    if not project_root.is_dir():
        raise FileNotFoundError(f"项目目录不存在: {project_root}")

    with IndexDatabase(database_path) as database:
        index = IndexService(database)
        project = index.register_project(project_name, project_root)
        project_id = project.project_id
        scan = index.scan_project(project_id)
        code = index.index_code(project_id)
        semantic_summary = seed_demo_semantics(database, project_id)
        counts = {
            "files": database.connection.execute(
                "SELECT COUNT(*) FROM files WHERE project_id = ? AND status = 'active'",
                (project_id,),
            ).fetchone()[0],
            "symbols": database.connection.execute(
                "SELECT COUNT(*) FROM symbols WHERE project_id = ?", (project_id,)
            ).fetchone()[0],
            "relations": database.connection.execute(
                "SELECT COUNT(*) FROM relations WHERE project_id = ?", (project_id,)
            ).fetchone()[0],
            "semantic_objects": database.connection.execute(
                "SELECT COUNT(*) FROM semantic_problems").fetchone()[0]
                + database.connection.execute("SELECT COUNT(*) FROM semantic_goals").fetchone()[0]
                + database.connection.execute("SELECT COUNT(*) FROM semantic_modules").fetchone()[0]
                + database.connection.execute(
                    "SELECT COUNT(*) FROM semantic_implementations").fetchone()[0],
            "tags": database.connection.execute("SELECT COUNT(*) FROM semantic_tags").fetchone()[0],
            "annotations": database.connection.execute(
                "SELECT COUNT(*) FROM semantic_annotations").fetchone()[0],
        }
        database_path = database.path

    return {
        "database": str(database_path),
        "project_id": project_id,
        "project_name": project.name,
        "project_root": str(project.root_path),
        "scan": {"status": scan.status, "added": scan.added_count,
                 "changed": scan.changed_count, "deleted": scan.deleted_count},
        "code": dict(code),
        "counts": counts,
        "semantic": semantic_summary,
    }


def _print_summary(result: dict[str, Any]) -> None:
    print("interest_tracker 演示数据引导完成。")
    print(f"  数据库: {result['database']}")
    print(f"  项目: {result['project_id']} {result['project_name']} -> {result['project_root']}")
    scan = result["scan"]
    print(f"  扫描: status={scan['status']} added={scan['added']} changed={scan['changed']} deleted={scan['deleted']}")
    print(f"  代码索引: files={result['code'].get('files')} symbols={result['code'].get('symbols')} relations={result['code'].get('relations')}")
    counts = result["counts"]
    print(f"  活动文件={counts['files']} Symbols={counts['symbols']} Relations={counts['relations']}")
    print(f"  语义对象={counts['semantic_objects']} 标签={counts['tags']} 注释={counts['annotations']}")
    semantic = result["semantic"]
    print(
        "  语义链: "
        f"Problem {semantic['problem_id']} -> Goal {semantic['goal_id']} -> "
        f"Module {semantic['module_id']} (+支撑模块 {semantic['support_module_id']})"
    )
    created = semantic["created"]
    reused = semantic["reused"]
    print(
        "  本次写入: "
        f"新增 problem={created['problems']} goal={created['goals']} module={created['modules']} "
        f"implementation={created['implementations']} relation={created['relations']} "
        f"tag={created['tags']} annotation={created['annotations']}"
    )
    print(
        "  幂等复用: "
        f"problem={reused['problems']} goal={reused['goals']} module={reused['modules']} "
        f"implementation={reused['implementations']} relation={reused['relations']} "
        f"tag={reused['tags']} annotation={reused['annotations']}"
    )
    print("  可重复运行；不会修改 PROJECTS/interest_tracker 内的文件。")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="引导 interest_tracker 演示语义数据（幂等）")
    parser.add_argument("--workspace", default=str(REPO_ROOT), help="工作区根目录")
    parser.add_argument("--database", default=None, help="SQLite 路径，默认读取 config/system.toml")
    parser.add_argument("--project-name", default=DEFAULT_PROJECT_NAME, help="注册的 Project 名称")
    parser.add_argument("--project-path", default=str(DEFAULT_PROJECT_PATH), help="interest_tracker 项目根目录")
    parser.add_argument(
        "--reset", action="store_true",
        help="先删除目标 SQLite 及其 WAL/SHM 再重建（仅用于干净演示环境）",
    )
    args = parser.parse_args(argv)

    workspace = Path(args.workspace).resolve()
    database_path = Path(args.database) if args.database else load_config(workspace).index_database
    if args.reset:
        for suffix in ("", "-wal", "-shm"):
            candidate = Path(str(database_path) + suffix)
            if candidate.exists():
                candidate.unlink()
                print(f"已删除: {candidate}")
    result = bootstrap(database_path, Path(args.project_path), args.project_name)
    _print_summary(result)
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001 - 旧终端兼容
        pass
    raise SystemExit(main())
