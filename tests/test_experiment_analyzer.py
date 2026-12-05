"""Analyzer 测试：配对、Bootstrap 置信区间、结论判定与只读边界。"""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from CORE.experiments import (
    AgentRun,
    Analyzer,
    AnalyzerConfig,
    Condition,
    EventType,
    Experiment,
    ExperimentCache,
    TaskCard,
    TraceEvent,
    Verdict,
)
from CORE.experiments.analyzer import (
    bootstrap_pair_difference,
    bootstrap_ratio_of_sums,
    descriptive,
    percentile,
    verify_controlled_variables,
)
from CORE.experiments.models import new_id, utc_now


class StatisticsTests(unittest.TestCase):
    def test_percentile_linear_interpolation(self) -> None:
        self.assertEqual(percentile([1.0], 0.5), 1.0)
        self.assertEqual(percentile([1.0, 2.0, 3.0], 0.5), 2.0)
        self.assertEqual(percentile([0.0, 10.0], 0.25), 2.5)
        self.assertEqual(percentile([0.0, 10.0], 1.0), 10.0)

    def test_descriptive_reports_mean_median_stdev_variance_distribution(self) -> None:
        stats = descriptive([1, 2, 3, 4])
        self.assertEqual(stats["n"], 4)
        self.assertEqual(stats["mean"], 2.5)
        self.assertEqual(stats["median"], 2.5)
        self.assertEqual(stats["variance"], 1.25)
        self.assertAlmostEqual(stats["stdev"], 1.118034, places=5)
        self.assertEqual(stats["distribution"], [1.0, 2.0, 3.0, 4.0])
        self.assertEqual(stats["min"], 1.0)
        self.assertEqual(stats["max"], 4.0)

    def test_descriptive_handles_empty_sample(self) -> None:
        stats = descriptive([])
        self.assertEqual(stats["n"], 0)
        self.assertIsNone(stats["mean"])

    def test_paired_bootstrap_delta_and_relative_change(self) -> None:
        baseline = [100.0, 200.0, 300.0]
        workspace = [80.0, 160.0, 240.0]
        result = bootstrap_pair_difference(
            baseline, workspace, resamples=2000, confidence=0.95, seed=1,
        )
        # 配对差值 -20 / -40 / -60，均值 -40；Baseline 均值 200。
        self.assertEqual(result["delta"], -40.0)
        self.assertAlmostEqual(result["relative_change"], -0.2, places=6)
        self.assertEqual(result["effect"], result["relative_change"])
        self.assertLessEqual(result["lower_ci"], result["delta"])
        self.assertGreaterEqual(result["upper_ci"], result["delta"])
        self.assertTrue(result["significant_decrease"])
        self.assertFalse(result["ci_excludes_zero"] is False)
        self.assertEqual(result["baseline"]["mean"], 200.0)
        self.assertEqual(result["workspace"]["mean"], 160.0)

    def test_paired_bootstrap_is_deterministic_for_same_seed(self) -> None:
        first = bootstrap_pair_difference([1.0, 2.0, 3.0], [2.0, 3.0, 5.0], resamples=500, seed=9)
        second = bootstrap_pair_difference([1.0, 2.0, 3.0], [2.0, 3.0, 5.0], resamples=500, seed=9)
        self.assertEqual(first["lower_ci"], second["lower_ci"])
        self.assertEqual(first["upper_ci"], second["upper_ci"])

    def test_median_statistic_is_selectable(self) -> None:
        result = bootstrap_pair_difference(
            [10.0, 10.0, 1000.0], [5.0, 5.0, 500.0], resamples=500, statistic="median",
        )
        self.assertEqual(result["statistic"], "median")
        self.assertEqual(result["delta"], -5.0)

    def test_bootstrap_rejects_invalid_configuration(self) -> None:
        with self.assertRaises(ValueError):
            bootstrap_pair_difference([1.0], [2.0, 3.0])
        with self.assertRaises(ValueError):
            bootstrap_pair_difference([1.0], [2.0], resamples=10)
        with self.assertRaises(ValueError):
            bootstrap_pair_difference([1.0], [2.0], confidence=1.5)

    def test_ratio_of_sums_needs_successes(self) -> None:
        # 每个成功任务指标 = 取值总和 / 成功数。
        pairs = [(100.0, 1.0, 80.0, 1.0), (100.0, 0.0, 60.0, 0.0)]
        result = bootstrap_ratio_of_sums(pairs, resamples=500, seed=3)
        self.assertEqual(result["baseline"], 200.0)
        self.assertEqual(result["workspace"], 140.0)
        self.assertEqual(result["delta"], -60.0)
        empty = bootstrap_ratio_of_sums([(100.0, 0.0, 80.0, 0.0)], resamples=200, seed=3)
        self.assertIsNone(empty["delta"])


