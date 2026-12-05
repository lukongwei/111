"""为 P-000010 AI Workspace 幂等写入语义链。

只通过 SemanticService 写入，不直接手写语义表，不修改项目源码。
"""

from __future__ import annotations

from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from CORE.common.config import load_config
from CORE.index import IndexDatabase, IndexService
from CORE.semantic import SemanticService


PROBLEM_TITLE = "本地多 Agent 协作中的可控工程上下文问题"
PROBLEM_DEFINITION = (
    "在本地多项目、多 Agent 环境中，如何在不暴露任意文件系统和敏感信息的前提下，"
    "为任务获取确定、可审计、最小必要的工程上下文，并让工程语义可追溯。"
)
PROBLEM_FORMALIZATION = (
    "给定任务 T、项目 P 与候选工程事实集合 F，选择最小子集 C  F，"
    "使得 C 足以支持任务 T，同时满足预算 B 且不越过 Gateway 访问边界。"
)
PROBLEM_CONSTRAINTS = (
    "不得绕过 Gateway；不得默认读取敏感文件；不得篡改语义历史；"
    "Problem 只能由 Human 定义；Context 必须受 Token 与读取预算约束。"
)

GOALS = (
    ("建立确定性的工程事实索引", "管理项目、文件、目录、Hash、Symbol 与工程关系，回答工程事实是什么。"),
    ("通过 Gateway 控制 Agent 访问边界", "对 Agent 请求做校验、项目隔离、敏感路径保护、预算控制和审计。"),
    ("为任务选择最小必要 Context", "从工程事实中搜索、扩展、排序并组装足够且不超预算的 Context Package。"),
    ("让工程语义可追溯可解释", "用 Problem / Goal / Module / Implementation / Tag / Annotation 承载工程意义与历史。"),
    ("通过 GUI 与 Agent API 观察和使用 Workspace", "让人和 Agent 都能查看项目、语义、上下文和系统状态。"),
    ("用真实项目验收端到端链路", "用真实小型项目验证 Index  Gateway  Context  Semantic 的完整工作流。"),
)

