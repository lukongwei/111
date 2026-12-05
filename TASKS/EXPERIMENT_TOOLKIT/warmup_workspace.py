"""为 Workspace 臂准备"长期维护中"的 Workspace 状态。

这不是实验处理本身，而是实验的**起点设定**：
ON 组的操作前提是"Workspace 一直被人和 Agent 共同维护着"，因此它一开始就有
项目索引 + 语义层；OFF 组只有代码。两者的**代码起点完全相同**（同一 commit）。

做三件事：
1. 注册 ON 臂项目并全量扫描 + 代码索引（files / symbols / relations）；
2. 用一条条 `declare_module` 复合命令写入语义层：
   2 个 Goal、10 个 Module、每个 Module 绑定实现文件（源码 + 对应测试）、
   Module→Goal 的 implements、Module→Module 的 depends_on / shares_data_with；
3. 自检：用 impact 查询验证「改 TaskStatus 会影响哪些模块」答得出来。

只调用 Workspace Kernel，不直接写数据库。
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from CORE.index import IndexDatabase, IndexService  # noqa: E402
from CORE.kernel import WorkspaceKernel  # noqa: E402

ON_ARM = ROOT / "PROJECTS" / "_experiment_sandbox" / "minitaskflow-ab" / "on" / "minitaskflow"
INDEX_DB = ROOT / "DASHBOARD" / "data" / "index.sqlite3"
PROJECT_NAME = "minitaskflow-workspace"
ACTOR = "setup"
REASON = "为长期维护对照实验准备 Workspace 起点：模块、实现绑定与依赖关系"

GOAL_LIFECYCLE = "任务的生命周期与状态语义在长期维护中保持一致"
GOAL_DATA = "任务数据在存储、查询、统计与导入导出之间保持一致"

# name, function, goal, 源文件, 测试文件, 依赖的上游模块名
MODULES = [
    ("domain.enums", "定义任务状态与优先级的取值范围、解析与排序次序",
     GOAL_LIFECYCLE, "app/domain/enums.py", "tests/test_domain.py", []),
    ("domain.task", "定义 Task / TaskFilter / SortField 的数据形状",
     GOAL_DATA, "app/domain/task.py", "tests/test_domain.py", ["domain.enums"]),
    ("domain.rules", "集中全部业务规则：校验、状态迁移、逾期判定、过滤谓词与排序键",
     GOAL_LIFECYCLE, "app/domain/rules.py", "tests/test_rules.py",
     ["domain.enums", "domain.task"]),
    ("storage.sqlite", "SQLite 连接、schema 与 SQL 执行，不含业务规则",
     GOAL_DATA, "app/storage/sqlite.py", "tests/test_repository.py", []),
    ("repositories.task_repository", "Task 与数据库行的映射以及增删改查",
     GOAL_DATA, "app/repositories/task_repository.py", "tests/test_repository.py",
     ["domain.task", "domain.rules", "storage.sqlite"]),
    ("services.task_service", "任务写操作的业务实现：创建、修改、删除、状态流转、标签",
     GOAL_LIFECYCLE, "app/services/task_service.py", "tests/test_service.py",
     ["domain.rules", "repositories.task_repository"]),
    ("services.query_service", "只读的过滤、排序与截断",
     GOAL_DATA, "app/services/query_service.py", "tests/test_query.py",
     ["domain.task", "domain.rules", "repositories.task_repository"]),
    ("statistics.task_statistics", "基于任务数据的数量、分布、逾期与完成率统计",
     GOAL_DATA, "app/statistics/task_statistics.py", "tests/test_statistics.py",
     ["domain.rules", "repositories.task_repository"]),
    ("import_export.json_io", "JSON 导入导出，导入必须复用服务层与领域校验",
     GOAL_DATA, "app/import_export/json_io.py", "tests/test_import_export.py",
     ["domain.rules", "services.task_service"]),
    ("cli", "命令行入口：参数解析、调用服务、格式化输出",
     GOAL_LIFECYCLE, "app/cli.py", "tests/test_cli.py",
     ["services.task_service", "services.query_service", "statistics.task_statistics",
      "import_export.json_io"]),
]

# 相互之间没有直接依赖、但共享同一份领域数据或仓储的关系
SHARED_DATA = [
    ("services.query_service", "statistics.task_statistics"),
    ("services.task_service", "import_export.json_io"),
    ("domain.task", "repositories.task_repository"),
]


def main() -> int:
    if not ON_ARM.is_dir():
        raise SystemExit(f"ON 臂目录不存在: {ON_ARM}")
    database = IndexDatabase(INDEX_DB)
    kernel = WorkspaceKernel(database)
    index = IndexService(database)
    try:
        # register_project 按 root_path 幂等：重复运行不会产生新项目。
        project = index.register_project(PROJECT_NAME, ON_ARM)
        print(f"项目 {project.project_id} -> {ON_ARM}")
        scan = index.scan_project(project.project_id)
        code = index.index_code(project.project_id)
        print(f"扫描: {scan.scanned_count} 个文件；符号 {code.get('symbols')}；关系 {code.get('relations')}")

        def run(operation: str, parameters: dict) -> dict:
            result = kernel.execute({
                "actor": ACTOR, "actor_kind": "Human", "operation": operation,
                "project_id": project.project_id, "parameters": parameters, "reason": REASON,
            })
            if not result["ok"]:
                raise SystemExit(f"{operation} 失败: {result['error']}")
            return result

        # 幂等：已有的 Goal / Module 按名称复用，保证脚本可以重复运行。
        existing_goals = {
            str(item.get("title")): str(item.get("goal_id"))
            for item in kernel.semantic.list_objects(
                "goal", project_id=project.project_id, limit=500
            )
        }
        existing_modules = {
            str(item.get("name")): str(item.get("module_id"))
            for item in kernel.semantic.list_objects(
                "module", project_id=project.project_id, limit=500
            )
        }

        goals: dict[str, str] = {}
        for title in (GOAL_LIFECYCLE, GOAL_DATA):
            if title in existing_goals:
                goals[title] = existing_goals[title]
                print(f"复用 Goal {goals[title]}: {title}")
                continue
            goals[title] = run("create_goal", {
                "title": title,
                "description": f"MiniTaskFlow 的长期维护目标：{title}",
            })["target"]
            print(f"新建 Goal {goals[title]}: {title}")

        module_ids: dict[str, str] = {}
        for name, function, goal, source, test_file, dependencies in MODULES:
            if name in existing_modules:
                module_ids[name] = existing_modules[name]
                print(f"  复用 {name:<32} {module_ids[name]}")
                continue
            relations = [{
                "source_type": "module", "source_id": "$module",
                "relation_type": "implements", "target_type": "goal",
                "target_id": goals[goal],
                "rationale": f"{name} 直接服务于该目标",
            }]
            for dependency in dependencies:
                relations.append({
                    "source_type": "module", "source_id": "$module",
                    "relation_type": "depends_on", "target_type": "module",
                    "target_id": module_ids[dependency],
                    "rationale": f"{name} 依赖 {dependency} 的能力",
                })
            outcome = run("declare_module", {
                "name": name,
                "function": function,
                "goal_id": goals[goal],
                "rationale": f"{name} 是 MiniTaskFlow 的一个职责单元",
                "trigger": f"当 {function} 需要变更时",
                "gap": "没有它就无法在正确的层次完成该职责",
                "response": f"集中在 {name} 内实现并对外提供稳定接口",
                "implementations": [
                    {"reference_type": "file", "reference_id": source,
                     "observed_meaning": f"{name} 的实现文件"},
                    {"reference_type": "file", "reference_id": test_file,
                     "observed_meaning": f"{name} 的契约测试"},
                ],
                "relations": relations,
            })
            module_ids[name] = outcome["target"]
            print(f"  {name:<32} {outcome['target']}  实现 {len(outcome['data']['implementations'])} 个文件"
                  f"  关系 {len(outcome['data']['relations'])} 条")

        for left, right in SHARED_DATA:
            run("create_relation", {
                "source_type": "module", "source_id": module_ids[left],
                "relation_type": "shares_data_with", "target_type": "module",
                "target_id": module_ids[right],
                "rationale": f"{left} 与 {right} 不互相调用，但共享同一份任务数据/仓储",
            })
        print(f"共享数据关系 {len(SHARED_DATA)} 条")

        # 自检：改 TaskStatus 会影响哪些模块？
        file_row = database.connection.execute(
            "SELECT file_id FROM files WHERE project_id = ? AND current_path = ?",
            (project.project_id, "app/domain/enums.py"),
        ).fetchone()
        candidates = kernel.impact(project.project_id, "file", str(file_row["file_id"]))
        print(f"\n影响面自检（改 app/domain/enums.py）: {len(candidates)} 个候选模块")
        for item in candidates:
            print(f"  {item['score']:.2f}  {item['name']:<32} "
                  f"{','.join(item['relation_types']) or '-'}")
        return 0
    finally:
        database.close()


if __name__ == "__main__":
    raise SystemExit(main())