class AnalyzerTests(unittest.TestCase):
    """构造式 Run 数据，用来精确验证结论判定。"""

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "experiments.sqlite3"
        self.cache = ExperimentCache(self.path)
        self.cache.create_experiment(Experiment(
            experiment_id="EXP-1", name="analyzer", model="m",
            model_parameters={"temperature": 0},
            git_commit="c0ffee", repository="target",
        ))

    def tearDown(self) -> None:
        self.cache.close()
        self.temp.cleanup()

    def add_task(self, task_id: str = "T-1", prompt: str = "固定任务") -> TaskCard:
        task = TaskCard(task_id=task_id, experiment_id="EXP-1", title=task_id, prompt=prompt)
        self.cache.create_task(task)
        return task

    def add_run(
        self,
        run_id: str,
        condition: str,
        success: bool,
        total_tokens: int,
        attempt: int = 1,
        task_id: str = "T-1",
        prompt_hash_value: str = "",
        **overrides: object,
    ) -> AgentRun:
        payload: dict[str, object] = {
            "run_id": run_id, "experiment_id": "EXP-1", "task_id": task_id,
            "condition": condition, "model": "m", "attempt": attempt,
            "success": success, "total_tokens": total_tokens,
            "input_tokens": total_tokens, "output_tokens": 0,
            "tool_calls": 5, "steps": 5, "duration_ms": 100.0, "cost": 0.01,
            "prompt_hash": prompt_hash_value, "git_commit": "c0ffee",
            "model_parameters": {"temperature": 0},
            "environment": {"python_version": "3.13", "platform": "win32"},
            "debug_config": {"enabled": True},
        }
        payload.update(overrides)
        return self.cache.create_run(AgentRun(**payload))  # type: ignore[arg-type]

    def analyze(self, **config: object):
        with self.cache.reader() as reader:
            analyzer = Analyzer(reader, AnalyzerConfig(**config))  # type: ignore[arg-type]
            return analyzer.analyze("EXP-1")

    # ------------------------------------------------------------------
    def test_insufficient_data_without_pairs(self) -> None:
        self.add_task()
        self.add_run("R-1", "baseline", True, 100)
        result = self.analyze()
        self.assertEqual(result.status, "insufficient_data")
        self.assertEqual(result.verdict, Verdict.INSUFFICIENT_DATA.value)
        self.assertEqual(result.pair_count, 0)
        self.assertEqual(result.layer2["chain"], [])
        self.assertTrue(any("未配对" in note for note in result.notes))

    def test_cost_reduction_when_success_is_unchanged(self) -> None:
        task = self.add_task()
        for index in range(1, 4):
            self.add_run(f"B-{index}", "baseline", True, 100, attempt=index,
                         prompt_hash_value=task.prompt_hash)
            self.add_run(f"W-{index}", "workspace", True, 80, attempt=index,
                         prompt_hash_value=task.prompt_hash)
        result = self.analyze(resamples=2000)
        self.assertEqual(result.verdict, Verdict.COST_REDUCTION.value)
        self.assertEqual(result.pair_count, 3)
        tokens = result.layer1["metrics"]["total_tokens"]
        self.assertEqual(tokens["delta"], -20.0)
        self.assertEqual(tokens["relative_change"], -0.2)
        self.assertEqual(tokens["lower_ci"], -20.0)
        self.assertEqual(tokens["upper_ci"], -20.0)
        self.assertTrue(tokens["significant_decrease"])
        success = result.layer1["metrics"]["success_rate"]
        self.assertEqual(success["delta_percentage_points"], 0.0)
        self.assertEqual(result.reproducibility["verified"], True)

    def test_efficiency_gain_with_success_regression_is_flagged(self) -> None:
        task = self.add_task()
        for index in range(1, 4):
            self.add_run(f"B-{index}", "baseline", True, 100, attempt=index,
                         prompt_hash_value=task.prompt_hash)
            self.add_run(f"W-{index}", "workspace", False, 60, attempt=index,
                         prompt_hash_value=task.prompt_hash)
        result = self.analyze(resamples=2000)
        self.assertEqual(result.verdict, Verdict.EFFICIENCY_GAIN_WITH_SUCCESS_REGRESSION.value)
        self.assertIn("Success Regression", result.verdict_label)
        self.assertIn("不能称为优化", " ".join(result.notes))
        derived = result.layer1["derived"]["tokens_per_success"]
        self.assertIsNone(derived["workspace"])

    def test_cost_regression_when_tokens_increase(self) -> None:
        task = self.add_task()
        for index in range(1, 4):
            self.add_run(f"B-{index}", "baseline", True, 100, attempt=index,
                         prompt_hash_value=task.prompt_hash)
            self.add_run(f"W-{index}", "workspace", True, 150, attempt=index,
                         prompt_hash_value=task.prompt_hash)
        result = self.analyze(resamples=2000)
        self.assertEqual(result.verdict, Verdict.COST_REGRESSION.value)

    def test_no_significant_change_when_confidence_interval_crosses_zero(self) -> None:
        task = self.add_task()
        tokens = {"baseline": [100, 100, 100], "workspace": [110, 90, 100]}
        for index in range(1, 4):
            self.add_run(f"B-{index}", "baseline", True, tokens["baseline"][index - 1],
                         attempt=index, prompt_hash_value=task.prompt_hash)
            self.add_run(f"W-{index}", "workspace", True, tokens["workspace"][index - 1],
                         attempt=index, prompt_hash_value=task.prompt_hash)
        result = self.analyze(resamples=4000)
        self.assertEqual(result.verdict, Verdict.NO_SIGNIFICANT_CHANGE.value)
        metric = result.layer1["metrics"]["total_tokens"]
        self.assertFalse(metric["ci_excludes_zero"])

    def test_repeat_count_one_is_supported(self) -> None:
        task = self.add_task()
        self.add_run("B-1", "baseline", True, 100, prompt_hash_value=task.prompt_hash)
        self.add_run("W-1", "workspace", True, 50, prompt_hash_value=task.prompt_hash)
        result = self.analyze(resamples=500)
        self.assertEqual(result.pair_count, 1)
        self.assertEqual(result.layer1["metrics"]["total_tokens"]["delta"], -50.0)

    def test_derived_metrics_use_per_successful_task_normalization(self) -> None:
        task = self.add_task()
        self.add_run("B-1", "baseline", True, 100, tool_calls=10, steps=4,
                     prompt_hash_value=task.prompt_hash)
        self.add_run("B-2", "baseline", False, 100, tool_calls=10, steps=4,
                     attempt=2, prompt_hash_value=task.prompt_hash)
        self.add_run("W-1", "workspace", True, 60, tool_calls=6, steps=3,
                     prompt_hash_value=task.prompt_hash)
        self.add_run("W-2", "workspace", True, 60, tool_calls=6, steps=3,
                     attempt=2, prompt_hash_value=task.prompt_hash)
        result = self.analyze(resamples=500)
        derived = result.layer1["derived"]
        self.assertEqual(derived["tokens_per_success"]["baseline"], 200.0)
        self.assertEqual(derived["tokens_per_success"]["workspace"], 60.0)
        self.assertEqual(derived["steps_per_success"]["baseline"], 8.0)
        self.assertEqual(derived["tool_calls_per_success"]["workspace"], 6.0)

    def test_per_task_comparison_is_reported(self) -> None:
        task = self.add_task()
        self.add_run("B-1", "baseline", True, 100, prompt_hash_value=task.prompt_hash)
        self.add_run("W-1", "workspace", True, 40, prompt_hash_value=task.prompt_hash)
        result = self.analyze(resamples=500)
        entry = result.layer1["per_task"][0]
        self.assertEqual(entry["task_id"], "T-1")
        self.assertEqual(entry["pair_count"], 1)
        self.assertEqual(entry["delta"]["total_tokens"], -60.0)
        self.assertEqual(entry["success"]["baseline"], 1.0)
        self.assertEqual(entry["success"]["workspace"], 1.0)
        self.assertIn("lower", entry["ci"]["total_tokens"])

    def test_analyzer_never_modifies_raw_trace(self) -> None:
        task = self.add_task()
        self.add_run("B-1", "baseline", True, 100, prompt_hash_value=task.prompt_hash)
        self.add_run("W-1", "workspace", True, 50, prompt_hash_value=task.prompt_hash)
        self.cache.append_events([
            TraceEvent(event_id=new_id("E"), run_id="B-1", sequence=1, timestamp=utc_now(),
                       event_type=EventType.RUN_STARTED.value, source="runner"),
            TraceEvent(event_id=new_id("E"), run_id="B-1", sequence=2, timestamp=utc_now(),
                       event_type=EventType.RUN_FINISHED.value, source="runner"),
        ])
        with self.cache.reader() as reader:
            fingerprint_before = reader.trace_fingerprint("EXP-1")
            rows_before = reader.events("B-1")
            analyzer = Analyzer(reader, AnalyzerConfig(resamples=500))
            result = analyzer.analyze("EXP-1")
            fingerprint_after = reader.trace_fingerprint("EXP-1")
            rows_after = reader.events("B-1")
        self.assertEqual(fingerprint_before, fingerprint_after)
        self.assertEqual(rows_before, rows_after)
        self.assertEqual(result.trace_fingerprint, fingerprint_before)

    def test_layer2_mechanism_metrics_from_trace(self) -> None:
        task = self.add_task()
        self.add_run("B-1", "baseline", True, 100, tool_calls=6, prompt_hash_value=task.prompt_hash)
        self.add_run("W-1", "workspace", True, 70, tool_calls=3, prompt_hash_value=task.prompt_hash)
        self.cache.append_events([
            TraceEvent(event_id=new_id("E"), run_id="B-1", sequence=1, timestamp=utc_now(),
                       event_type=EventType.FILE_READ.value, source="filesystem",
                       payload={"path": "src/a.py", "via": "direct-filesystem"}),
            TraceEvent(event_id=new_id("E"), run_id="B-1", sequence=2, timestamp=utc_now(),
                       event_type=EventType.FILE_READ.value, source="filesystem",
                       payload={"path": "src/a.py", "via": "direct-filesystem"}),
            TraceEvent(event_id=new_id("E"), run_id="B-1", sequence=3, timestamp=utc_now(),
                       event_type=EventType.FILE_READ.value, source="filesystem",
                       payload={"path": "src/b.py", "via": "direct-filesystem"}),
            TraceEvent(event_id=new_id("E"), run_id="B-1", sequence=4, timestamp=utc_now(),
                       event_type=EventType.TOOL_CALL_STARTED.value, source="tool",
                       payload={"tool": "search_files", "arguments": {}}),
            TraceEvent(event_id=new_id("E"), run_id="B-1", sequence=5, timestamp=utc_now(),
                       event_type=EventType.ERROR.value, source="tool", payload={"message": "x"}),
            TraceEvent(event_id=new_id("E"), run_id="B-1", sequence=6, timestamp=utc_now(),
                       event_type=EventType.TOOL_CALL_STARTED.value, source="tool",
                       payload={"tool": "read_file", "arguments": {}}),
            TraceEvent(event_id=new_id("E"), run_id="B-1", sequence=7, timestamp=utc_now(),
                       event_type=EventType.TEST_STARTED.value, source="process", payload={}),
            TraceEvent(event_id=new_id("E"), run_id="B-1", sequence=8, timestamp=utc_now(),
                       event_type=EventType.TEST_FINISHED.value, source="process",
                       payload={"ok": False}),
            TraceEvent(event_id=new_id("E"), run_id="B-1", sequence=9, timestamp=utc_now(),
                       event_type=EventType.TEST_STARTED.value, source="process", payload={}),
            TraceEvent(event_id=new_id("E"), run_id="B-1", sequence=10, timestamp=utc_now(),
                       event_type=EventType.TEST_FINISHED.value, source="process",
                       payload={"ok": True}),
            TraceEvent(event_id=new_id("E"), run_id="W-1", sequence=1, timestamp=utc_now(),
                       event_type=EventType.CONTEXT_REQUESTED.value, source="workspace-context",
                       payload={"task": "x"}),
            TraceEvent(event_id=new_id("E"), run_id="W-1", sequence=2, timestamp=utc_now(),
                       event_type=EventType.CONTEXT_RETURNED.value, source="workspace-context",
                       payload={"total_tokens": 500, "item_count": 2,
                                "items": [{"id": "F-1"}, {"id": "F-2"}]}),
            TraceEvent(event_id=new_id("E"), run_id="W-1", sequence=3, timestamp=utc_now(),
                       event_type=EventType.FILE_READ.value, source="gateway",
                       payload={"path": "src/a.py", "via": "workspace-gateway"}),
        ])
        result = self.analyze(resamples=500)
        baseline = result.layer2["conditions"][Condition.BASELINE.value]["metrics"]
        workspace = result.layer2["conditions"][Condition.WORKSPACE.value]["metrics"]
        self.assertEqual(baseline["files_read"]["mean"], 2.0)
        self.assertEqual(baseline["file_read_events"]["mean"], 3.0)
        self.assertEqual(baseline["repeated_reads"]["mean"], 1.0)
        self.assertEqual(baseline["search_calls"]["mean"], 1.0)
        self.assertEqual(baseline["errors"]["mean"], 1.0)
        self.assertEqual(baseline["recovery_attempts"]["mean"], 1.0)
        self.assertEqual(baseline["test_failures"]["mean"], 1.0)
        self.assertEqual(baseline["test_retries"]["mean"], 1.0)
        self.assertEqual(workspace["context_requests"]["mean"], 1.0)
        self.assertEqual(workspace["context_tokens"]["mean"], 500.0)
        self.assertEqual(workspace["workspace_objects_retrieved"]["mean"], 2.0)
        self.assertEqual(workspace["gateway_file_reads"]["mean"], 1.0)
        deltas = result.layer2["deltas"]
        self.assertEqual(deltas["files_read"]["baseline"], 2.0)
        self.assertEqual(deltas["files_read"]["workspace"], 1.0)
        self.assertEqual(deltas["files_read"]["delta"], -1.0)
        self.assertEqual(deltas["search_calls"]["delta"], -1.0)
        stages = [item["stage"] for item in result.layer2["chain"]]
        self.assertIn("files_read", stages)
        self.assertIn("total_tokens", stages)

    def test_mechanism_analysis_is_labelled_as_second_layer(self) -> None:
        task = self.add_task()
        self.add_run("B-1", "baseline", True, 100, prompt_hash_value=task.prompt_hash)
        self.add_run("W-1", "workspace", True, 50, prompt_hash_value=task.prompt_hash)
        result = self.analyze(resamples=500)
        self.assertIn("机制分析", result.layer2["note"])
        self.assertIn("不得与第一层盲测混淆", result.layer2["note"])

    def test_controlled_variable_verification_detects_prompt_mismatch(self) -> None:
        task = self.add_task()
        self.add_run("B-1", "baseline", True, 100, prompt_hash_value=task.prompt_hash)
        self.add_run("W-1", "workspace", True, 50, prompt_hash_value="deadbeef")
        with self.cache.reader() as reader:
            report = verify_controlled_variables(reader, "EXP-1")
        self.assertFalse(report["verified"])
        failed = [check["name"] for check in report["checks"] if not check["ok"]]
        self.assertIn("prompt_identical", failed)

    def test_controlled_variable_verification_detects_commit_mismatch(self) -> None:
        task = self.add_task()
        self.add_run("B-1", "baseline", True, 100, prompt_hash_value=task.prompt_hash)
        self.add_run("W-1", "workspace", True, 50, prompt_hash_value=task.prompt_hash,
                     git_commit="beefbeef")
        with self.cache.reader() as reader:
            report = verify_controlled_variables(reader, "EXP-1")
        self.assertFalse(report["verified"])
        failed = [check["name"] for check in report["checks"] if not check["ok"]]
        self.assertIn("git_commit_identical", failed)

    def test_analyzer_config_is_configurable_and_recorded(self) -> None:
        task = self.add_task()
        self.add_run("B-1", "baseline", True, 100, prompt_hash_value=task.prompt_hash)
        self.add_run("W-1", "workspace", True, 50, prompt_hash_value=task.prompt_hash)
        result = self.analyze(resamples=777, confidence=0.9, seed=5, statistic="median")
        self.assertEqual(result.resamples, 777)
        self.assertEqual(result.confidence_level, 0.9)
        self.assertEqual(result.seed, 5)
        self.assertEqual(result.layer1["statistic"], "median")

    def test_multiple_tasks_are_paired_independently(self) -> None:
        first = self.add_task("T-1", "任务一")
        second = self.add_task("T-2", "任务二")
        self.add_run("B-1", "baseline", True, 100, prompt_hash_value=first.prompt_hash)
        self.add_run("W-1", "workspace", True, 50, prompt_hash_value=first.prompt_hash)
        self.add_run("B-2", "baseline", True, 200, task_id="T-2",
                     prompt_hash_value=second.prompt_hash)
        self.add_run("W-2", "workspace", True, 100, task_id="T-2",
                     prompt_hash_value=second.prompt_hash)
        result = self.analyze(resamples=500)
        self.assertEqual(result.pair_count, 2)
        self.assertEqual(result.paired_task_count, 2)
        self.assertEqual(sorted(result.layer1["pairing"]["paired_tasks"]), ["T-1", "T-2"])
        self.assertEqual(len(result.layer1["per_task"]), 2)


if __name__ == "__main__":
    unittest.main()
