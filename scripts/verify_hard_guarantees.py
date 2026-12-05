"""Strict local verification for module uniqueness, closed loop and hard policy."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from CORE.agent_bridge import AgentBridgeService
from CORE.context import ContextEngine
from CORE.experiments import AgentToolbox, Debugger, ToolboxConfig
from CORE.experiments.tools import WORKSPACE_TOOLS
from CORE.gateway import ContextGateway
from CORE.index import IndexDatabase, IndexService
from CORE.kernel import WorkspaceKernel
from CORE.kernel.module_workflow import ModuleWorkflowService
from CORE.semantic import SemanticService


def check(name: str, condition: bool, detail: object = "") -> None:
    if not condition:
        raise AssertionError(f"{name}: {detail}")
    print(f"[PASS] {name}")


def module_snapshot(db: IndexDatabase, module_id: str) -> dict[str, object]:
    row = dict(db.connection.execute(
        "SELECT module_id, name, function, primary_goal_id, state, updated_at "
        "FROM semantic_modules WHERE module_id = ?",
        (module_id,),
    ).fetchone())
    implementations = {
        str(item[0]) for item in db.connection.execute(
            "SELECT si.implementation_id FROM semantic_relations sr "
            "JOIN semantic_implementations si ON si.implementation_id = sr.target_id "
            "WHERE sr.source_type = 'module' AND sr.source_id = ? "
            "AND sr.relation_type = 'realized_by' AND sr.state = 'active'",
            (module_id,),
        ).fetchall()
    }
    return {"module": row, "implementations": implementations}


def main() -> int:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        project_root = root / "project"
        project_root.mkdir()
        (project_root / "a.py").write_text("def run():\n    return 1\n", encoding="utf-8")
        (project_root / "b.py").write_text(
            "from a import run\n\ndef helper():\n    return run()\n", encoding="utf-8"
        )
        database = IndexDatabase(root / "index.sqlite3")
        try:
            index = IndexService(database)
            project = index.register_project("hard-guarantee-project", project_root)
            index.scan_project(project.project_id)
            index.index_code(project.project_id)
            semantic = SemanticService(database)
            goal = semantic.create_goal(
                "Goal", "verify hard guarantees", provenance="AI", created_by="verifier",
                project_id=project.project_id,
            )
            module = semantic.create_module(
                "Existing Module", "existing meaning", goal.object_id,
                "existing rationale", "trigger", "gap", "response",
                provenance="AI", created_by="verifier", project_id=project.project_id,
            )
            files = {item.current_path: item for item in index.list_files(project.project_id)}
            implementation = semantic.create_implementation(
                "file", files["a.py"].file_id, "existing implementation",
                project_id=project.project_id, created_by="verifier",
            )
            semantic.relate(
                "module", module.object_id, "realized_by", "implementation",
                implementation.object_id, "existing binding", "trigger", "gap", "response",
                provenance="AI", created_by="verifier",
            )
            before = module_snapshot(database, module.object_id)
            kernel = WorkspaceKernel(database)

            materialized = kernel.materialize_module_proposals(
                project.project_id,
                actor="AutoArchitect",
                reason="strict verification",
                path_prefixes=["a.py", "b.py"],
                max_files_per_module=4,
                max_lines_per_module=2000,
            )
            after = module_snapshot(database, module.object_id)
            check("已有模块内容完全不变", before == after, {"before": before, "after": after})
            check(
                "不会生成与已有模块共享实现文件的模块",
                materialized["declared_count"] == 0 and materialized["skipped_existing_count"] >= 1,
                materialized,
            )

            gateway = ContextGateway(index)
            workflow = ModuleWorkflowService(
                database, index=index, semantic=semantic,
                gateway=gateway, context=ContextEngine(gateway, semantic=semantic),
            )
            task = workflow.start_task(
                project.project_id, module.object_id, "verifier",
                "完全无关的任务文本，仍然必须由模块实现文件作为种子", max_items=4,
            )
            context_paths = {item.get("path") for item in task["context"]["items"]}
            check("模块上下文由显式实现文件播种", "a.py" in context_paths, context_paths)

            before_hash = task["baseline"][0]["hash"]
            (project_root / "a.py").write_text("def run():\n    return 2\n", encoding="utf-8")
            recorded = kernel.execute({
                "actor": "verifier", "actor_kind": "AI",
                "operation": "record_file_change", "project_id": project.project_id,
                "reason": "scripted agent changed a.py", "parameters": {"path": "a.py"},
            })
            check("脚本化 Agent 改动已登记", recorded["ok"], recorded)
            workflow.record_evidence(
                task["task_id"], "file_changed", file_path="a.py",
                before_hash=before_hash, after_hash="changed", test_result="passed",
                payload={"agent": "scripted-verifier"},
            )
            checkpoint = workflow.complete_task(task["task_id"], "verifier", "verification evidence")
            check("代码变化但语义未变化会标记 Semantic Drift", checkpoint["drift_detected"], checkpoint)
            check("漂移检查点状态为 review_required", checkpoint["status"] == "review_required", checkpoint)
            decision = workflow.decide_checkpoint(
                checkpoint["checkpoint_id"], "verifier", "accepted", "intent confirmed"
            )
            check("Checkpoint 可人工确认", decision["decision"] == "accepted", decision)

            bridge = AgentBridgeService(database)
            session = bridge.start_session("policy-agent", project.project_id, "workspace_only")
            try:
                bridge.tool(session["session_id"], "read_file", {"path": "a.py"})
                policy_blocked = False
            except PermissionError:
                policy_blocked = True
            check("workspace_only 硬拒绝直接文件动作", policy_blocked)

            first_session = bridge.start_session("first-agent", project.project_id, "workspace_first")
            try:
                bridge.tool(first_session["session_id"], "read_file", {"path": "a.py"})
                fallback_without_flag = False
            except PermissionError:
                fallback_without_flag = True
            check("workspace_first 无 fallback 标志时硬拒绝", fallback_without_flag)

            toolbox = AgentToolbox(
                ToolboxConfig(
                    work_root=project_root, workspace_enabled=True,
                    policy_mode="workspace_only", run_id="verify-policy",
                ),
                Debugger("verify-policy"), index=index, semantic=semantic,
            )
            check("workspace_only 工具箱只暴露 Workspace 工具", set(toolbox.available_tools()) == set(WORKSPACE_TOOLS), toolbox.available_tools())
            direct = toolbox.call("read_file", {"path": "a.py"})
            check("workspace_only 工具箱硬拒绝 read_file", not direct.ok and "workspace_only" in direct.error, direct.as_dict())

            print("\n[HARD GUARANTEES] all checks passed")
            return 0
        finally:
            database.close()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"[FAIL] {type(error).__name__}: {error}")
        raise SystemExit(1)