MODULES = (
    {
        "name": "Index Layer",
        "goal": "建立确定性的工程事实索引",
        "function": "维护 Project、File、Symbol、Relation、Hash、FTS 与 Tombstone 的确定性索引。",
        "rationale": "Agent 需要先知道工程里有什么，才能谈上下文和语义。",
        "trigger": "项目注册、扫描、代码索引或文件变化时。",
        "gap": "没有索引时，Agent 只能盲目访问文件系统或依赖猜测。",
        "response": "建立可重复、可审计的本地工程事实索引。",
        "files": ("CORE/index/database.py", "CORE/index/service.py", "CORE/index/search.py", "CORE/index/relations.py", "CORE/index/symbols.py"),
        "tags": ("核心", "索引", "事实"),
        "annotation": "Index 是 Workspace 的事实底座，负责把项目文件、代码结构和关系变成稳定、可查询的工程事实。",
    },
    {
        "name": "Gateway Layer",
        "goal": "通过 Gateway 控制 Agent 访问边界",
        "function": "验证请求、检查项目归属、保护敏感路径、执行预算并记录审计。",
        "rationale": "Agent 不应该拥有任意本地文件访问能力，所有访问必须经过受控入口。",
        "trigger": "Agent 发起 search、read、relate、history 或 status 请求时。",
        "gap": "没有边界时，Agent 可能读取密钥、越权跨项目或耗尽读取预算。",
        "response": "用统一 Gateway 提供最小权限、可审计的 Context 访问。",
        "files": ("CORE/gateway/service.py",),
        "tags": ("核心", "边界", "安全", "审计"),
        "annotation": "Gateway 是 Workspace 的访问边界，所有 Agent 读取都必须经过身份标签、项目归属、敏感路径和预算检查。",
    },
    {
        "name": "Context Engine",
        "goal": "为任务选择最小必要 Context",
        "function": "执行搜索、关系扩展、语义扩展、去重排序、预算读取并生成 Context Package。",
        "rationale": "LLM 需要的是最小必要上下文，而不是整个项目。",
        "trigger": "给定任务需要准备 Agent 或 LLM 上下文时。",
        "gap": "没有选择逻辑时，上下文要么不足，要么过大且充满无关信息。",
        "response": "用确定性公式选择 score 高、reason 清晰、token 受控的 Context。",
        "files": ("CORE/context/engine.py", "CORE/protocol/models.py"),
        "tags": ("核心", "上下文", "选择", "评分"),
        "annotation": "Context Engine 把任务转成候选集合，再通过关系与语义扩展和预算裁剪得到 Context Package。",
    },
    {
        "name": "Semantic Layer",
        "goal": "让工程语义可追溯可解释",
        "function": "管理 Problem、Goal、Module、Implementation、Tag、Annotation、Relation 与 Semantic History。",
        "rationale": "工程事实本身不解释为什么存在，语义层负责组织意义并保留来源。",
        "trigger": "需要解释模块为什么存在、目标由谁实现、注释和标签如何变化时。",
        "gap": "没有语义层时，人和 Agent 只能看到文件与符号，无法追溯工程意义。",
        "response": "建立带 provenance、rationale、actor 和 timestamp 的可追溯语义图。",
        "files": ("CORE/semantic/service.py", "CORE/semantic/models.py", "CORE/index/database.py"),
        "tags": ("核心", "语义", "可追溯", "历史"),
        "annotation": "Semantic Layer 让事实变成可追溯的工程意义，且不污染用户项目源码。",
    },
    {
        "name": "Workspace Console",
        "goal": "通过 GUI 与 Agent API 观察和使用 Workspace",
        "function": "提供简体中文 GUI 页面、Console API、上下文构建和原始 Context Package 展示。",
        "rationale": "人需要观察、操作和验证 Workspace，而不是只能面对数据库和命令。",
        "trigger": "用户需要注册项目、查看文件、浏览语义或构建上下文时。",
        "gap": "没有 GUI 时，系统难以被人类理解和验收。",
        "response": "提供统一中文控制台，让人直接观察整条链路。",
        "files": ("DASHBOARD/backend/console.py", "DASHBOARD/backend/server.py", "DASHBOARD/frontend/index.html", "DASHBOARD/frontend/app.js", "DASHBOARD/frontend/styles.css"),
        "tags": ("GUI", "中文", "观察", "控制台"),
        "annotation": "Workspace Console 是人类的观察和操作入口，只通过 Console API 访问后端能力。",
    },
    {
        "name": "Agent API",
        "goal": "通过 GUI 与 Agent API 观察和使用 Workspace",
        "function": "提供 /api/agent/capabilities、/api/agent/context、/api/agent/request 三个本地 HTTP 接口。",
        "rationale": "Codex、GPT 或其他 Agent 需要受控方式获取 Context，而不是直接读文件。",
        "trigger": "外部 Agent 准备上下文或执行受控 Gateway 请求时。",
        "gap": "没有 Agent API 时，外部 Agent 无法安全接入 Workspace 能力。",
        "response": "通过 HTTP JSON 协议暴露 Context 准备和受控查询能力。",
        "files": ("CORE/adapter/service.py", "DASHBOARD/backend/console.py", "DASHBOARD/backend/server.py"),
        "tags": ("Agent", "接口", "协作", "Context"),
        "annotation": "Agent API 是 Workspace 与外部 Agent 的受控桥接层，不直接暴露 SQLite 或文件系统。",
    },
    {
        "name": "Acceptance Bootstrap",
        "goal": "用真实项目验收端到端链路",
        "function": "注册、扫描、索引和播种真实项目，验证 Index、Context、Semantic 与 GUI 的完整链路。",
        "rationale": "只有真实项目跑通，系统能力才算被验证。",
        "trigger": "首次演示、回归测试或数据库重建时。",
        "gap": "没有真实验收时，功能容易停留在文档和单元测试层面。",
        "response": "用 interest_tracker 和自动化测试覆盖完整工作流。",
        "files": ("scripts/bootstrap_interest_tracker.py", "scripts/register_local_projects.py", "tests/test_interest_tracker_acceptance.py", "tests/test_semantic_platform.py"),
        "tags": ("验收", "真实项目", "测试", "引导"),
        "annotation": "Acceptance Bootstrap 用真实项目证明工程事实、语义和 Context 能端到端工作。",
    },
)

ANNOTATION_REASON = {
    "trigger": "需要解释该模块在 Workspace 中的职责与存在理由时。",
    "gap": "缺少语义时，模块职责、实现文件和目标关系不可追溯。",
    "response": "通过语义层记录模块职责、目标、实现、标签和注释。",
}


def _nowish() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _find_object(semantic: SemanticService, object_type: str, column: str, value: str, project_id: str):
    for row in semantic.list_objects(object_type, limit=500, project_id=project_id):
        if str(row.get(column)) == str(value):
            return row
    return None


def _file_id(database: IndexDatabase, project_id: str, path: str) -> str:
    row = database.connection.execute(
        "SELECT file_id FROM files WHERE project_id = ? AND current_path = ? AND status = 'active'",
        (project_id, path),
    ).fetchone()
    if row is None:
        raise KeyError(f"文件中不存在或未索引: {path}")
    return str(row["file_id"])


def _active_relation(semantic: SemanticService, source_type: str, source_id: str, relation_type: str, target_type: str, target_id: str) -> bool:
    for relation in semantic.relations_for(source_type, source_id):
        if (relation.relation_type == relation_type and relation.target_type == target_type
                and relation.target_id == target_id and relation.state == "active"):
            return True
    return False


def _find_implementation(semantic: SemanticService, project_id: str, file_id: str, observed_meaning: str):
    for row in semantic.list_objects("implementation", limit=500, project_id=project_id):
        if (row.get("reference_type") == "file" and str(row.get("reference_id")) == file_id
                and str(row.get("observed_meaning")) == observed_meaning):
            return row
    return None


