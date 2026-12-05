"""Experiment Runner 端到端测试：A/B 条件、沙箱隔离、Run 记录与复现信息。"""

from __future__ import annotations

from pathlib import Path
import json
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from CORE.experiments import (  # noqa: E402
    Condition,
    ExperimentCache,
    ExperimentService,
    ExperimentStatus,
    WorkspaceSetting,
)
from CORE.experiments.analyzer import verify_controlled_variables  # noqa: E402
from CORE.experiments.runner import ExperimentRunner  # noqa: E402

from tests._experiment_fixtures import (  # noqa: E402
    DEFECTIVE_SOURCE,
    FIXED_SOURCE,
    TEST_COMMAND,
    build_target_project,
    reference_plan,
    task_prompt,
)


class ExperimentRunnerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.target = build_target_project(self.root / "target")
        self.index_database = self.root / "index.sqlite3"
        self.service = ExperimentService(
            cache_path=self.root / "experiments.sqlite3",
            workspace_root=self.root,
            index_database_path=self.index_database,
            sandbox_root=self.root / "PROJECTS" / "_experiment_sandbox",
        )
        self.experiment = self.service.create_experiment({
            "experiment_id": "EXP-RUN",
            "name": "runner",
            "repository": "target",
            "model": "reference-replay-agent",
            "model_parameters": {"temperature": 0, "input_price_per_mtok": 1.0,
                                 "output_price_per_mtok": 2.0},
            "repeat_count": 2,
            "seed": 7,
        })
        self.task = self.service.create_task("EXP-RUN", {
            "task_id": "T-1",
            "title": "修复 clamp",
            "prompt": task_prompt(),
            "acceptance_criteria": "python -m unittest discover -s tests 通过",
            "reference_plan": reference_plan(),
        })

    def tearDown(self) -> None:
        self.temp.cleanup()

    # ------------------------------------------------------------------
    def test_both_conditions_produce_paired_runs(self) -> None:
        summary = self.service.run_experiment("EXP-RUN", {
            "workspace_mode": "both", "debug_mode": "on", "repeat_count": 2,
        })
        self.assertEqual(summary["run_count"], 4)
        self.assertEqual(summary["executor"], "reference-replay-agent")

        runs = self.service.list_runs("EXP-RUN")
        baseline = [run for run in runs if run["condition"] == Condition.BASELINE.value]
        workspace = [run for run in runs if run["condition"] == Condition.WORKSPACE.value]
        self.assertEqual(len(baseline), 2)
        self.assertEqual(len(workspace), 2)
        for run in runs:
            self.assertTrue(run["success"], run["failure_reason"])
            self.assertEqual(run["task_id"], "T-1")
            self.assertEqual(run["test_result"], "passed")
            self.assertEqual(run["changed_files"], ["src/app.py"])
            self.assertEqual(run["prompt_hash"], self.task["prompt_hash"])
            self.assertGreater(run["trace_event_count"], 0)
            self.assertEqual(run["attempt"] in (1, 2), True)

        # Baseline 只能探索；Workspace 使用 Context API，并从中解析出修改路径。
        baseline_trace = self.service.trace(baseline[0]["run_id"])["events"]
        workspace_trace = self.service.trace(workspace[0]["run_id"])["events"]
        baseline_types = [event["event_type"] for event in baseline_trace]
        workspace_types = [event["event_type"] for event in workspace_trace]
        self.assertNotIn("ContextRequested", baseline_types)
        self.assertIn("ContextRequested", workspace_types)
        self.assertIn("ContextReturned", workspace_types)
        self.assertIn("FileRead", baseline_types)
        self.assertIn("TestStarted", workspace_types)

        # Workspace 条件的工具列表包含 Workspace 专属工具，Baseline 不包含。
        self.assertIn("workspace_context", workspace[0]["workspace_config"]["tools"])
        self.assertNotIn("workspace_context", baseline[0]["workspace_config"]["tools"])
        self.assertTrue(workspace[0]["workspace_config"]["workspace_enabled"])
        self.assertFalse(baseline[0]["workspace_config"]["workspace_enabled"])

        # 成本代理按配置单价计算。
        self.assertGreater(workspace[0]["cost"], 0)

        # 受控变量校验通过。
        with ExperimentCache(self.root / "experiments.sqlite3") as cache, cache.reader() as reader:
            report = verify_controlled_variables(reader, "EXP-RUN")
        self.assertTrue(report["verified"], report["checks"])

    def test_source_repository_is_never_modified(self) -> None:
        self.service.run_experiment("EXP-RUN", {
            "workspace_mode": "both", "debug_mode": "on", "repeat_count": 1,
        })
        self.assertEqual(
            (self.target / "src" / "app.py").read_text(encoding="utf-8"), DEFECTIVE_SOURCE
        )
        pristine = (self.root / "PROJECTS" / "_experiment_sandbox" / "EXP-RUN" / "T-1" / "pristine")
        self.assertEqual((pristine / "src" / "app.py").read_text(encoding="utf-8"), DEFECTIVE_SOURCE)
        work = (self.root / "PROJECTS" / "_experiment_sandbox" / "EXP-RUN" / "T-1" / "work")
        self.assertEqual((work / "src" / "app.py").read_text(encoding="utf-8"), FIXED_SOURCE)

    def test_workspace_off_runs_baseline_only(self) -> None:
        summary = self.service.run_experiment("EXP-RUN", {
            "workspace_mode": "off", "debug_mode": "on", "repeat_count": 1,
        })
        self.assertEqual(summary["run_count"], 1)
        self.assertEqual(summary["conditions"], [Condition.BASELINE.value])
        runs = self.service.list_runs("EXP-RUN")
        self.assertEqual(runs[0]["condition"], Condition.BASELINE.value)

    def test_workspace_on_runs_workspace_only(self) -> None:
        summary = self.service.run_experiment("EXP-RUN", {
            "workspace_mode": "on", "debug_mode": "on", "repeat_count": 1,
        })
        self.assertEqual(summary["run_count"], 1)
        runs = self.service.list_runs("EXP-RUN")
        self.assertEqual(runs[0]["condition"], Condition.WORKSPACE.value)
        self.assertTrue(runs[0]["success"])

    def test_debug_off_keeps_workspace_working_without_trace(self) -> None:
        """验收 18：关闭 Debug Mode 后 Workspace 仍然正常运行。"""

        summary = self.service.run_experiment("EXP-RUN", {
            "workspace_mode": "on", "debug_mode": "off", "repeat_count": 1,
        })
        self.assertEqual(summary["run_count"], 1)
        run = self.service.list_runs("EXP-RUN")[0]
        self.assertTrue(run["success"], run["failure_reason"])
        self.assertEqual(run["test_result"], "passed")
        self.assertEqual(run["trace_event_count"], 0)
        self.assertFalse(run["debug_config"]["enabled"])
        self.assertEqual(run["tool_calls"], 3)
        self.assertEqual(self.service.trace(run["run_id"])["events"], [])
        # Debug 关闭不影响正式工程状态：Workspace 索引仍然正常。
        detail = self.service.get_experiment("EXP-RUN")
        self.assertEqual(detail["counts"]["runs"], 1)

    def test_analyzer_pairs_both_conditions(self) -> None:
        self.service.run_experiment("EXP-RUN", {
            "workspace_mode": "both", "debug_mode": "on", "repeat_count": 2,
        })
        analysis = self.service.latest_analysis("EXP-RUN")
        self.assertIsNotNone(analysis)
        self.assertEqual(analysis["pair_count"], 2)
        self.assertEqual(analysis["paired_task_count"], 1)
        self.assertEqual(analysis["run_count"], 4)
        metrics = analysis["layer1"]["metrics"]
        self.assertEqual(metrics["success_rate"]["delta"], 0.0)
        # 参考夹具在 Workspace 条件下工具调用更少（Context 替代探索式读取）。
        self.assertLess(metrics["tool_calls"]["delta"], 0.0)
        self.assertNotEqual(metrics["total_tokens"]["delta"], 0.0)
        self.assertIsNotNone(metrics["total_tokens"]["lower_ci"])
        self.assertTrue(analysis["trace_fingerprint"])
        self.assertIn(analysis["verdict"], {
            "cost_reduction", "no_significant_change", "cost_regression",
            "efficiency_gain_with_success_regression",
        })

    def test_commit_mismatch_is_rejected(self) -> None:
        self.service.create_experiment({
            "experiment_id": "EXP-PINNED",
            "name": "pinned",
            "repository": "target",
            "git_commit": "0000000000000000000000000000000000000000",
        })
        self.service.create_task("EXP-PINNED", {
            "task_id": "T-1", "title": "t", "prompt": task_prompt(),
            "reference_plan": reference_plan(),
        })
        with patch.object(ExperimentRunner, "resolve_commit", return_value="abc123"):
            with self.assertRaises(ValueError) as context:
                self.service.run_experiment("EXP-PINNED", {"workspace_mode": "off"})
        self.assertIn("不一致", str(context.exception))

    def test_experiment_status_transitions(self) -> None:
        detail = self.service.get_experiment("EXP-RUN")
        self.assertEqual(detail["status"], ExperimentStatus.DRAFT.value)
        self.service.run_experiment("EXP-RUN", {"workspace_mode": "off", "repeat_count": 1})
        detail = self.service.get_experiment("EXP-RUN")
        self.assertEqual(detail["status"], ExperimentStatus.COMPLETED.value)

    def test_subprocess_agent_reports_its_own_trace(self) -> None:
        worker = self.root / "agent_worker.py"
        worker.write_text(
            "import json, os, pathlib\n"
            "task = json.loads(pathlib.Path(os.environ['EXPERIMENT_TASK_FILE']).read_text(encoding='utf-8'))\n"
            "result = {\n"
            "  'success': True, 'test_result': 'passed', 'steps': 1, 'tool_calls': 1,\n"
            "  'input_tokens': 10, 'output_tokens': 5,\n"
            "  'final_message': 'workspace_enabled=' + str(task['workspace_enabled']),\n"
            "  'trace': [{'event_type': 'RunStarted', 'source': 'agent',\n"
            "             'payload': {'condition': task['condition']}}],\n"
            "}\n"
            "pathlib.Path(os.environ['EXPERIMENT_RESULT_FILE']).write_text(\n"
            "    json.dumps(result), encoding='utf-8')\n",
            encoding="utf-8",
        )
        summary = self.service.run_experiment("EXP-RUN", {
            "workspace_mode": "off", "debug_mode": "on", "repeat_count": 1,
            "agent_command": [sys.executable, str(worker)],
        })
        self.assertEqual(summary["executor"], "subprocess-agent")
        run = self.service.list_runs("EXP-RUN")[0]
        self.assertTrue(run["success"])
        self.assertEqual(run["total_tokens"], 15)
        self.assertIn("workspace_enabled=False", run["final_message"])
        events = self.service.trace(run["run_id"])["events"]
        types = [event["event_type"] for event in events]
        self.assertIn("CommandIssued", types)
        self.assertIn("RunStarted", types)
        agent_event = next(event for event in events if event["source"] == "agent")
        self.assertEqual(agent_event["payload"]["condition"], "baseline")

    def test_reference_agent_fails_when_workspace_context_is_empty(self) -> None:
        """Workspace 返回空上下文时，依赖它的步骤必须失败，而不是假装成功。"""

        self.service.create_experiment({
            "experiment_id": "EXP-EMPTY",
            "name": "empty-context",
            "repository": "target",
        })
        self.service.create_task("EXP-EMPTY", {
            "task_id": "T-1",
            "title": "empty",
            "prompt": task_prompt(),
            "reference_plan": {
                "success_criteria": {"require_test_pass": True},
                "steps": [
                    {"tool": "workspace_context", "when": "workspace",
                     "args": {"task": "zzzz-term-that-cannot-match", "max_items": 2}},
                    {"tool": "write_file", "when": "workspace",
                     "args": {"path": "$context_path_containing:src/app.py",
                              "content": FIXED_SOURCE}},
                    {"tool": "run_tests", "args": {"command": TEST_COMMAND}},
                ],
            },
        })
        self.service.run_experiment("EXP-EMPTY", {
            "workspace_mode": "on", "debug_mode": "on", "repeat_count": 1,
        })
        run = self.service.list_runs("EXP-EMPTY")[0]
        self.assertFalse(run["success"])
        self.assertIn("不能为空", run["failure_reason"])

    def test_repeat_count_and_seed_are_recorded(self) -> None:
        self.service.run_experiment("EXP-RUN", {
            "workspace_mode": "both", "debug_mode": "on", "repeat_count": 2, "seed": 100,
        })
        runs = self.service.list_runs("EXP-RUN")
        self.assertEqual(sorted({run["attempt"] for run in runs}), [1, 2])
        self.assertEqual(sorted({run["seed"] for run in runs}), [100, 101])

    def test_task_detail_and_export(self) -> None:
        self.service.run_experiment("EXP-RUN", {
            "workspace_mode": "both", "debug_mode": "on", "repeat_count": 1,
        })
        detail = self.service.task_detail("EXP-RUN", "T-1")
        self.assertEqual(detail["task"]["prompt"], task_prompt())
        self.assertEqual(len(detail["runs"]), 2)
        self.assertEqual(len(detail["prompt_hashes"]), 1)
        exported = self.service.export_experiment("EXP-RUN")
        self.assertEqual(len(exported["runs"]), 2)
        self.assertTrue(exported["trace_events"])
        json.dumps(exported)

    def test_deleting_experiment_removes_runs_and_traces(self) -> None:
        self.service.run_experiment("EXP-RUN", {
            "workspace_mode": "both", "debug_mode": "on", "repeat_count": 1,
        })
        removed = self.service.delete_experiment("EXP-RUN")
        self.assertEqual(removed["deleted"]["runs"], 2)
        self.assertGreater(removed["deleted"]["trace_events"], 0)
        self.assertEqual(self.service.list_experiments(), [])
        with ExperimentCache(self.root / "experiments.sqlite3") as cache, cache.reader() as reader:
            self.assertEqual(reader.experiments(), [])


class WorkspaceSettingTests(unittest.TestCase):
    def test_default_configuration_is_both_with_debug_on(self) -> None:
        from CORE.experiments.runner import RunConfiguration

        configuration = RunConfiguration()
        self.assertEqual(configuration.workspace_setting, WorkspaceSetting.BOTH)
        self.assertEqual(len(configuration.workspace_setting.conditions), 2)
        self.assertTrue(configuration.debug_setting.enabled)


if __name__ == "__main__":
    unittest.main()
