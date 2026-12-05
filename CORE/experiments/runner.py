"""实验运行器：在受控条件下运行 Agent，并把每个 Run 记录进 Debug Cache。

```text
固定 Task Prompt
   ↓
Experiment Runner
   ↓
┌───────────────┬───────────────┐
│ Workspace OFF │ Workspace ON  │
└───────┬───────┴───────┬───────┘
        ↓               ↓
       Run             Run
        ↓               ↓
      Debugger        Debugger
        └───────┬───────┘
                ↓
           Debug Cache
```

受控变量（Baseline 与 Workspace 必须一致）：

- 同一 Task Prompt（``prompt_hash`` 逐字节校验）
- 同一 Model / Model Parameters
- 同一 Git Commit（实验创建时钉住；不一致直接拒绝运行）
- 同一运行环境与实验参数

唯一自变量：Workspace 是否可用（由工具层权限控制，不改 Prompt）。

隔离策略：实验不会直接修改用户的源仓库。运行器为每个 Task 建立沙箱
（``PROJECTS/_experiment_sandbox/<experiment>/<task>/``），其中 ``pristine``
是从源仓库在钉住 commit 上的冻结快照，``work`` 是每次 Run 前从 pristine 恢复的
工作副本；Workspace 索引的正是这个工作副本。
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tarfile
import time
from typing import Any

from CORE.index import IndexDatabase, IndexService
from CORE.kernel import WorkspaceKernel
from CORE.semantic import SemanticService

from .agents import (
    AgentExecutor,
    AgentInvocation,
    default_executor,
)
from .cache import ExperimentCache
from .debugger import Debugger
from .models import (
    AgentRun,
    Condition,
    DebugSetting,
    EventType,
    Experiment,
    ExperimentStatus,
    TaskCard,
    WorkspaceSetting,
    new_id,
    utc_now,
)
from .tools import DIRECT_TOOLS, WORKSPACE_TOOLS, AgentToolbox, ToolboxConfig


SANDBOX_DIRECTORY_NAME = "_experiment_sandbox"
_IGNORED_COPY = shutil.ignore_patterns(
    ".git", "__pycache__", "*.pyc", ".venv", "venv", "node_modules",
    ".pytest_cache", ".mypy_cache", "*.sqlite3", "*.sqlite3-wal", "*.sqlite3-shm",
)


@dataclass
class RunConfiguration:
    """「Run Experiment」面板上的全部可控参数。"""

    workspace_setting: WorkspaceSetting = WorkspaceSetting.BOTH
    debug_setting: DebugSetting = DebugSetting.ON
    repeat_count: int = 1
    seed: int = 0
    max_steps: int = 40
    task_ids: list[str] | None = None
    reset_workspace: bool = True
    agent_command: list[str] | None = None
    agent_timeout: int = 3600
    command_timeout: int = 300
    executor: AgentExecutor | None = None
    #: 为 True 时重新从源仓库冻结 pristine 快照（源仓库已变化时使用）。
    refresh_snapshot: bool = False

    def __post_init__(self) -> None:
        if self.repeat_count < 1:
            raise ValueError("repeat_count 必须 >= 1")
        if self.max_steps < 1:
            raise ValueError("max_steps 必须 >= 1")

    def executor_for_run(self) -> AgentExecutor:
        if self.executor is not None:
            return self.executor
        if self.agent_command:
            from .agents import SubprocessAgent

            return SubprocessAgent(self.agent_command, timeout=self.agent_timeout)
        return default_executor()


@dataclass
class SandboxPaths:
    base: Path
    pristine: Path
    work: Path
    scratch: Path

    def as_dict(self) -> dict[str, str]:
        return {
            "base": str(self.base),
            "pristine": str(self.pristine),
            "work": str(self.work),
            "scratch": str(self.scratch),
        }


class ExperimentRunner:
    """执行一个 Experiment 的全部（Task × Condition × Repetition）运行。"""

    def __init__(
        self,
        cache: ExperimentCache,
        workspace_root: Path | str,
        index_database_path: Path | str,
        sandbox_root: Path | str | None = None,
    ) -> None:
        self.cache = cache
        self.workspace_root = Path(workspace_root).resolve()
        self.index_database_path = Path(index_database_path).resolve()
        self.sandbox_root = (
            Path(sandbox_root).resolve() if sandbox_root is not None
            else self.workspace_root / "PROJECTS" / SANDBOX_DIRECTORY_NAME
        )

    # ------------------------------------------------------------------
    # 实验级入口
    # ------------------------------------------------------------------
    def run_experiment(
        self,
        experiment: Experiment,
        configuration: RunConfiguration | None = None,
    ) -> dict[str, Any]:
        config = configuration or RunConfiguration()
        tasks = self._load_tasks(experiment.experiment_id, config.task_ids)
        if not tasks:
            raise ValueError("实验没有任何 Task Card，无法运行")

        executor = config.executor_for_run()
        source_repository = self._resolve_repository(experiment.repository)
        commit = self.resolve_commit(source_repository)
        if experiment.git_commit and commit and experiment.git_commit != commit:
            raise ValueError(
                f"目标仓库当前 commit {commit} 与实验钉住的 {experiment.git_commit} 不一致，"
                "拒绝运行：无法复现同一实验条件"
            )
        pinned_commit = experiment.git_commit or commit

        conditions = config.workspace_setting.conditions
        self.cache.set_experiment_status(experiment.experiment_id, ExperimentStatus.RUNNING.value)
        summary: dict[str, Any] = {
            "experiment_id": experiment.experiment_id,
            "workspace_setting": config.workspace_setting.value,
            "debug_setting": config.debug_setting.value,
            "repeat_count": config.repeat_count,
            "conditions": [item.value for item in conditions],
            "task_count": len(tasks),
            "pinned_commit": pinned_commit,
            "source_repository": str(source_repository),
            "executor": getattr(executor, "name", type(executor).__name__),
            "runs": [],
        }
        try:
            for task in tasks:
                sandbox = self.prepare_sandbox(
                    experiment.experiment_id, task, source_repository, pinned_commit,
                    reset_pristine=config.refresh_snapshot,
                )
                project_id = self.ensure_project(sandbox.work, experiment, task)
                for condition in conditions:
                    for attempt in range(1, config.repeat_count + 1):
                        run = self.run_single(
                            experiment=experiment,
                            task=task,
                            condition=condition,
                            attempt=attempt,
                            configuration=config,
                            executor=executor,
                            sandbox=sandbox,
                            project_id=project_id,
                            source_repository=source_repository,
                            commit=pinned_commit,
                        )
                        summary["runs"].append({
                            "run_id": run.run_id,
                            "task_id": run.task_id,
                            "condition": run.condition,
                            "attempt": run.attempt,
                            "success": run.success,
                            "total_tokens": run.total_tokens,
                            "tool_calls": run.tool_calls,
                            "steps": run.steps,
                            "duration_ms": run.duration_ms,
                            "test_result": run.test_result,
                        })
        except Exception:
            self.cache.set_experiment_status(experiment.experiment_id, ExperimentStatus.FAILED.value)
            raise
        self.cache.set_experiment_status(experiment.experiment_id, ExperimentStatus.COMPLETED.value)
        summary["run_count"] = len(summary["runs"])
        return summary

    # ------------------------------------------------------------------
    # 单次 Run
    # ------------------------------------------------------------------
    def run_single(
        self,
        experiment: Experiment,
        task: TaskCard,
        condition: Condition,
        attempt: int,
        configuration: RunConfiguration,
        executor: AgentExecutor,
        sandbox: SandboxPaths,
        project_id: str | None,
        source_repository: Path,
        commit: str | None,
    ) -> AgentRun:
        run_id = new_id("R")
        seed = configuration.seed + attempt - 1
        debug_enabled = configuration.debug_setting.enabled
        debugger = Debugger(run_id, cache=self.cache, enabled=debug_enabled)

        if configuration.reset_workspace:
            self._reset_work(sandbox)
        self.refresh_project(project_id)
        before_hashes = _hash_tree(sandbox.work)

        started_at = utc_now()
        started = time.perf_counter()
        debugger.record(
            EventType.RUN_STARTED, "runner",
            {
                "run_id": run_id,
                "experiment_id": experiment.experiment_id,
                "task_id": task.task_id,
                "condition": condition.value,
                "workspace_enabled": condition.workspace_enabled,
                "model": experiment.model,
                "git_commit": commit,
                "prompt_hash": task.prompt_hash,
                "seed": seed,
                "attempt": attempt,
                "debug_enabled": debug_enabled,
            },
        )

        database = IndexDatabase(self.index_database_path)
        index = IndexService(database)
        working_set: list[dict[str, Any]] = []
        try:
            toolbox = AgentToolbox(
                ToolboxConfig(
                    work_root=sandbox.work,
                    project_id=project_id,
                    workspace_enabled=condition.workspace_enabled,
                    agent=f"experiment-agent:{run_id}",
                    run_id=run_id,
                    command_timeout=configuration.command_timeout,
                ),
                debugger=debugger,
                index=index,
                semantic=SemanticService(database),
                kernel=WorkspaceKernel(database),
            )
            invocation = AgentInvocation(
                run_id=run_id,
                task_id=task.task_id,
                prompt=task.prompt,
                condition=condition.value,
                work_root=sandbox.work,
                scratch_dir=sandbox.scratch / run_id,
                project_id=project_id,
                tools=toolbox,
                debugger=debugger,
                model=experiment.model,
                model_parameters=dict(experiment.model_parameters),
                seed=seed,
                max_steps=configuration.max_steps,
                reference_plan=task.reference_plan,
                debug_enabled=debug_enabled,
            )
            try:
                outcome = executor.execute(invocation)
                failure_reason = outcome.failure_reason
            except Exception as error:  # noqa: BLE001 - Agent 崩溃必须变成可观测失败
                from .agents import AgentOutcome

                failure_reason = f"{type(error).__name__}: {error}"
                debugger.record_error(failure_reason, source="runner")
                outcome = AgentOutcome(success=False, failure_reason=failure_reason)
            # 会话工作集：这个 Run 到底把哪些内容投喂给了模型（可审计，不参与 Agent 可见内容）。
            working_set = toolbox.delivered_working_set()
        finally:
            database.close()

        duration_ms = round((time.perf_counter() - started) * 1000.0, 3)
        after_hashes = _hash_tree(sandbox.work)
        changed_files = _diff_hashes(before_hashes, after_hashes)
        tool_calls = debugger.counts.get("tool_calls", 0)
        steps = outcome.steps or debugger.counts.get("steps", 0)
        debugger.record(
            EventType.RUN_FINISHED, "runner",
            {
                "success": outcome.success,
                "failure_reason": failure_reason,
                "test_result": outcome.test_result,
                "changed_files": changed_files,
                "tool_calls": tool_calls,
                "steps": steps,
                "total_tokens": outcome.total_tokens,
                "duration_ms": duration_ms,
                "trace_events": len(debugger.buffered_events),
                "delivered_working_set": working_set,
            },
            duration_ms=duration_ms,
        )

        run = AgentRun(
            run_id=run_id,
            experiment_id=experiment.experiment_id,
            task_id=task.task_id,
            condition=condition.value,
            model=experiment.model,
            attempt=attempt,
            seed=seed,
            git_commit=commit,
            prompt_hash=task.prompt_hash,
            start_time=started_at,
            end_time=utc_now(),
            duration_ms=duration_ms,
            input_tokens=outcome.input_tokens,
            output_tokens=outcome.output_tokens,
            total_tokens=outcome.total_tokens,
            tool_calls=tool_calls,
            steps=steps,
            success=bool(outcome.success),
            failure_reason=failure_reason,
            changed_files=changed_files,
            test_result=outcome.test_result,
            cost=_estimate_cost(outcome.input_tokens, outcome.output_tokens, experiment.model_parameters),
            model_parameters=dict(experiment.model_parameters),
            environment=self._environment(
                sandbox, source_repository, commit, project_id, executor, debugger,
            ),
            workspace_config={
                "workspace_enabled": condition.workspace_enabled,
                "condition": condition.value,
                "project_id": project_id,
                "gateway_session": f"experiment:{run_id}",
                "tools": list(toolbox.available_tools()),
                "workspace_tools": list(WORKSPACE_TOOLS),
                "direct_tools": list(DIRECT_TOOLS),
            },
            debug_config={
                "enabled": debug_enabled,
                "cache_path": str(self.cache.path),
                "mode": configuration.debug_setting.value,
            },
            trace_event_count=0,
            final_message=outcome.final_message,
        )
        self.cache.create_run(run)
        written = debugger.flush()
        self.cache.update_run_trace_count(run_id, written)
        run.trace_event_count = written
        return run

    # ------------------------------------------------------------------
    # 沙箱
    # ------------------------------------------------------------------
    def prepare_sandbox(
        self,
        experiment_id: str,
        task: TaskCard,
        source_repository: Path,
        commit: str | None,
        reset_pristine: bool = False,
    ) -> SandboxPaths:
        base = self.sandbox_root / experiment_id / task.task_id
        paths = SandboxPaths(
            base=base,
            pristine=base / "pristine",
            work=base / "work",
            scratch=base / "scratch",
        )
        paths.scratch.mkdir(parents=True, exist_ok=True)
        if reset_pristine or not paths.pristine.is_dir():
            if paths.pristine.exists():
                shutil.rmtree(paths.pristine, ignore_errors=True)
            paths.pristine.mkdir(parents=True, exist_ok=True)
            _materialize(source_repository, paths.pristine, commit)
        if not paths.work.is_dir():
            _copy_tree(paths.pristine, paths.work)
        return paths

    def _reset_work(self, sandbox: SandboxPaths) -> None:
        if sandbox.work.exists():
            shutil.rmtree(sandbox.work, ignore_errors=True)
        _copy_tree(sandbox.pristine, sandbox.work)

    def ensure_project(self, work: Path, experiment: Experiment, task: TaskCard) -> str:
        database = IndexDatabase(self.index_database_path)
        try:
            index = IndexService(database)
            project = index.register_project(
                f"experiment:{experiment.experiment_id}:{task.task_id}", work,
            )
            return project.project_id
        finally:
            database.close()

    def refresh_project(self, project_id: str | None) -> None:
        if not project_id:
            return
        database = IndexDatabase(self.index_database_path)
        try:
            index = IndexService(database)
            index.scan_project(project_id)
            index.index_code(project_id)
        finally:
            database.close()

    # ------------------------------------------------------------------
    # 复现信息
    # ------------------------------------------------------------------
    def _load_tasks(self, experiment_id: str, task_ids: list[str] | None) -> list[TaskCard]:
        with self.cache.reader() as reader:
            rows = reader.tasks(experiment_id)
        tasks = [_task_from_row(row) for row in rows]
        if task_ids:
            wanted = set(task_ids)
            tasks = [task for task in tasks if task.task_id in wanted]
        return tasks

    def _resolve_repository(self, repository: str) -> Path:
        if not repository:
            raise ValueError("实验未指定 repository")
        candidate = Path(repository)
        if not candidate.is_absolute():
            candidate = self.workspace_root / candidate
        resolved = candidate.resolve()
        if not resolved.is_dir():
            raise FileNotFoundError(f"目标仓库不存在: {resolved}")
        return resolved

    @staticmethod
    def resolve_commit(repository: Path) -> str | None:
        """只把真正的 Git 仓库根目录视为可钉住 commit 的仓库。"""

        try:
            top = subprocess.run(
                ["git", "-C", str(repository), "rev-parse", "--show-toplevel"],
                capture_output=True, text=True, timeout=30, check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        if top.returncode != 0:
            return None
        toplevel = Path(top.stdout.strip()).resolve()
        if toplevel != repository.resolve():
            # 子目录属于更大的仓库：不能把整个仓库当成实验对象。
            return None
        head = subprocess.run(
            ["git", "-C", str(repository), "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=30, check=False,
        )
        if head.returncode != 0:
            return None
        return head.stdout.strip() or None

    def _environment(
        self,
        sandbox: SandboxPaths,
        source_repository: Path,
        commit: str | None,
        project_id: str | None,
        executor: AgentExecutor,
        debugger: Debugger,
    ) -> dict[str, Any]:
        return {
            "platform": sys.platform,
            "platform_detail": platform.platform(),
            "python_version": platform.python_version(),
            "workspace_root": str(self.workspace_root),
            "source_repository": str(source_repository),
            "sandbox": sandbox.as_dict(),
            "snapshot_hash": _hash_tree(sandbox.pristine).get("__tree__", ""),
            "index_database": str(self.index_database_path),
            "git_commit": commit,
            "repository_is_git_root": _is_git_root(source_repository),
            "commit_source": (
                "target-repository" if _is_git_root(source_repository)
                else "containing-repository-or-none"
            ),
            "project_id": project_id,
            "executor": getattr(executor, "name", type(executor).__name__),
            "reference_fixture": bool(getattr(executor, "is_reference_fixture", False)),
            "debug_recording": debugger.recording,
        }


# ----------------------------------------------------------------------
# 文件与快照辅助
# ----------------------------------------------------------------------
def _materialize(source: Path, destination: Path, commit: str | None) -> None:
    """把源仓库在钉住 commit 上的内容冻结到 pristine。"""

    if commit and _is_git_root(source):
        try:
            _git_archive(source, commit, destination)
            return
        except (OSError, subprocess.SubprocessError, tarfile.TarError):
            pass
    _copy_tree(source, destination)


def _is_git_root(path: Path) -> bool:
    return (path / ".git").exists()


def _git_archive(source: Path, commit: str, destination: Path) -> None:
    archive = destination.parent / f".archive-{commit[:12]}.tar"
    try:
        with archive.open("wb") as handle:
            subprocess.run(
                ["git", "-C", str(source), "archive", "--format=tar", commit],
                stdout=handle, stderr=subprocess.PIPE, check=True, timeout=300,
            )
        with tarfile.open(archive) as tar:
            tar.extractall(destination, filter="data")
    finally:
        if archive.exists():
            archive.unlink()


def _copy_tree(source: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    for entry in sorted(source.iterdir()):
        if entry.name in {".git", "__pycache__", ".venv", "venv", "node_modules"} or entry.name.endswith(".pyc"):
            continue
        target = destination / entry.name
        if entry.is_dir():
            shutil.copytree(entry, target, ignore=_IGNORED_COPY, dirs_exist_ok=True)
        elif entry.is_file():
            shutil.copy2(entry, target)


def _hash_tree(root: Path) -> dict[str, str]:
    """目录内容指纹：path -> sha256；``__tree__`` 为整体指纹。"""

    if not root.is_dir():
        return {}
    hashes: dict[str, str] = {}
    digest = sha256()
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(root)
        if any(part in {".git", "__pycache__", ".venv", "venv", "node_modules"} for part in relative.parts):
            continue
        if path.suffix == ".pyc":
            continue
        try:
            content = path.read_bytes()
        except OSError:
            continue
        value = sha256(content).hexdigest()
        hashes[relative.as_posix()] = value
        digest.update(f"{relative.as_posix()}|{value}\n".encode("utf-8"))
    hashes["__tree__"] = digest.hexdigest()
    return hashes


def _diff_hashes(before: dict[str, str], after: dict[str, str]) -> list[str]:
    changed = []
    for path in sorted(set(before) | set(after)):
        if path == "__tree__":
            continue
        if before.get(path) != after.get(path):
            changed.append(path)
    return changed


def _estimate_cost(input_tokens: int, output_tokens: int, model_parameters: dict[str, Any]) -> float:
    """按 Model Parameters 中的单价估算成本；未配置单价时为 0。

    没有 LLM Provider 时 Token 是确定性代理，因此成本也只是同一口径的代理值，
    Token 与成本都必须按「相对变化」解释，而不是绝对金额。
    """

    input_price = float(model_parameters.get("input_price_per_mtok", 0.0) or 0.0)
    output_price = float(model_parameters.get("output_price_per_mtok", 0.0) or 0.0)
    cost = input_tokens / 1_000_000 * input_price + output_tokens / 1_000_000 * output_price
    return round(cost, 8)


def _task_from_row(row: dict[str, Any]) -> TaskCard:
    return TaskCard(
        task_id=str(row["task_id"]),
        experiment_id=str(row["experiment_id"]),
        title=str(row["title"]),
        prompt=str(row["prompt"]),
        acceptance_criteria=str(row.get("acceptance_criteria") or ""),
        repository=str(row.get("repository") or ""),
        commit=row.get("commit"),
        category=str(row.get("category") or "general"),
        difficulty=str(row.get("difficulty") or "medium"),
        created_at=str(row.get("created_at") or utc_now()),
        reference_plan=row.get("reference_plan"),
    )
