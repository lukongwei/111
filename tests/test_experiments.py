"""实验系统基础对象、Debug Cache、Debugger 与工具权限层测试。"""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from CORE.experiments import (
    AgentRun,
    Condition,
    Debugger,
    DebugSetting,
    EventType,
    Experiment,
    ExperimentCache,
    TaskCard,
    TraceEvent,
    Verdict,
    WorkspaceSetting,
    prompt_hash,
)
from CORE.experiments.models import AnalysisResult, new_id, utc_now
from CORE.experiments.tools import AgentToolbox, DIRECT_TOOLS, WORKSPACE_TOOLS, ToolboxConfig


class ModelTests(unittest.TestCase):
    def test_condition_is_structured_enum(self) -> None:
        run = AgentRun(
            run_id="R-1", experiment_id="EXP-1", task_id="T-1",
            condition="workspace", model="m",
        )
        self.assertTrue(run.workspace_enabled)
        self.assertFalse(Condition.BASELINE.workspace_enabled)
        with self.assertRaises(ValueError):
            AgentRun(run_id="R-2", experiment_id="EXP-1", task_id="T-1",
                     condition="Workspace ON 的时候", model="m")

    def test_workspace_setting_expands_to_conditions(self) -> None:
        self.assertEqual(WorkspaceSetting.OFF.conditions, (Condition.BASELINE,))
        self.assertEqual(WorkspaceSetting.ON.conditions, (Condition.WORKSPACE,))
        self.assertEqual(
            WorkspaceSetting.BOTH.conditions, (Condition.BASELINE, Condition.WORKSPACE)
        )
        self.assertTrue(DebugSetting.ON.enabled)
        self.assertFalse(DebugSetting.OFF.enabled)

    def test_prompt_hash_is_stable_and_whitespace_sensitive(self) -> None:
        prompt = "任务：修复批量折扣。\n验收：测试通过。\n"
        self.assertEqual(prompt_hash(prompt), prompt_hash(prompt))
        self.assertNotEqual(prompt_hash(prompt), prompt_hash(prompt + " "))

    def test_task_card_requires_prompt_and_hashes_it(self) -> None:
        card = TaskCard(task_id="T-1", experiment_id="EXP-1", title="x", prompt="p")
        self.assertEqual(card.prompt_hash, prompt_hash("p"))
        with self.assertRaises(ValueError):
            TaskCard(task_id="T-2", experiment_id="EXP-1", title="x", prompt="   ")

    def test_experiment_rejects_unknown_condition_and_bad_repeat(self) -> None:
        with self.assertRaises(ValueError):
            Experiment(experiment_id="E", name="n", workspace_conditions=["maybe"])
        with self.assertRaises(ValueError):
            Experiment(experiment_id="E", name="n", repeat_count=0)

    def test_run_field_aliases_document_spec_mapping(self) -> None:
        from CORE.experiments.models import RUN_FIELD_ALIASES

        self.assertEqual(RUN_FIELD_ALIASES["duration"], "duration_ms")


class CacheTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "experiments.sqlite3"
        self.cache = ExperimentCache(self.path)
        self.experiment = Experiment(
            experiment_id="EXP-1", name="demo", repository="PROJECTS/x", git_commit="abc",
        )
        self.cache.create_experiment(self.experiment)
        self.task = TaskCard(
            task_id="T-1", experiment_id="EXP-1", title="task", prompt="修好它",
            acceptance_criteria="测试通过",
            reference_plan={"steps": [{"tool": "run_tests"}]},
        )
        self.cache.create_task(self.task)

    def tearDown(self) -> None:
        self.cache.close()
        self.temp.cleanup()

    def _run(self, run_id: str, condition: str, **overrides: object) -> AgentRun:
        payload: dict[str, object] = {
            "run_id": run_id, "experiment_id": "EXP-1", "task_id": "T-1",
            "condition": condition, "model": "reference-replay-agent",
            "prompt_hash": self.task.prompt_hash, "success": True,
            "total_tokens": 100, "steps": 3, "tool_calls": 4, "duration_ms": 12.5,
            "changed_files": ["src/app.py"], "test_result": "passed",
        }
        payload.update(overrides)
        run = AgentRun(**payload)  # type: ignore[arg-type]
        return self.cache.create_run(run)

    def test_round_trip_experiment_task_run(self) -> None:
        self._run("R-1", "baseline")
        self._run("R-2", "workspace")
        with self.cache.reader() as reader:
            experiment = reader.experiment("EXP-1")
            self.assertEqual(experiment["git_commit"], "abc")
            self.assertEqual(experiment["workspace_conditions"], ["baseline", "workspace"])
            tasks = reader.tasks("EXP-1")
            self.assertEqual(tasks[0]["prompt"], "修好它")
            self.assertEqual(tasks[0]["prompt_hash"], self.task.prompt_hash)
            self.assertEqual(tasks[0]["reference_plan"]["steps"][0]["tool"], "run_tests")
            runs = reader.runs("EXP-1")
            self.assertEqual([run["condition"] for run in runs], ["baseline", "workspace"])
            self.assertTrue(runs[0]["success"])
            self.assertEqual(runs[0]["changed_files"], ["src/app.py"])
            self.assertEqual(reader.counts("EXP-1")["runs"], 2)

    def test_trace_events_keep_sequence_and_payload(self) -> None:
        self._run("R-1", "workspace")
        events = [
            TraceEvent(event_id=new_id("E"), run_id="R-1", sequence=1, timestamp=utc_now(),
                       event_type=EventType.RUN_STARTED.value, source="runner",
                       payload={"condition": "workspace"}),
            TraceEvent(event_id=new_id("E"), run_id="R-1", sequence=2, timestamp=utc_now(),
                       event_type=EventType.CONTEXT_REQUESTED.value, source="workspace-context",
                       payload={"task": "x"}, duration_ms=1.5),
            TraceEvent(event_id=new_id("E"), run_id="R-1", sequence=3, timestamp=utc_now(),
                       event_type=EventType.RUN_FINISHED.value, source="runner"),
        ]
        self.assertEqual(self.cache.append_events(events), 3)
        self.cache.update_run_trace_count("R-1", 3)
        with self.cache.reader() as reader:
            stored = reader.events("R-1")
            self.assertEqual([event["sequence"] for event in stored], [1, 2, 3])
            self.assertEqual(stored[1]["payload"], {"task": "x"})
            self.assertEqual(stored[1]["duration_ms"], 1.5)
            self.assertEqual(reader.run("R-1")["trace_event_count"], 3)
            self.assertEqual(reader.event_counts("EXP-1")["R-1"], 3)

    def test_raw_trace_is_append_only(self) -> None:
        self._run("R-1", "baseline")
        self.cache.append_events([TraceEvent(
            event_id="E-fixed", run_id="R-1", sequence=1, timestamp=utc_now(),
            event_type=EventType.RUN_STARTED.value, source="runner",
        )])
        with self.assertRaises(sqlite3.IntegrityError):
            self.cache.connection.execute(
                "UPDATE trace_events SET event_type = 'Error' WHERE event_id = 'E-fixed'"
            )
        self.cache.connection.rollback()

    def test_reader_cannot_write(self) -> None:
        self._run("R-1", "baseline")
        with self.cache.reader() as reader:
            self.assertFalse(hasattr(reader, "append_events"))
            self.assertFalse(hasattr(reader, "save_analysis"))
            with self.assertRaises(sqlite3.OperationalError):
                reader.connection.execute(
                    "INSERT INTO trace_events(event_id, run_id, sequence, timestamp, "
                    "event_type, source, payload) VALUES ('E-x','R-1',9,'now','Error','tool','{}')"
                )

    def test_analysis_results_are_append_only_history(self) -> None:
        for verdict in (Verdict.INSUFFICIENT_DATA.value, Verdict.COST_REDUCTION.value):
            self.cache.save_analysis(AnalysisResult(
                analysis_id=new_id("A"), experiment_id="EXP-1", verdict=verdict,
                verdict_label=verdict, layer1={"a": 1}, layer2={"b": 2},
            ))
        with self.cache.reader() as reader:
            analyses = reader.analyses("EXP-1")
            self.assertEqual(len(analyses), 2)
            latest = reader.latest_analysis("EXP-1")
            self.assertEqual(latest["verdict"], Verdict.COST_REDUCTION.value)
            self.assertEqual(latest["layer1"], {"a": 1})
        with self.assertRaises(sqlite3.IntegrityError):
            self.cache.connection.execute("UPDATE analysis_results SET verdict = 'x'")
        self.cache.connection.rollback()

    def test_delete_experiment_removes_all_experiment_data(self) -> None:
        self._run("R-1", "baseline")
        self.cache.append_events([TraceEvent(
            event_id=new_id("E"), run_id="R-1", sequence=1, timestamp=utc_now(),
            event_type=EventType.RUN_STARTED.value, source="runner",
        )])
        counts = self.cache.delete_experiment("EXP-1")
        self.assertEqual(counts["runs"], 1)
        self.assertEqual(counts["tasks"], 1)
        with self.cache.reader() as reader:
            self.assertEqual(reader.experiments(), [])
        self.assertEqual(
            self.cache.connection.execute("SELECT COUNT(*) FROM trace_events").fetchone()[0], 0
        )
        with self.assertRaises(KeyError):
            self.cache.delete_experiment("EXP-404")

    def test_export_contains_raw_trace_and_fingerprint(self) -> None:
        self._run("R-1", "baseline")
        self.cache.append_events([TraceEvent(
            event_id="E-1", run_id="R-1", sequence=1, timestamp=utc_now(),
            event_type=EventType.RUN_STARTED.value, source="runner", payload={"k": "v"},
        )])
        exported = self.cache.export_experiment("EXP-1")
        self.assertEqual(exported["experiment"]["experiment_id"], "EXP-1")
        self.assertEqual(exported["tasks"][0]["task_id"], "T-1")
        self.assertEqual(exported["trace_events"]["R-1"][0]["payload"], {"k": "v"})
        self.assertTrue(exported["trace_fingerprint"])
        json.dumps(exported)  # 必须可 JSON 序列化

    def test_trace_fingerprint_changes_with_content(self) -> None:
        self._run("R-1", "baseline")
        with self.cache.reader() as reader:
            before = reader.trace_fingerprint("EXP-1")
        self.cache.append_events([TraceEvent(
            event_id="E-1", run_id="R-1", sequence=1, timestamp=utc_now(),
            event_type=EventType.RUN_STARTED.value, source="runner",
        )])
        with self.cache.reader() as reader:
            after = reader.trace_fingerprint("EXP-1")
        self.assertNotEqual(before, after)

    def test_duplicate_experiment_is_rejected(self) -> None:
        with self.assertRaises(sqlite3.IntegrityError):
            self.cache.create_experiment(Experiment(experiment_id="EXP-1", name="again"))


class DebuggerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "experiments.sqlite3"
        self.cache = ExperimentCache(self.path)
        self.cache.create_experiment(Experiment(experiment_id="EXP-1", name="demo"))
        self.cache.create_task(TaskCard(
            task_id="T-1", experiment_id="EXP-1", title="t", prompt="p",
        ))
        self.cache.create_run(AgentRun(
            run_id="R-1", experiment_id="EXP-1", task_id="T-1",
            condition="baseline", model="m",
        ))

    def tearDown(self) -> None:
        self.cache.close()
        self.temp.cleanup()

    def test_debug_on_records_events(self) -> None:
        debugger = Debugger("R-1", cache=self.cache, enabled=True)
        event = debugger.record(EventType.TOOL_CALL_STARTED, "tool", {"tool": "read_file"})
        self.assertIsNotNone(event)
        debugger.record_error("boom", source="tool")
        self.assertEqual(debugger.counts["tool_calls"], 1)
        self.assertEqual(debugger.counts["errors"], 1)
        self.assertEqual(debugger.flush(), 2)
        with self.cache.reader() as reader:
            self.assertEqual(len(reader.events("R-1")), 2)

    def test_debug_off_keeps_counts_but_writes_nothing(self) -> None:
        debugger = Debugger("R-1", cache=self.cache, enabled=False)
        self.assertFalse(debugger.recording)
        self.assertIsNone(debugger.record(EventType.TOOL_CALL_STARTED, "tool", {"tool": "x"}))
        self.assertIsNone(debugger.record_error("boom"))
        self.assertEqual(debugger.counts["tool_calls"], 1)
        self.assertEqual(debugger.counts["errors"], 1)
        self.assertEqual(debugger.flush(), 0)
        with self.cache.reader() as reader:
            self.assertEqual(reader.events("R-1"), [])

    def test_span_records_start_and_finish_with_duration(self) -> None:
        debugger = Debugger("R-1", cache=self.cache, enabled=True)
        with debugger.span(EventType.TEST_STARTED, EventType.TEST_FINISHED, "process") as outcome:
            outcome["ok"] = True
        events = debugger.buffered_events
        self.assertEqual(events[0].event_type, EventType.TEST_STARTED.value)
        self.assertEqual(events[1].event_type, EventType.TEST_FINISHED.value)
        self.assertTrue(events[1].payload["ok"])
        self.assertIsNotNone(events[1].duration_ms)

    def test_debugger_without_cache_only_counts(self) -> None:
        debugger = Debugger("R-1", cache=None, enabled=True)
        self.assertFalse(debugger.recording)
        debugger.record(EventType.FILE_READ, "filesystem", {"path": "a.py"})
        self.assertEqual(debugger.counts["file_reads"], 1)


