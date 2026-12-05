"""实验系统的 Console 应用服务。

它把 ``CORE.experiments.ExperimentService`` 的用例适配成浏览器可以调用的
JSON 操作，并且不重新实现任何 Index / Gateway / Context / Semantic 能力。

边界：

- 正式工程状态仍然只存在于 ``index.sqlite3``；实验与调试数据只存在于独立的
  ``experiments.sqlite3``（Debug Cache）。
- 本模块不做统计判断，也不修改原始 Trace；这些都委托给 Analyzer。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from CORE.experiments import ExperimentService


#: Debug Cache 的默认位置：与 Index 数据库同目录，但物理上完全分离。
EXPERIMENT_CACHE_FILENAME = "experiments.sqlite3"


def experiment_cache_path(index_database: Path | str) -> Path:
    return Path(index_database).resolve().parent / EXPERIMENT_CACHE_FILENAME


class ExperimentConsoleService:
    """实验系统的读取与运行操作。"""

    def __init__(self, service: ExperimentService) -> None:
        self.service = service

    @classmethod
    def create(
        cls,
        workspace_root: Path | str,
        index_database: Path | str,
        cache_path: Path | str | None = None,
        sandbox_root: Path | str | None = None,
    ) -> "ExperimentConsoleService":
        resolved_cache = Path(cache_path).resolve() if cache_path else experiment_cache_path(index_database)
        return cls(ExperimentService(
            cache_path=resolved_cache,
            workspace_root=workspace_root,
            index_database_path=index_database,
            sandbox_root=sandbox_root,
        ))

    # ------------------------------------------------------------------
    # 读取
    # ------------------------------------------------------------------
    def overview(self) -> dict[str, Any]:
        return {
            "defaults": self.service.defaults(),
            "summary": self.service.summary(),
            "experiments": self.service.list_experiments(),
        }

    def defaults(self) -> dict[str, Any]:
        return self.service.defaults()

    def experiment(self, experiment_id: str) -> dict[str, Any]:
        return self.service.get_experiment(experiment_id)

    def analysis(self, experiment_id: str) -> dict[str, Any]:
        analysis = self.service.latest_analysis(experiment_id)
        if analysis is None:
            raise KeyError("该实验还没有 AnalysisResult，请先运行实验或点击「重新分析」")
        return analysis

    def analyses(self, experiment_id: str) -> dict[str, Any]:
        return {"analyses": self.service.list_analyses(experiment_id)}

    def reproducibility(self, experiment_id: str) -> dict[str, Any]:
        return self.service.reproducibility(experiment_id)

    def task_comparison(self, experiment_id: str) -> dict[str, Any]:
        return {
            "tasks": self.service.task_comparison(experiment_id),
            "task_cards": self.service.list_tasks(experiment_id),
        }

    def task_detail(self, experiment_id: str, task_id: str) -> dict[str, Any]:
        return self.service.task_detail(experiment_id, task_id)

    def runs(self, experiment_id: str, task_id: str | None = None) -> dict[str, Any]:
        return {"runs": self.service.list_runs(experiment_id, task_id=task_id)}

    def run_detail(self, run_id: str) -> dict[str, Any]:
        return self.service.run_detail(run_id)

    def trace(self, run_id: str, limit: int | None = None) -> dict[str, Any]:
        return self.service.trace(run_id, limit=limit)

    def export(self, experiment_id: str, include_trace: bool = True) -> dict[str, Any]:
        return self.service.export_experiment(experiment_id, include_trace=include_trace)

    def summary(self) -> dict[str, Any]:
        return self.service.summary()

    # ------------------------------------------------------------------
    # 写入
    # ------------------------------------------------------------------
    def create_experiment(self, body: dict[str, Any]) -> dict[str, Any]:
        return self.service.create_experiment(body)

    def create_task(self, experiment_id: str, body: dict[str, Any]) -> dict[str, Any]:
        return self.service.create_task(experiment_id, body)

    def run_experiment(self, experiment_id: str, body: dict[str, Any]) -> dict[str, Any]:
        return self.service.run_experiment(experiment_id, body)

    def analyze(self, experiment_id: str, body: dict[str, Any]) -> dict[str, Any]:
        return self.service.analyze(experiment_id, body)

    def delete_experiment(self, experiment_id: str) -> dict[str, Any]:
        return self.service.delete_experiment(experiment_id)


#: 前端可用的 Workspace / Debug 开关取值（结构化枚举，不是自然语言判断）。
WORKSPACE_MODES = ("off", "on", "both")
DEBUG_MODES = ("on", "off")