def seed(database: IndexDatabase, project_id: str) -> dict[str, int]:
    semantic = SemanticService(database)
    created = {"problems": 0, "goals": 0, "modules": 0, "implementations": 0,
               "relations": 0, "tags": 0, "annotations": 0}
    reused = {key: 0 for key in created}

    problem = _find_object(semantic, "problem", "title", PROBLEM_TITLE, project_id)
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

    goal_ids: dict[str, str] = {}
    for title, description in GOALS:
        goal = _find_object(semantic, "goal", "title", title, project_id)
        if goal is None:
            obj = semantic.create_goal(title, description, provenance="AI", created_by="AI", project_id=project_id)
            goal = {"goal_id": obj.object_id, **obj.data}
            created["goals"] += 1
        else:
            reused["goals"] += 1
        goal_id = str(goal["goal_id"])
        goal_ids[title] = goal_id
        semantic.link_project(project_id, "goal", goal_id)
        if not _active_relation(semantic, "problem", problem_id, "derives", "goal", goal_id):
            semantic.relate(
                "problem", problem_id, "derives", "goal", goal_id,
                f"工程问题需要目标{title}来组织解决方向。",
                "问题提出后。", "缺少工程目标。", f"建立目标{title}。",
                provenance="AI", created_by="AI",
            )
            created["relations"] += 1
        else:
            reused["relations"] += 1

    for spec in MODULES:
        goal_id = goal_ids[spec["goal"]]
        module = _find_object(semantic, "module", "name", spec["name"], project_id)
        if module is None:
            obj = semantic.create_module(
                spec["name"], spec["function"], goal_id, spec["rationale"],
                spec["trigger"], spec["gap"], spec["response"],
                provenance="AI", created_by="AI", project_id=project_id,
            )
            module = {"module_id": obj.object_id, **obj.data}
            created["modules"] += 1
        else:
            reused["modules"] += 1
        module_id = str(module["module_id"])
        semantic.link_project(project_id, "module", module_id)
        if not _active_relation(semantic, "module", module_id, "implements", "goal", goal_id):
            semantic.relate(
                "module", module_id, "implements", "goal", goal_id,
                spec["rationale"], spec["trigger"], spec["gap"], spec["response"],
                provenance="AI", created_by="AI",
            )
            created["relations"] += 1
        else:
            reused["relations"] += 1

        for path in spec["files"]:
            file_id = _file_id(database, project_id, path)
            observed = f"{spec['name']} 的实现文件：{path}"
            implementation = _find_implementation(semantic, project_id, file_id, observed)
            if implementation is None:
                obj = semantic.create_implementation(
                    "file", file_id, observed, project_id=project_id, created_by="System",
                )
                implementation = {"implementation_id": obj.object_id, **obj.data}
                created["implementations"] += 1
            else:
                reused["implementations"] += 1
            implementation_id = str(implementation["implementation_id"])
            if not _active_relation(semantic, "module", module_id, "realized_by", "implementation", implementation_id):
                semantic.relate(
                    "module", module_id, "realized_by", "implementation", implementation_id,
                    f"{path} 是 {spec['name']} 的实现事实。",
                    "需要把语义落实到具体文件。", "语义与文件之间缺少可追溯关系。",
                    f"登记 {path} 为 {spec['name']} 的实现。",
                    provenance="System", created_by="System",
                )
                created["relations"] += 1
            else:
                reused["relations"] += 1

        active_tags = {row["tag"] for row in semantic.tags_for("module", module_id)}
        for tag in spec["tags"]:
            if tag not in active_tags:
                semantic.add_tag(
                    "module", module_id, tag, f"{tag} 是 {spec['name']} 的语义标签。",
                    provenance="AI", actor="AI",
                )
                created["tags"] += 1
            else:
                reused["tags"] += 1

        annotations = semantic.annotations_for("module", module_id)
        if not any(row.get("meaning") == spec["annotation"] and row.get("state") == "active" for row in annotations):
            semantic.annotate(
                "module", module_id, spec["annotation"],
                engineering_problem=PROBLEM_DEFINITION,
                engineering_goal=spec["goal"],
                mathematical_problem="选择最小必要 Context 且满足预算约束。",
                origin_type="Manual", trigger=ANNOTATION_REASON["trigger"],
                gap=ANNOTATION_REASON["gap"], response=ANNOTATION_REASON["response"],
                provenance="AI", created_by="AI",
            )
            created["annotations"] += 1
        else:
            reused["annotations"] += 1

    return {**{f"created_{k}": v for k, v in created.items()}, **{f"reused_{k}": v for k, v in reused.items()}}


def main(argv: list[str] | None = None) -> int:
    import argparse
    parser = argparse.ArgumentParser(description="为 P-000010 AI Workspace 写入语义")
    parser.add_argument("--workspace", default=str(REPO_ROOT))
    args = parser.parse_args(argv)
    workspace = Path(args.workspace).resolve()
    db_path = load_config(workspace).index_database
    with IndexDatabase(db_path) as database:
        index = IndexService(database)
        project = index.register_project("AI Workspace", workspace)
        index.scan_project(project.project_id)
        index.index_code(project.project_id)
        result = seed(database, project.project_id)
        print(f"P-000010 语义写入完成: project_id={project.project_id}")
        for key in sorted(result):
            print(f"  {key}={result[key]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