class ToolPermissionTests(unittest.TestCase):
    """Workspace ON / OFF 必须由工具权限层控制，而不是由 Prompt 控制。"""

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.work = self.root / "work"
        (self.work / "src").mkdir(parents=True)
        (self.work / "src" / "app.py").write_text("TOKEN = 'discount_rate'\n", encoding="utf-8")
        (self.work / ".env").write_text("SECRET=1\n", encoding="utf-8")
        self.index_database = self.root / "index.sqlite3"
        self.cache = ExperimentCache(self.root / "experiments.sqlite3")
        self.cache.create_experiment(Experiment(experiment_id="EXP-1", name="tools"))
        self.cache.create_task(TaskCard(
            task_id="T-1", experiment_id="EXP-1", title="t", prompt="p",
        ))
        self.cache.create_run(AgentRun(
            run_id="R-1", experiment_id="EXP-1", task_id="T-1",
            condition="baseline", model="m",
        ))

    def tearDown(self) -> None:
        self.cache.close()
        self.temp.cleanup()

    def _toolbox(self, workspace_enabled: bool, with_kernel: bool = False):
        from CORE.index import IndexDatabase, IndexService
        from CORE.semantic import SemanticService

        debugger = Debugger("R-1", cache=self.cache, enabled=True)
        database = IndexDatabase(self.index_database)
        index = IndexService(database)
        project = index.register_project("tool-project", self.work)
        index.scan_project(project.project_id)
        index.index_code(project.project_id)
        self.project_id = project.project_id
        kernel = None
        if with_kernel:
            from CORE.kernel import WorkspaceKernel

            kernel = WorkspaceKernel(database)
        toolbox = AgentToolbox(
            ToolboxConfig(
                work_root=self.work, project_id=project.project_id,
                workspace_enabled=workspace_enabled, run_id="R-1",
            ),
            debugger=debugger, index=index, semantic=SemanticService(database),
            kernel=kernel,
        )
        return toolbox, debugger, database

    def test_workspace_tools_are_absent_when_condition_is_baseline(self) -> None:
        toolbox, _, database = self._toolbox(workspace_enabled=False)
        try:
            available = toolbox.available_tools()
            for tool in WORKSPACE_TOOLS:
                self.assertNotIn(tool, available)
            for tool in DIRECT_TOOLS:
                self.assertIn(tool, available)
        finally:
            database.close()

    def test_workspace_tools_are_present_when_condition_is_workspace(self) -> None:
        toolbox, _, database = self._toolbox(workspace_enabled=True)
        try:
            for tool in WORKSPACE_TOOLS:
                self.assertIn(tool, toolbox.available_tools())
        finally:
            database.close()

    def test_denied_workspace_call_is_recorded_as_structured_fact(self) -> None:
        toolbox, debugger, database = self._toolbox(workspace_enabled=False)
        try:
            result = toolbox.call("workspace_context", {"task": "discount_rate"})
            self.assertFalse(result.ok)
            self.assertIn("Workspace 已关闭", result.error)
            event_types = [event.event_type for event in debugger.buffered_events]
            self.assertIn(EventType.WORKSPACE_ACCESS_DENIED.value, event_types)
            self.assertEqual(debugger.counts["workspace_denied"], 1)
            denial = next(
                event for event in debugger.buffered_events
                if event.event_type == EventType.WORKSPACE_ACCESS_DENIED.value
            )
            self.assertEqual(denial.source, "permission")
            self.assertEqual(denial.payload["condition"], "baseline")
        finally:
            database.close()

    def test_workspace_context_returns_items_and_records_context_events(self) -> None:
        toolbox, debugger, database = self._toolbox(workspace_enabled=True)
        try:
            result = toolbox.call("workspace_context", {"task": "discount_rate", "max_items": 3})
            self.assertTrue(result.ok, result.error)
            self.assertTrue(result.data["items"])
            self.assertGreater(result.input_tokens, 0)
            event_types = [event.event_type for event in debugger.buffered_events]
            self.assertIn(EventType.CONTEXT_REQUESTED.value, event_types)
            self.assertIn(EventType.CONTEXT_RETURNED.value, event_types)
            returned = next(
                event for event in debugger.buffered_events
                if event.event_type == EventType.CONTEXT_RETURNED.value
            )
            self.assertGreater(returned.payload["item_count"], 0)
            self.assertNotIn("content", returned.payload["items"][0])
        finally:
            database.close()

    def test_direct_read_and_write_are_traced(self) -> None:
        toolbox, debugger, database = self._toolbox(workspace_enabled=False)
        try:
            # 默认只给摘要（结构 + 规模 + 指针），不把正文放进对话。
            read = toolbox.call("read_file", {"path": "src/app.py", "reason": "需要确认实现"})
            self.assertTrue(read.ok)
            self.assertEqual(read.data["mode"], "summary")
            self.assertNotIn("content", read.data)
            self.assertIn("TOKEN", read.data["summary"])
            self.assertIn("fingerprint", read.data)
            write = toolbox.call("write_file", {"path": "src/app.py", "content": "TOKEN = 'x'\n"})
            self.assertTrue(write.ok)
            self.assertNotEqual(write.data["before_hash"], write.data["after_hash"])
            self.assertEqual((self.work / "src" / "app.py").read_text(encoding="utf-8"), "TOKEN = 'x'\n")
            kinds = [event.event_type for event in debugger.buffered_events]
            self.assertIn(EventType.FILE_READ.value, kinds)
            self.assertIn(EventType.FILE_CHANGED.value, kinds)
            read_event = next(
                event for event in debugger.buffered_events
                if event.event_type == EventType.FILE_READ.value
            )
            self.assertEqual(read_event.source, "filesystem")
            self.assertEqual(read_event.payload["reason"], "需要确认实现")
            self.assertEqual(read_event.payload["mode"], "summary")
        finally:
            database.close()

    def test_read_file_summary_lines_full_and_repeat(self) -> None:
        """读文件三种模式 + 会话工作集：正文只投喂一次，之后只给指纹或 diff。"""

        toolbox, _, database = self._toolbox(workspace_enabled=False)
        try:
            (self.work / "src" / "mod.py").write_text(
                '"""模块说明。"""\n\n\ndef clamp(value):\n    """截断到上限。"""\n'
                "    return value\n\n\nclass Box:\n    def open(self):\n        return 1\n",
                encoding="utf-8",
            )
            summary = toolbox.call("read_file", {"path": "src/mod.py"})
            self.assertTrue(summary.ok, summary.error)
            self.assertEqual(summary.data["mode"], "summary")
            names = [symbol["name"] for symbol in summary.data["symbols"]]
            self.assertIn("clamp", names)
            self.assertIn("Box", names)
            self.assertIn("Box.open", names)
            # 小文件摘要更贵，所以直接给正文（inline）。
            self.assertIn("class Box", summary.data["summary"])
            self.assertTrue(summary.data.get("inline_full_text", True))

            lines = toolbox.call("read_file", {"path": "src/mod.py", "mode": "lines",
                                               "start_line": 4, "end_line": 6})
            self.assertTrue(lines.ok, lines.error)
            self.assertIn("def clamp", lines.data["content"])
            self.assertNotIn("class Box", lines.data["content"])

            full = toolbox.call("read_file", {"path": "src/mod.py", "mode": "full"})
            self.assertTrue(full.ok)
            self.assertIn("class Box", full.data["content"])
            self.assertGreater(full.input_tokens, lines.input_tokens)

            repeat = toolbox.call("read_file", {"path": "src/mod.py"})
            self.assertTrue(repeat.ok)
            self.assertEqual(repeat.data["mode"], "unchanged")
            self.assertIn("内容未变", repeat.data["summary"])

            (self.work / "src" / "mod.py").write_text(
                (self.work / "src" / "mod.py").read_text(encoding="utf-8") + "\n\ndef extra():\n    return 2\n",
                encoding="utf-8",
            )
            changed = toolbox.call("read_file", {"path": "src/mod.py"})
            self.assertTrue(changed.ok)
            self.assertEqual(changed.data["mode"], "summary")
            self.assertIn("changed_since_last_read", changed.data)
            self.assertIn("extra", changed.data["changed_since_last_read"]["diff"])

            out_of_range = toolbox.call("read_file", {"path": "src/mod.py", "mode": "lines",
                                                      "start_line": 9999, "end_line": 10000})
            self.assertFalse(out_of_range.ok)
            self.assertIn("超出文件行数", out_of_range.error)

            bad_mode = toolbox.call("read_file", {"path": "src/mod.py", "mode": "everything"})
            self.assertFalse(bad_mode.ok)
            self.assertIn("mode", bad_mode.error)

            working_set = toolbox.delivered_working_set()
            entry = next(item for item in working_set if item["path"] == "src/mod.py")
            self.assertGreaterEqual(entry["read_count"], 4)

            # 大文件才会走"结构 + 指针"，此时 token 必须显著低于正文。
            big = '"""big."""\n\n\n' + "\n\n\n".join(
                f'def f{index}(v):\n    """d{index}"""\n\n    return v + {index}'
                for index in range(40)
            ) + "\n"
            (self.work / "src" / "big.py").write_text(big, encoding="utf-8")
            big_summary = toolbox.call("read_file", {"path": "src/big.py"})
            self.assertTrue(big_summary.ok, big_summary.error)
            self.assertIn("def f0", big_summary.data["summary"])
            self.assertNotIn("return v + 0", big_summary.data["summary"])
            self.assertFalse(big_summary.data.get("inline_full_text", True))
            self.assertLess(big_summary.input_tokens, big_summary.data["full_tokens"])
        finally:
            database.close()

    def test_path_escape_and_sensitive_files_are_rejected(self) -> None:
        toolbox, debugger, database = self._toolbox(workspace_enabled=False)
        try:
            escaped = toolbox.call("read_file", {"path": "../outside.txt"})
            self.assertFalse(escaped.ok)
            self.assertIn("越界", escaped.error)
            sensitive = toolbox.call("read_file", {"path": ".env"})
            self.assertFalse(sensitive.ok)
            self.assertIn("敏感", sensitive.error)
            absolute = toolbox.call("read_file", {"path": str(self.root / "x.txt")})
            self.assertFalse(absolute.ok)
            self.assertGreaterEqual(debugger.counts["errors"], 2)
        finally:
            database.close()

    def test_unknown_tool_is_rejected_with_error_event(self) -> None:
        toolbox, debugger, database = self._toolbox(workspace_enabled=False)
        try:
            result = toolbox.call("rm_rf", {"path": "/"})
            self.assertFalse(result.ok)
            self.assertIn("未知工具", result.error)
            self.assertEqual(debugger.counts["errors"], 1)
        finally:
            database.close()

    def test_write_file_rejects_missing_parent(self) -> None:
        toolbox, _, database = self._toolbox(workspace_enabled=False)
        try:
            result = toolbox.call("write_file", {"path": "nope/deep/file.py", "content": "x"})
            self.assertFalse(result.ok)
            self.assertIn("父目录不存在", result.error)
        finally:
            database.close()

    def test_run_tests_records_test_events_and_result(self) -> None:
        toolbox, debugger, database = self._toolbox(workspace_enabled=False)
        try:
            result = toolbox.call("run_tests", {"command": [
                "{python}", "-c", "import sys; sys.exit(0)",
            ]})
            self.assertTrue(result.ok)
            self.assertEqual(result.test_result, "passed")
            kinds = [event.event_type for event in debugger.buffered_events]
            self.assertIn(EventType.TEST_STARTED.value, kinds)
            self.assertIn(EventType.TEST_FINISHED.value, kinds)
            self.assertIn(EventType.COMMAND_FINISHED.value, kinds)

            failing = toolbox.call("run_tests", {"command": [
                "{python}", "-c", "import sys; sys.exit(3)",
            ]})
            self.assertFalse(failing.ok)
            self.assertEqual(failing.test_result, "failed")
            self.assertEqual(debugger.counts["tests"], 2)
        finally:
            database.close()

    def test_workspace_write_tools_batch_state_and_semantics(self) -> None:
        """Workspace 写工具：一次调用登记多个文件 / 一次提交一个模块。"""

        toolbox, debugger, database = self._toolbox(workspace_enabled=True, with_kernel=True)
        try:
            (self.work / "src" / "new_a.py").write_text("def a():\n    return 1\n", encoding="utf-8")
            (self.work / "src" / "new_b.py").write_text("def b():\n    return 2\n", encoding="utf-8")
            runs_before = database.connection.execute(
                "SELECT COUNT(*) FROM index_runs WHERE project_id = ?", (self.project_id,),
            ).fetchone()[0]

            result = toolbox.call(
                "workspace_record_changes",
                {"paths": ["src/new_a.py", "src/new_b.py"], "reason": "新模块的两个文件"},
            )
            self.assertTrue(result.ok, result.error)
            self.assertEqual(result.data["status"], "accepted")
            self.assertEqual(len(result.data["result"]["paths"]), 2)
            self.assertEqual(result.data["result"]["refresh"]["scanned_count"], 2)
            indexed = database.connection.execute(
                "SELECT COUNT(*) FROM files WHERE project_id = ? AND status = 'active' "
                "AND current_path IN ('src/new_a.py', 'src/new_b.py')",
                (self.project_id,),
            ).fetchone()[0]
            self.assertEqual(indexed, 2)
            runs_after = database.connection.execute(
                "SELECT COUNT(*) FROM index_runs WHERE project_id = ?", (self.project_id,),
            ).fetchone()[0]
            # 一次工具调用 = 一次增量刷新，而不是每个文件一次
            self.assertEqual(runs_after, runs_before + 1)
            # 一个工具调用只算一步
            self.assertEqual(debugger.counts["tool_calls"], 1)

            goal = toolbox.call("workspace_command", {
                "operation": "create_goal",
                "parameters": {"title": "让模块可追溯", "description": "每个模块都要有语义依据"},
            })
            self.assertTrue(goal.ok, goal.error)
            goal_id = goal.data["target"]
            declared = toolbox.call("workspace_command", {
                "operation": "declare_module",
                "parameters": {
                    "name": "新增模块", "function": "做一件事", "goal_id": goal_id,
                    "rationale": "测试", "trigger": "t", "gap": "g", "response": "r",
                    "implementations": [{"reference_type": "file", "reference_id": "src/new_a.py"}],
                },
            })
            self.assertTrue(declared.ok, declared.error)
            self.assertEqual(declared.data["result"]["implementations"][0]["reference_type"], "file")
            module_count = database.connection.execute(
                "SELECT COUNT(*) FROM semantic_project_objects WHERE project_id = ? "
                "AND object_type = 'module'", (self.project_id,),
            ).fetchone()[0]
            self.assertEqual(module_count, 1)
        finally:
            database.close()

    def test_workspace_write_tools_are_denied_in_baseline(self) -> None:
        toolbox, debugger, database = self._toolbox(workspace_enabled=False, with_kernel=True)
        try:
            for tool in ("workspace_command", "workspace_record_changes"):
                self.assertNotIn(tool, toolbox.available_tools())
                result = toolbox.call(tool, {"paths": ["src/app.py"]})
                self.assertFalse(result.ok)
                self.assertIn("Workspace 已关闭", result.error)
            denials = [
                event for event in debugger.buffered_events
                if event.event_type == EventType.WORKSPACE_ACCESS_DENIED.value
            ]
            self.assertEqual(len(denials), 2)
        finally:
            database.close()

    def test_workspace_impact_tool_returns_candidates(self) -> None:
        toolbox, _, database = self._toolbox(workspace_enabled=True, with_kernel=True)
        try:
            module = toolbox.call("workspace_command", {
                "operation": "declare_module",
                "parameters": {
                    "name": "评分", "function": "算分", "goal_id": None,
                },
            })
            # 缺 goal_id 会被拒绝，说明命令通道是通的
            self.assertFalse(module.ok)
            result = toolbox.call(
                "workspace_impact", {"object_type": "file", "object_id": "F-000001"},
            )
            self.assertTrue(result.ok, result.error)
            self.assertIn("candidates", result.data)
            missing = toolbox.call("workspace_impact", {"object_type": "file"})
            self.assertFalse(missing.ok)
            self.assertIn("object_id", missing.error)
        finally:
            database.close()

    def test_search_files_returns_matches(self) -> None:
        toolbox, _, database = self._toolbox(workspace_enabled=False)
        try:
            result = toolbox.call("search_files", {"query": "discount_rate"})
            self.assertTrue(result.ok)
            self.assertEqual(result.data["matches"][0]["path"], "src/app.py")
        finally:
            database.close()


if __name__ == "__main__":
    unittest.main()
