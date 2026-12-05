"""为 E1 的 ON 臂副本建立**同一结构**的语义层（3 目标 + 11 模块 + 派生依赖边）。

为什么用脚本而不是让 Agent 自己写：¥3/臂 的预算买不起"先花一轮让它建立语义层"。
所以三个 ON 副本共用这一份脚本，保证起点语义**内容相同**（ID 不同，不影响测量）。

所有权：以 `agent-on`（AI）身份建立，与运行说明里 Agent 使用的 actor 名一致。
这样 Agent 可以直接 `update_module`，不需要先 `change_ownership`——历史上那 5 步过户
是装置造成的纯开销，这里去掉。

用法：

    python TASKS/EXPERIMENT_TOOLKIT/build_e1_semantics.py \
        --database C:\\dsh-lab\\e1\\ws\\index.sqlite3 --project-id P-000001
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from CORE.index import IndexDatabase  # noqa: E402
from CORE.kernel import WorkspaceKernel  # noqa: E402

ACTOR = "agent-on"
ACTOR_KIND = "AI"

GOALS = [
    "让图书馆的藏书、会员与借阅有可持久化的单一事实来源",
    "让每次借还都有统一且可追溯的业务规则",
    "让日常操作与数据搬运都能安全地进出这套借阅数据",
]

#: name, function, goal 序号, 源码, 对应测试
MODULES = [
    ("domain_enums", "定义 MemberTier 与派生 LoanStatus 的取值", 1,
     "app/domain/enums.py", "tests/test_domain_validation.py"),
    ("domain_entities", "定义 Book / Member / Loan / LoanFilter 四个不可变数据载体", 0,
     "app/domain/entities.py", "tests/test_domain_validation.py"),
    ("domain_rules", "全部业务规则的唯一实现处：借阅上限、借期、库存、罚金与校验", 1,
     "app/domain/rules.py", "tests/test_rules.py"),
    ("storage_sqlite", "SQLite 连接、建表与执行原语的薄封装，不含业务规则", 0,
     "app/storage/sqlite.py", "tests/test_catalog_service.py"),
    ("library_repository", "实体与数据行的映射与 CRUD", 0,
     "app/repositories/library_repository.py", "tests/test_catalog_service.py"),
    ("catalog_service", "图书与会员的写入与读取入口", 0,
     "app/services/catalog_service.py", "tests/test_catalog_service.py"),
    ("lending_service", "借书与还书两个写用例", 1,
     "app/services/lending_service.py", "tests/test_lending_flow.py"),
    ("query_service", "只读查询：过滤、排序与截断", 1,
     "app/services/query_service.py", "tests/test_query_service.py"),
    ("loan_statistics", "只读统计口径：在借、逾期、罚金、等级分布与热门书", 1,
     "app/statistics/loan_statistics.py", "tests/test_statistics.py"),
    ("json_io", "JSON 导出与导入，导入复用 service 校验", 2,
     "app/import_export/json_io.py", "tests/test_json_io.py"),
    ("cli", "命令行入口：参数解析、装配与输出渲染", 2,
     "app/cli.py", "tests/test_cli.py"),
]


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="建立 E1 ON 臂的语义层")
    parser.add_argument("--database", required=True)
    parser.add_argument("--project-id", required=True)
    args = parser.parse_args(argv[1:])

    database = IndexDatabase(Path(args.database).expanduser().resolve())
    try:
        project_id = args.project_id
        existing = database.connection.execute(
            "SELECT COUNT(*) FROM semantic_project_objects WHERE project_id = ?",
            (project_id,),
        ).fetchone()[0]
        if existing:
            raise SystemExit(f"{project_id} 已有 {existing} 个语义对象，拒绝重复建立")

        kernel = WorkspaceKernel(database)

        def run(operation: str, parameters: dict) -> dict:
            result = kernel.execute({
                "actor": ACTOR, "actor_kind": ACTOR_KIND, "operation": operation,
                "project_id": project_id, "parameters": parameters,
                "reason": "E1-SETUP: 建立起点语义层（不计入 Agent 的同步完成度）",
            })
            if not result["ok"]:
                raise SystemExit(f"{operation} 失败: {result['error']}")
            return result

        goal_ids = [
            run("create_goal", {"title": title, "description": f"LibFlow 的长期维护目标：{title}"})["target"]
            for title in GOALS
        ]
        specs = []
        for name, function, goal_index, source, test in MODULES:
            specs.append({
                "name": name, "function": function, "goal_id": goal_ids[goal_index],
                "rationale": "长期维护中沉淀下来的职责划分",
                "trigger": f"当 {function} 需要变更时",
                "gap": "没有它就无法在正确的层次完成该职责",
                "response": "保持该模块的职责边界稳定，变更走领域规则",
                "implementations": [
                    {"reference_type": "file", "reference_id": source,
                     "observed_meaning": f"{name} 的实现文件"},
                    {"reference_type": "file", "reference_id": test,
                     "observed_meaning": f"{name} 的契约测试"},
                ],
            })
        declared = run("declare_modules", {"modules": specs})["data"]
        derived = run("derive_module_relations", {})["data"]

        modules = database.connection.execute(
            "SELECT COUNT(*) FROM semantic_project_objects WHERE project_id = ? "
            "AND object_type = 'module'", (project_id,)).fetchone()[0]
        goals = database.connection.execute(
            "SELECT COUNT(*) FROM semantic_project_objects WHERE project_id = ? "
            "AND object_type = 'goal'", (project_id,)).fetchone()[0]
        implementations = database.connection.execute(
            "SELECT COUNT(*) FROM semantic_project_objects WHERE project_id = ? "
            "AND object_type = 'implementation'", (project_id,)).fetchone()[0]
        edges = database.connection.execute(
            "SELECT COUNT(*) FROM semantic_relations sr "
            "JOIN semantic_project_objects o ON o.object_id = sr.source_id "
            "WHERE o.project_id = ? AND sr.relation_type = 'depends_on' AND sr.state = 'active'",
            (project_id,)).fetchone()[0]
        print(f"{project_id}: goals={goals} modules={modules} implementations={implementations} "
              f"depends_on={edges}")
        print(f"  declare_modules: {declared['count']} 个；派生边 新建 {derived['created_count']} "
              f"复用 {derived['reused_count']} 不一致 {derived['stale_count']}")
        return 0
    finally:
        database.close()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
