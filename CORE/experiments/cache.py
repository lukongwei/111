"""Debug Cache：实验与调试数据的独立 SQLite 存储。

边界（与 Workspace 正式工程状态分离）：

```text
Workspace
    ├── Engineering State   （Index / Semantic / Kernel，位于 index.sqlite3）
    └── Debugger
           ↓
       Debug Cache          （本模块，位于 experiments.sqlite3）
```

- 正式工程数据：Problem / Goal / Module / Implementation / Code / Relation / Event。
- 调试数据：Agent Tool Call / Context Request / Token / Latency / File Read / Search /
  Test / Trajectory。

关闭 Debugger 不会影响正式工程状态；本模块的写入失败不应让 Agent 停止工作，
因此调用方（``Debugger``）必须吞掉异常并记录诊断。
"""

from __future__ import annotations

from pathlib import Path
import json
import sqlite3
from typing import Any, Iterable, Sequence

from .models import (
    AgentRun,
    AnalysisResult,
    Condition,
    Experiment,
    ExperimentStatus,
    TaskCard,
    TraceEvent,
    new_id,
    stable_json,
    utc_now,
)


CACHE_SCHEMA_VERSION = "1"

CACHE_SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS cache_metadata (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS experiments (
    experiment_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    model TEXT NOT NULL,
    model_parameters TEXT NOT NULL DEFAULT '{}',
    repository TEXT NOT NULL DEFAULT '',
    git_commit TEXT,
    task_set TEXT NOT NULL DEFAULT '[]',
    workspace_conditions TEXT NOT NULL DEFAULT '["baseline","workspace"]',
    repeat_count INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL,
    seed INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS tasks (
    experiment_id TEXT NOT NULL REFERENCES experiments(experiment_id) ON DELETE CASCADE,
    task_id TEXT NOT NULL,
    title TEXT NOT NULL,
    prompt TEXT NOT NULL,
    prompt_hash TEXT NOT NULL,
    acceptance_criteria TEXT NOT NULL DEFAULT '',
    repository TEXT NOT NULL DEFAULT '',
    "commit" TEXT,
    category TEXT NOT NULL DEFAULT 'general',
    difficulty TEXT NOT NULL DEFAULT 'medium',
    created_at TEXT NOT NULL,
    reference_plan TEXT,
    PRIMARY KEY (experiment_id, task_id)
);

CREATE INDEX IF NOT EXISTS idx_tasks_experiment ON tasks(experiment_id);

CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    experiment_id TEXT NOT NULL REFERENCES experiments(experiment_id) ON DELETE CASCADE,
    task_id TEXT NOT NULL,
    condition TEXT NOT NULL CHECK (condition IN ('baseline', 'workspace')),
    model TEXT NOT NULL,
    attempt INTEGER NOT NULL DEFAULT 1,
    seed INTEGER NOT NULL DEFAULT 0,
    git_commit TEXT,
    prompt_hash TEXT NOT NULL DEFAULT '',
    start_time TEXT NOT NULL,
    end_time TEXT,
    duration_ms REAL,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    total_tokens INTEGER NOT NULL DEFAULT 0,
    tool_calls INTEGER NOT NULL DEFAULT 0,
    steps INTEGER NOT NULL DEFAULT 0,
    success INTEGER NOT NULL DEFAULT 0,
    failure_reason TEXT NOT NULL DEFAULT '',
    changed_files TEXT NOT NULL DEFAULT '[]',
    test_result TEXT NOT NULL DEFAULT 'not_run',
    cost REAL NOT NULL DEFAULT 0,
    model_parameters TEXT NOT NULL DEFAULT '{}',
    environment TEXT NOT NULL DEFAULT '{}',
    workspace_config TEXT NOT NULL DEFAULT '{}',
    debug_config TEXT NOT NULL DEFAULT '{}',
    trace_event_count INTEGER NOT NULL DEFAULT 0,
    final_message TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (experiment_id, task_id)
        REFERENCES tasks(experiment_id, task_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_runs_experiment_task
    ON runs(experiment_id, task_id, condition, attempt);

CREATE TABLE IF NOT EXISTS trace_events (
    event_rowid INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT NOT NULL UNIQUE,
    run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    sequence INTEGER NOT NULL,
    timestamp TEXT NOT NULL,
    event_type TEXT NOT NULL,
    source TEXT NOT NULL,
    payload TEXT NOT NULL DEFAULT '{}',
    duration_ms REAL
);

CREATE INDEX IF NOT EXISTS idx_trace_events_run
    ON trace_events(run_id, sequence);

CREATE TABLE IF NOT EXISTS analysis_results (
    analysis_id TEXT PRIMARY KEY,
    experiment_id TEXT NOT NULL REFERENCES experiments(experiment_id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    analyzer_version TEXT NOT NULL,
    resamples INTEGER NOT NULL,
    confidence_level REAL NOT NULL,
    seed INTEGER NOT NULL,
    status TEXT NOT NULL,
    verdict TEXT NOT NULL,
    verdict_label TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT '[]',
    task_count INTEGER NOT NULL DEFAULT 0,
    paired_task_count INTEGER NOT NULL DEFAULT 0,
    pair_count INTEGER NOT NULL DEFAULT 0,
    run_count INTEGER NOT NULL DEFAULT 0,
    layer1 TEXT NOT NULL DEFAULT '{}',
    layer2 TEXT NOT NULL DEFAULT '{}',
    reproducibility TEXT NOT NULL DEFAULT '{}',
    trace_fingerprint TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_analysis_experiment
    ON analysis_results(experiment_id, created_at);

-- 原始 Trace 是 append-only：Analyzer 只能读，不能改。
CREATE TRIGGER IF NOT EXISTS trace_events_no_update
BEFORE UPDATE ON trace_events BEGIN
    SELECT RAISE(ABORT, 'raw trace is append-only: analyzer must not modify it');
END;

-- 分析结果是派生数据，同样只追加不改写。
CREATE TRIGGER IF NOT EXISTS analysis_results_no_update
BEFORE UPDATE ON analysis_results BEGIN
    SELECT RAISE(ABORT, 'analysis results are append-only');
END;
"""


class CacheError(RuntimeError):
    """Debug Cache 使用方式错误（例如在只读连接上写）。"""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.code = "debug_cache_error"


# ----------------------------------------------------------------------
# 只读视图（Analyzer 唯一允许使用的入口）
# ----------------------------------------------------------------------
class TraceReader:
    """Debug Cache 的只读连接。

    Analyzer 只接受这个对象，它物理上无法写入：

    - SQLite 以 ``mode=ro`` 打开；
    - 连接上执行 ``PRAGMA query_only = ON``；
    - 本类不提供任何 INSERT / UPDATE / DELETE 方法。
    """

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path).resolve()
        if not self.path.exists():
            raise FileNotFoundError(f"Debug Cache 不存在: {self.path}")
        uri = f"file:{self.path.as_posix()}?mode=ro"
        self.connection = sqlite3.connect(uri, uri=True)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA query_only = ON")
        self.connection.execute("PRAGMA foreign_keys = ON")

    # -- 查询接口 ------------------------------------------------------
    def experiments(self) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT * FROM experiments ORDER BY created_at, experiment_id"
        ).fetchall()
        return [self._experiment_view(row) for row in rows]

    def experiment(self, experiment_id: str) -> dict[str, Any]:
        row = self.connection.execute(
            "SELECT * FROM experiments WHERE experiment_id = ?", (experiment_id,)
        ).fetchone()
        if row is None:
            raise KeyError(f"实验不存在: {experiment_id}")
        return self._experiment_view(row)

    def tasks(self, experiment_id: str) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT * FROM tasks WHERE experiment_id = ? ORDER BY task_id", (experiment_id,)
        ).fetchall()
        return [self._task_view(row) for row in rows]

    def task(self, experiment_id: str, task_id: str) -> dict[str, Any]:
        row = self.connection.execute(
            "SELECT * FROM tasks WHERE experiment_id = ? AND task_id = ?",
            (experiment_id, task_id),
        ).fetchone()
        if row is None:
            raise KeyError(f"任务卡不存在: {experiment_id}/{task_id}")
        return self._task_view(row)

    def runs(
        self,
        experiment_id: str,
        task_id: str | None = None,
        condition: str | None = None,
    ) -> list[dict[str, Any]]:
        sql = "SELECT * FROM runs WHERE experiment_id = ?"
        parameters: list[Any] = [experiment_id]
        if task_id is not None:
            sql += " AND task_id = ?"
            parameters.append(task_id)
        if condition is not None:
            sql += " AND condition = ?"
            parameters.append(condition)
        sql += " ORDER BY task_id, condition, attempt, start_time"
        rows = self.connection.execute(sql, parameters).fetchall()
        return [self._run_view(row) for row in rows]

    def run(self, run_id: str) -> dict[str, Any]:
        row = self.connection.execute(
            "SELECT * FROM runs WHERE run_id = ?", (run_id,)
        ).fetchone()
        if row is None:
            raise KeyError(f"运行不存在: {run_id}")
        return self._run_view(row)

    def events(self, run_id: str, limit: int | None = None) -> list[dict[str, Any]]:
        sql = "SELECT * FROM trace_events WHERE run_id = ? ORDER BY sequence"
        parameters: list[Any] = [run_id]
        if limit is not None:
            sql += " LIMIT ?"
            parameters.append(int(limit))
        rows = self.connection.execute(sql, parameters).fetchall()
        return [self._event_view(row) for row in rows]

    def event_counts(self, experiment_id: str) -> dict[str, int]:
        rows = self.connection.execute(
            "SELECT r.run_id AS run_id, COUNT(e.event_id) AS total "
            "FROM runs r LEFT JOIN trace_events e ON e.run_id = r.run_id "
            "WHERE r.experiment_id = ? GROUP BY r.run_id",
            (experiment_id,),
        ).fetchall()
        return {str(row["run_id"]): int(row["total"]) for row in rows}

    def trace_fingerprint(self, experiment_id: str) -> str:
        """原始 Trace 的内容指纹，用于证明 Analyzer 没有修改原始数据。"""

        import hashlib

        digest = hashlib.sha256()
        cursor = self.connection.execute(
            "SELECT e.event_id, e.run_id, e.sequence, e.event_type, e.source, e.payload "
            "FROM trace_events e JOIN runs r ON r.run_id = e.run_id "
            "WHERE r.experiment_id = ? ORDER BY e.event_rowid",
            (experiment_id,),
        )
        for event_id, run_id, sequence, event_type, source, payload in cursor:
            digest.update(
                f"{event_id}|{run_id}|{sequence}|{event_type}|{source}|{payload}\n".encode("utf-8")
            )
        return digest.hexdigest()

    def analyses(self, experiment_id: str) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT * FROM analysis_results WHERE experiment_id = ? ORDER BY created_at DESC, rowid DESC",
            (experiment_id,),
        ).fetchall()
        return [self._analysis_view(row) for row in rows]

    def latest_analysis(self, experiment_id: str) -> dict[str, Any] | None:
        rows = self.analyses(experiment_id)
        return rows[0] if rows else None

    def counts(self, experiment_id: str) -> dict[str, int]:
        task_count = self.connection.execute(
            "SELECT COUNT(*) FROM tasks WHERE experiment_id = ?", (experiment_id,)
        ).fetchone()[0]
        run_count = self.connection.execute(
            "SELECT COUNT(*) FROM runs WHERE experiment_id = ?", (experiment_id,)
        ).fetchone()[0]
        event_count = self.connection.execute(
            "SELECT COUNT(*) FROM trace_events e JOIN runs r ON r.run_id = e.run_id "
            "WHERE r.experiment_id = ?",
            (experiment_id,),
        ).fetchone()[0]
        analysis_count = self.connection.execute(
            "SELECT COUNT(*) FROM analysis_results WHERE experiment_id = ?", (experiment_id,)
        ).fetchone()[0]
        return {
            "tasks": int(task_count),
            "runs": int(run_count),
            "trace_events": int(event_count),
            "analyses": int(analysis_count),
        }

    def close(self) -> None:
        self.connection.close()

    def __enter__(self) -> "TraceReader":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    # -- 视图 ----------------------------------------------------------
    @staticmethod
    def _experiment_view(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["model_parameters"] = _load_json(data.get("model_parameters"), {})
        data["task_set"] = _load_json(data.get("task_set"), [])
        data["workspace_conditions"] = _load_json(
            data.get("workspace_conditions"), [Condition.BASELINE.value, Condition.WORKSPACE.value]
        )
        return data

    @staticmethod
    def _task_view(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        raw_plan = data.pop("reference_plan", None)
        data["reference_plan"] = _load_json(raw_plan, None) if raw_plan else None
        data["has_reference_plan"] = data["reference_plan"] is not None
        return data

    @staticmethod
    def _run_view(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["changed_files"] = _load_json(data.get("changed_files"), [])
        data["model_parameters"] = _load_json(data.get("model_parameters"), {})
        data["environment"] = _load_json(data.get("environment"), {})
        data["workspace_config"] = _load_json(data.get("workspace_config"), {})
        data["debug_config"] = _load_json(data.get("debug_config"), {})
        data["success"] = bool(data.get("success"))
        return data

    @staticmethod
    def _event_view(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["payload"] = _load_json(data.get("payload"), {})
        return data

    @staticmethod
    def _analysis_view(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["notes"] = _load_json(data.get("notes"), [])
        data["layer1"] = _load_json(data.get("layer1"), {})
        data["layer2"] = _load_json(data.get("layer2"), {})
        data["reproducibility"] = _load_json(data.get("reproducibility"), {})
        return data


# ----------------------------------------------------------------------
# 读写缓存
# ----------------------------------------------------------------------
class ExperimentCache:
    """Debug Cache 的读写入口（Runner / Debugger / Analyzer 存储结果用）。"""

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.path)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")
        self.connection.execute("PRAGMA journal_mode = WAL")
        self.connection.executescript(CACHE_SCHEMA)
        existing = self.connection.execute(
            "SELECT value FROM cache_metadata WHERE key = 'schema_version'"
        ).fetchone()
        if existing is not None and existing["value"] != CACHE_SCHEMA_VERSION:
            self.connection.close()
            raise CacheError(
                f"不支持的 Debug Cache schema 版本: {existing['value']}，"
                f"当前版本为 {CACHE_SCHEMA_VERSION}"
            )
        self.connection.execute(
            "INSERT OR IGNORE INTO cache_metadata(key, value) VALUES ('schema_version', ?)",
            (CACHE_SCHEMA_VERSION,),
        )
        self.connection.commit()

    # -- Reader --------------------------------------------------------
    def reader(self) -> TraceReader:
        """返回只读句柄；Analyzer 只能使用它。"""

        return TraceReader(self.path)

    @property
    def schema_version(self) -> str:
        row = self.connection.execute(
            "SELECT value FROM cache_metadata WHERE key = 'schema_version'"
        ).fetchone()
        return str(row["value"]) if row else ""

    # -- Experiment ----------------------------------------------------
    def create_experiment(self, experiment: Experiment) -> Experiment:
        self.connection.execute(
            "INSERT INTO experiments(experiment_id, name, description, created_at, model, "
            "model_parameters, repository, git_commit, task_set, workspace_conditions, "
            "repeat_count, status, seed) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                experiment.experiment_id,
                experiment.name,
                experiment.description,
                experiment.created_at,
                experiment.model,
                stable_json(experiment.model_parameters),
                experiment.repository,
                experiment.git_commit,
                stable_json(experiment.task_set),
                stable_json(experiment.workspace_conditions),
                experiment.repeat_count,
                experiment.status,
                experiment.seed,
            ),
        )
        self.connection.commit()
        return experiment

    def upsert_experiment(self, experiment: Experiment) -> Experiment:
        existing = self.connection.execute(
            "SELECT 1 FROM experiments WHERE experiment_id = ?", (experiment.experiment_id,)
        ).fetchone()
        if existing:
            raise CacheError(f"实验已存在: {experiment.experiment_id}")
        return self.create_experiment(experiment)

    def set_experiment_status(self, experiment_id: str, status: str) -> None:
        if status not in {item.value for item in ExperimentStatus}:
            raise ValueError(f"未知的实验状态: {status}")
        self.connection.execute(
            "UPDATE experiments SET status = ? WHERE experiment_id = ?", (status, experiment_id)
        )
        self.connection.commit()

    def update_experiment_fields(self, experiment_id: str, **fields: Any) -> None:
        allowed = {"description", "model", "model_parameters", "repository", "git_commit",
                   "task_set", "workspace_conditions", "repeat_count", "seed"}
        unknown = set(fields) - allowed
        if unknown:
            raise ValueError(f"不允许修改的实验字段: {sorted(unknown)}")
        if not fields:
            return
        assignments = []
        values: list[Any] = []
        for key, value in fields.items():
            assignments.append(f"{key} = ?")
            values.append(stable_json(value) if key in {"model_parameters", "task_set",
                                                        "workspace_conditions"} else value)
        values.append(experiment_id)
        self.connection.execute(
            f"UPDATE experiments SET {', '.join(assignments)} WHERE experiment_id = ?", values
        )
        self.connection.commit()

    # -- Task ----------------------------------------------------------
    def create_task(self, task: TaskCard) -> TaskCard:
        self.connection.execute(
            "INSERT INTO tasks(task_id, experiment_id, title, prompt, prompt_hash, "
            "acceptance_criteria, repository, \"commit\", category, difficulty, created_at, reference_plan) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                task.task_id,
                task.experiment_id,
                task.title,
                task.prompt,
                task.prompt_hash,
                task.acceptance_criteria,
                task.repository,
                task.commit,
                task.category,
                task.difficulty,
                task.created_at,
                stable_json(task.reference_plan) if task.reference_plan is not None else None,
            ),
        )
        self.connection.commit()
        return task

    # -- Run -----------------------------------------------------------
    def create_run(self, run: AgentRun) -> AgentRun:
        self.connection.execute(
            "INSERT INTO runs(run_id, experiment_id, task_id, condition, model, attempt, seed, "
            "git_commit, prompt_hash, start_time, end_time, duration_ms, input_tokens, output_tokens, "
            "total_tokens, tool_calls, steps, success, failure_reason, changed_files, test_result, cost, "
            "model_parameters, environment, workspace_config, debug_config, trace_event_count, final_message) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                run.run_id,
                run.experiment_id,
                run.task_id,
                run.condition,
                run.model,
                run.attempt,
                run.seed,
                run.git_commit,
                run.prompt_hash,
                run.start_time,
                run.end_time,
                run.duration_ms,
                run.input_tokens,
                run.output_tokens,
                run.total_tokens,
                run.tool_calls,
                run.steps,
                1 if run.success else 0,
                run.failure_reason,
                stable_json(run.changed_files),
                run.test_result,
                run.cost,
                stable_json(run.model_parameters),
                stable_json(run.environment),
                stable_json(run.workspace_config),
                stable_json(run.debug_config),
                run.trace_event_count,
                run.final_message,
            ),
        )
        self.connection.commit()
        return run

    # -- Trace ---------------------------------------------------------
    def update_run_trace_count(self, run_id: str, count: int) -> None:
        """回填该 Run 实际写入的 Trace 事件数。

        只有这一列允许在 Run 落盘后更新；Run 的测量值本身保持一次写入。
        """

        self.connection.execute(
            "UPDATE runs SET trace_event_count = ? WHERE run_id = ?", (int(count), run_id)
        )
        self.connection.commit()

    def append_events(self, events: Iterable[TraceEvent]) -> int:
        rows = list(events)
        if not rows:
            return 0
        self.connection.executemany(
            "INSERT OR IGNORE INTO trace_events(event_id, run_id, sequence, timestamp, "
            "event_type, source, payload, duration_ms) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    event.event_id,
                    event.run_id,
                    event.sequence,
                    event.timestamp,
                    event.event_type,
                    event.source,
                    stable_json(event.payload),
                    event.duration_ms,
                )
                for event in rows
            ],
        )
        self.connection.commit()
        return len(rows)

    # -- Analysis ------------------------------------------------------
    def save_analysis(self, result: AnalysisResult) -> AnalysisResult:
        self.connection.execute(
            "INSERT INTO analysis_results(analysis_id, experiment_id, created_at, analyzer_version, "
            "resamples, confidence_level, seed, status, verdict, verdict_label, notes, task_count, "
            "paired_task_count, pair_count, run_count, layer1, layer2, reproducibility, trace_fingerprint) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                result.analysis_id,
                result.experiment_id,
                result.created_at,
                result.analyzer_version,
                result.resamples,
                result.confidence_level,
                result.seed,
                result.status,
                result.verdict,
                result.verdict_label,
                stable_json(result.notes),
                result.task_count,
                result.paired_task_count,
                result.pair_count,
                result.run_count,
                stable_json(result.layer1),
                stable_json(result.layer2),
                stable_json(result.reproducibility),
                result.trace_fingerprint,
            ),
        )
        self.connection.commit()
        return result

    # -- 删除与导出 ----------------------------------------------------
    def delete_experiment(self, experiment_id: str) -> dict[str, int]:
        """删除一个实验的全部实验数据（Task / Run / Trace / Analysis）。

        这是唯一允许移除原始 Trace 的路径；Analyzer 使用的 ``TraceReader``
        物理上无法执行该操作。
        """

        counts = self.reader_counts(experiment_id)
        cursor = self.connection.execute(
            "DELETE FROM experiments WHERE experiment_id = ?", (experiment_id,)
        )
        self.connection.commit()
        if cursor.rowcount == 0:
            raise KeyError(f"实验不存在: {experiment_id}")
        return counts

    def reader_counts(self, experiment_id: str) -> dict[str, int]:
        with self.reader() as reader:
            return reader.counts(experiment_id)

    def export_experiment(self, experiment_id: str, include_trace: bool = True) -> dict[str, Any]:
        with self.reader() as reader:
            payload: dict[str, Any] = {
                "exported_at": utc_now(),
                "cache_schema_version": self.schema_version,
                "experiment": reader.experiment(experiment_id),
                "tasks": reader.tasks(experiment_id),
                "runs": reader.runs(experiment_id),
                "analyses": reader.analyses(experiment_id),
                "trace_fingerprint": reader.trace_fingerprint(experiment_id),
            }
            if include_trace:
                payload["trace_events"] = {
                    run["run_id"]: reader.events(run["run_id"]) for run in payload["runs"]
                }
            return payload

    def close(self) -> None:
        self.connection.close()

    def __enter__(self) -> "ExperimentCache":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


def _load_json(raw: Any, default: Any) -> Any:
    if raw is None or raw == "":
        return default
    if isinstance(raw, (dict, list)):
        return raw
    try:
        return json.loads(str(raw))
    except (TypeError, ValueError):
        return default


def sequence_events(run_id: str, raw_events: Sequence[dict[str, Any]]) -> list[TraceEvent]:
    """把外部（例如子进程）上报的事件规范化为带连续序号的 TraceEvent。"""

    events: list[TraceEvent] = []
    for index, item in enumerate(raw_events, start=1):
        events.append(TraceEvent(
            event_id=str(item.get("event_id") or new_id("E")),
            run_id=run_id,
            sequence=int(item.get("sequence") or index),
            timestamp=str(item.get("timestamp") or utc_now()),
            event_type=str(item.get("event_type") or "Error"),
            source=str(item.get("source") or "tool"),
            payload=dict(item.get("payload") or {}),
            duration_ms=item.get("duration_ms"),
        ))
    return events
