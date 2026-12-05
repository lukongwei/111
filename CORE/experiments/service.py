"""实验系统应用层门面。

GUI / HTTP 层只调用这里的用例方法；它负责组合 Debug Cache、Runner 和 Analyzer，
不重新实现 Index、Gateway、Context Engine 或 Semantic Layer 的任何能力。
"""

from __future__ import annotations

from pathlib import Path
import sqlite3
from typing import Any

from CORE.index import IndexDatabase

from .analyzer import (
    DEFAULT_CONFIDENCE,
    DEFAULT_RESAMPLES,
    DEFAULT_SEED,
    Analyzer,
    AnalyzerConfig,
    verify_controlled_variables,
)
from .cache import CacheError, ExperimentCache
from .models import (
    AgentRun,
    Condition,
    DebugSetting,
    Experiment,
    ExperimentStatus,
    TaskCard,
    WorkspaceSetting,
    new_id,
    utc_now,
)
from .runner import ExperimentRunner, RunConfiguration


DEFAULT_REPOSITORY_SUGGESTION = "PROJECTS/experiment_target"
DEFAULT_MODEL = "reference-replay-agent"


class ExperimentService:
    """实验用例集合：创建、运行、分析、查询、导出、删除。"""

    def __init__(
        self,
        cache_path: Path | str,
        workspace_root: Path | str,
        index_database_path: Path | str,
        sandbox_root: Path | str | None = None,
    ) -> None:
        self.cache_path = Path(cache_path).resolve()
        self.workspace_root = Path(workspace_root).resolve()
        self.index_database_path = Path(index_database_path).resolve()
        self.sandbox_root = Path(sandbox_root).resolve() if sandbox_root else None

    # ------------------------------------------------------------------
    # 内部
    # ------------------------------------------------------------------
    def _cache(self) -> ExperimentCache:
        return ExperimentCache(self.cache_path)

    def _runner(self, cache: ExperimentCache) -> ExperimentRunner:
        return ExperimentRunner(
            cache,
            workspace_root=self.workspace_root,
            index_database_path=self.index_database_path,
            sandbox_root=self.sandbox_root,
        )

    # ------------------------------------------------------------------
    # 配置默认值
    # ------------------------------------------------------------------
    def defaults(self) -> dict[str, Any]:
        suggestion = self.workspace_root / DEFAULT_REPOSITORY_SUGGESTION
        return {
            "workspace_root": str(self.workspace_root),
            "index_database": str(self.index_database_path),
            "debug_cache": str(self.cache_path),
            "sandbox_root": str(
                self.sandbox_root or self.workspace_root / "PROJECTS" / "_experiment_sandbox"
            ),
            "workspace_git_commit": ExperimentRunner.resolve_commit(self.workspace_root),
            "model_options": [DEFAULT_MODEL],
            "default_model": DEFAULT_MODEL,
            "repository_suggestion": DEFAULT_REPOSITORY_SUGGESTION,
            "repository_suggestion_exists": suggestion.is_dir(),
            "workspace_modes": [item.value for item in WorkspaceSetting],
            "debug_modes": [item.value for item in DebugSetting],
            "conditions": [item.value for item in Condition],
            "default_repeat_count": 3,
            "default_resamples": DEFAULT_RESAMPLES,
            "default_confidence": DEFAULT_CONFIDENCE,
            "default_analyzer_seed": DEFAULT_SEED,
            "reference_fixture": True,
            "reference_fixture_note": (
                "内置 Agent 是确定性参考夹具（没有 LLM Provider）。它用于验证 "
                "Run → Trace → Cache → Analyze → GUI 全链路，不能作为「Workspace "
                "是否降低 LLM 成本」的结论来源。真实实验请通过 agent_command 接入真实 Agent。"
            ),
            "todo": [
                "真实 LLM Provider 适配器（未实现）。",
                "子进程 Agent 的工具权限 OS 级强制（未实现；当前只有应用层权限层与环境变量）。",
                "长时实验的后台任务与进度推送（未实现；当前为同步 HTTP 调用）。",
            ],
        }

    # ------------------------------------------------------------------
    # Experiment
    # ------------------------------------------------------------------
    def create_experiment(self, payload: dict[str, Any]) -> dict[str, Any]:
        name = _required_text(payload, "name")
        experiment = Experiment(
            experiment_id=str(payload.get("experiment_id") or new_id("EXP")),
            name=name,
            description=str(payload.get("description") or ""),
            model=str(payload.get("model") or DEFAULT_MODEL),
            model_parameters=_as_dict(payload.get("model_parameters")),
            repository=str(payload.get("repository") or DEFAULT_REPOSITORY_SUGGESTION),
            git_commit=_optional_text(payload, "git_commit"),
            task_set=[],
            workspace_conditions=[
                str(item) for item in (payload.get("workspace_conditions")
                                       or [Condition.BASELINE.value, Condition.WORKSPACE.value])
            ],
            repeat_count=int(payload.get("repeat_count") or 1),
            status=ExperimentStatus.DRAFT.value,
            seed=int(payload.get("seed") or 0),
        )
        with self._cache() as cache:
            try:
                cache.create_experiment(experiment)
            except (sqlite3.IntegrityError, CacheError) as error:
                raise ValueError(f"实验已存在: {experiment.experiment_id}") from error
            return self._experiment_view(cache, experiment.experiment_id)

    def list_experiments(self) -> list[dict[str, Any]]:
        with self._cache() as cache, cache.reader() as reader:
            experiments = reader.experiments()
            for experiment in experiments:
                experiment["counts"] = reader.counts(experiment["experiment_id"])
                analysis = reader.latest_analysis(experiment["experiment_id"])
                experiment["latest_analysis"] = (
                    {
                        "analysis_id": analysis["analysis_id"],
                        "created_at": analysis["created_at"],
                        "verdict": analysis["verdict"],
                        "verdict_label": analysis["verdict_label"],
                    }
                    if analysis else None
                )
            return experiments

    def get_experiment(self, experiment_id: str) -> dict[str, Any]:
        with self._cache() as cache:
            return self._experiment_view(cache, experiment_id)

    def _experiment_view(self, cache: ExperimentCache, experiment_id: str) -> dict[str, Any]:
        with cache.reader() as reader:
            experiment = reader.experiment(experiment_id)
            experiment["counts"] = reader.counts(experiment_id)
            experiment["tasks"] = reader.tasks(experiment_id)
            analysis = reader.latest_analysis(experiment_id)
            experiment["latest_analysis"] = analysis
            return experiment

    def delete_experiment(self, experiment_id: str) -> dict[str, Any]:
        with self._cache() as cache:
            counts = cache.delete_experiment(experiment_id)
            return {"experiment_id": experiment_id, "deleted": counts}

    def export_experiment(self, experiment_id: str, include_trace: bool = True) -> dict[str, Any]:
        with self._cache() as cache:
            return cache.export_experiment(experiment_id, include_trace=include_trace)

    # ------------------------------------------------------------------
    # Task Card
    # ------------------------------------------------------------------
    def create_task(self, experiment_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        title = _required_text(payload, "title")
        prompt = _required_text(payload, "prompt")
        with self._cache() as cache:
            with cache.reader() as reader:
                experiment = reader.experiment(experiment_id)
            task = TaskCard(
                task_id=str(payload.get("task_id") or new_id("T")),
                experiment_id=experiment_id,
                title=title,
                prompt=prompt,
                acceptance_criteria=str(payload.get("acceptance_criteria") or ""),
                repository=str(payload.get("repository") or experiment.get("repository") or ""),
                commit=payload.get("commit") or experiment.get("git_commit"),
                category=str(payload.get("category") or "general"),
                difficulty=str(payload.get("difficulty") or "medium"),
                reference_plan=_as_optional_dict(payload.get("reference_plan")),
            )
            try:
                cache.create_task(task)
            except sqlite3.IntegrityError as error:
                raise ValueError(f"任务卡已存在或实验不存在: {task.task_id}") from error
            task_set = sorted({*(experiment.get("task_set") or []), task.task_id})
            cache.update_experiment_fields(experiment_id, task_set=task_set)
            return task.as_dict()

    def list_tasks(self, experiment_id: str) -> list[dict[str, Any]]:
        with self._cache() as cache, cache.reader() as reader:
            return reader.tasks(experiment_id)

    def task_comparison(self, experiment_id: str) -> list[dict[str, Any]]:
        """Task Comparison：每个 Task 的 Baseline / Workspace 对照。"""

        analysis = self.latest_analysis(experiment_id)
        if analysis is None:
            with self._cache() as cache, cache.reader() as reader:
                tasks = reader.tasks(experiment_id)
                runs = reader.runs(experiment_id)
            return [_task_summary_from_runs(task, runs) for task in tasks]
        layer1 = analysis.get("layer1") or {}
        return list(layer1.get("per_task") or [])

    # ------------------------------------------------------------------
    # 运行
    # ------------------------------------------------------------------
    def run_experiment(self, experiment_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        setting_raw = str(payload.get("workspace_mode") or payload.get("workspace_setting")
                          or WorkspaceSetting.BOTH.value)
        debug_raw = str(payload.get("debug_mode") or payload.get("debug_setting")
                        or DebugSetting.ON.value)
        try:
            workspace_setting = WorkspaceSetting(setting_raw)
        except ValueError as error:
            raise ValueError(f"workspace_mode 必须是 off|on|both，收到 {setting_raw}") from error
        try:
            debug_setting = DebugSetting(debug_raw)
        except ValueError as error:
            raise ValueError(f"debug_mode 必须是 on|off，收到 {debug_raw}") from error

        task_ids = payload.get("task_ids")
        if task_ids is not None:
            if not isinstance(task_ids, list) or not all(isinstance(item, str) for item in task_ids):
                raise ValueError("task_ids 必须是字符串数组")
        agent_command = payload.get("agent_command")
        if agent_command is not None and (
            not isinstance(agent_command, list)
            or not all(isinstance(item, str) for item in agent_command)
        ):
            raise ValueError("agent_command 必须是字符串数组")

        configuration = RunConfiguration(
            workspace_setting=workspace_setting,
            debug_setting=debug_setting,
            repeat_count=_int_or_default(payload, "repeat_count", 1),
            seed=_int_or_default(payload, "seed", 0),
            max_steps=_int_or_default(payload, "max_steps", 40),
            task_ids=task_ids,
            reset_workspace=bool(payload.get("reset_workspace", True)),
            refresh_snapshot=bool(payload.get("refresh_snapshot", False)),
            agent_command=agent_command,
            command_timeout=_int_or_default(payload, "command_timeout", 300),
        )

        with self._cache() as cache:
            with cache.reader() as reader:
                experiment = _experiment_from_view(reader.experiment(experiment_id))
            runner = self._runner(cache)
            summary = runner.run_experiment(experiment, configuration)
        analysis = self.analyze(experiment_id)
        summary["analysis"] = {
            "analysis_id": analysis["analysis_id"],
            "verdict": analysis["verdict"],
            "verdict_label": analysis["verdict_label"],
            "pair_count": analysis["pair_count"],
            "status": analysis["status"],
        }
        return summary

    # ------------------------------------------------------------------
    # 分析
    # ------------------------------------------------------------------
    def analyze(self, experiment_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = payload or {}
        config = AnalyzerConfig(
            resamples=int(payload.get("resamples") or DEFAULT_RESAMPLES),
            confidence=float(payload.get("confidence") or DEFAULT_CONFIDENCE),
            seed=int(payload.get("seed") or DEFAULT_SEED),
            statistic=str(payload.get("statistic") or "mean"),
        )
        with self._cache() as cache:
            reader = cache.reader()
            try:
                analyzer = Analyzer(reader, config)
                result = analyzer.analyze(experiment_id)
            finally:
                reader.close()
            cache.save_analysis(result)
            return result.as_dict()

    def latest_analysis(self, experiment_id: str) -> dict[str, Any] | None:
        with self._cache() as cache, cache.reader() as reader:
            return reader.latest_analysis(experiment_id)

    def list_analyses(self, experiment_id: str) -> list[dict[str, Any]]:
        with self._cache() as cache, cache.reader() as reader:
            return reader.analyses(experiment_id)

    def reproducibility(self, experiment_id: str) -> dict[str, Any]:
        with self._cache() as cache, cache.reader() as reader:
            return verify_controlled_variables(reader, experiment_id)

    # ------------------------------------------------------------------
    # Run 与 Trace
    # ------------------------------------------------------------------
    def list_runs(self, experiment_id: str, task_id: str | None = None) -> list[dict[str, Any]]:
        with self._cache() as cache, cache.reader() as reader:
            return reader.runs(experiment_id, task_id=task_id)

    def run_detail(self, run_id: str) -> dict[str, Any]:
        with self._cache() as cache, cache.reader() as reader:
            run = reader.run(run_id)
            run["trace_event_count"] = len(reader.events(run_id))
            return run

    def trace(self, run_id: str, limit: int | None = None) -> dict[str, Any]:
        with self._cache() as cache, cache.reader() as reader:
            run = reader.run(run_id)
            events = reader.events(run_id, limit=limit)
        return {
            "run_id": run_id,
            "condition": run["condition"],
            "task_id": run["task_id"],
            "debug_enabled": bool((run.get("debug_config") or {}).get("enabled")),
            "event_count": len(events),
            "events": events,
        }

    def task_detail(self, experiment_id: str, task_id: str) -> dict[str, Any]:
        with self._cache() as cache, cache.reader() as reader:
            task = reader.task(experiment_id, task_id)
            if task["experiment_id"] != experiment_id:
                raise KeyError("任务不属于该实验")
            runs = reader.runs(experiment_id, task_id=task_id)
        analysis = self.latest_analysis(experiment_id)
        comparison = None
        if analysis:
            for item in (analysis.get("layer1") or {}).get("per_task") or []:
                if item.get("task_id") == task_id:
                    comparison = item
                    break
        return {
            "task": task,
            "runs": runs,
            "comparison": comparison,
            "prompt_hashes": sorted({run["prompt_hash"] for run in runs}),
        }

    def summary(self) -> dict[str, Any]:
        with self._cache() as cache, cache.reader() as reader:
            experiments = reader.experiments()
            return {
                "cache_path": str(self.cache_path),
                "cache_schema_version": cache.schema_version,
                "experiment_count": len(experiments),
                "run_count": sum(
                    reader.counts(item["experiment_id"])["runs"] for item in experiments
                ),
                "trace_event_count": sum(
                    reader.counts(item["experiment_id"])["trace_events"] for item in experiments
                ),
                "index_database": str(self.index_database_path),
                "index_projects": _index_project_count(self.index_database_path),
            }


# ----------------------------------------------------------------------
# 辅助
# ----------------------------------------------------------------------
def _required_text(payload: dict[str, Any], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{key} 不能为空")
    return value.strip()


def _int_or_default(payload: dict[str, Any], key: str, default: int) -> int:
    """读取整数字段；显式提供非法值时直接报错，而不是静默纠正。"""

    if key not in payload or payload.get(key) is None:
        return default
    value = payload.get(key)
    if isinstance(value, bool):
        raise ValueError(f"{key} 必须是整数")
    try:
        return int(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{key} 必须是整数") from error


def _optional_text(payload: dict[str, Any], key: str) -> str | None:
    value = payload.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{key} 必须是字符串")
    return value.strip() or None


def _as_dict(value: Any) -> dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError("model_parameters 必须是 JSON 对象")
    return dict(value)


def _as_optional_dict(value: Any) -> dict[str, Any] | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("reference_plan 必须是 JSON 对象")
    return dict(value)


def _index_project_count(database_path: Path) -> int:
    if not Path(database_path).exists():
        return 0
    try:
        with IndexDatabase(database_path) as database:
            row = database.connection.execute("SELECT COUNT(*) FROM projects").fetchone()
            return int(row[0])
    except Exception:  # noqa: BLE001 - 统计信息不应让实验 API 失败
        return 0


def _experiment_from_view(view: dict[str, Any]) -> Experiment:
    return Experiment(
        experiment_id=str(view["experiment_id"]),
        name=str(view["name"]),
        description=str(view.get("description") or ""),
        created_at=str(view["created_at"]),
        model=str(view["model"]),
        model_parameters=dict(view.get("model_parameters") or {}),
        repository=str(view.get("repository") or ""),
        git_commit=view.get("git_commit"),
        task_set=list(view.get("task_set") or []),
        workspace_conditions=list(view.get("workspace_conditions") or []),
        repeat_count=int(view.get("repeat_count") or 1),
        status=str(view.get("status") or ExperimentStatus.DRAFT.value),
        seed=int(view.get("seed") or 0),
    )


def _task_summary_from_runs(task: dict[str, Any], runs: list[dict[str, Any]]) -> dict[str, Any]:
    """没有分析结果时，直接从 Run 生成一个最小对照视图。"""

    def stats(condition: str) -> dict[str, Any]:
        sample = [run for run in runs if run["condition"] == condition]
        if not sample:
            return {"run_count": 0}
        count = len(sample)
        return {
            "run_count": count,
            "success_rate": {
                "n": count,
                "mean": sum(1 for run in sample if run["success"]) / count,
            },
            "total_tokens": {"n": count, "mean": sum(run["total_tokens"] for run in sample) / count},
            "tool_calls": {"n": count, "mean": sum(run["tool_calls"] for run in sample) / count},
            "steps": {"n": count, "mean": sum(run["steps"] for run in sample) / count},
            "duration_ms": {
                "n": count, "mean": sum(run["duration_ms"] or 0 for run in sample) / count,
            },
            "cost": {"n": count, "mean": sum(run["cost"] for run in sample) / count},
        }

    baseline = stats(Condition.BASELINE.value)
    workspace = stats(Condition.WORKSPACE.value)
    return {
        "task_id": task["task_id"],
        "title": task["title"],
        "pair_count": min(baseline.get("run_count", 0), workspace.get("run_count", 0)),
        "unpaired": not (baseline.get("run_count") and workspace.get("run_count")),
        "baseline": baseline,
        "workspace": workspace,
    }


__all__ = [
    "CacheError",
    "ExperimentService",
    "AgentRun",
    "utc_now",
]
