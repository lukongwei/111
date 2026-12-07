"""Filesystem Index 的 SQLite 存储层。

数据库层只负责持久化和事务，不负责遍历文件系统或推断移动关系。
"""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import sqlite3
from typing import Iterator


#: semantic_relations 的建表语句单独成常量：v9 迁移（加 generation）要原样重建这张表，
#: 两处必须用同一份 DDL，避免定义漂移。
SEMANTIC_RELATIONS_DDL = """CREATE TABLE IF NOT EXISTS semantic_relations (
    relation_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_type TEXT NOT NULL CHECK (source_type IN ('problem', 'goal', 'module', 'implementation')),
    source_id TEXT NOT NULL,
    relation_type TEXT NOT NULL,
    target_type TEXT NOT NULL CHECK (target_type IN ('problem', 'goal', 'module', 'implementation')),
    target_id TEXT NOT NULL,
    rationale TEXT NOT NULL CHECK (length(trim(rationale)) > 0),
    reason_trigger TEXT NOT NULL CHECK (length(trim(reason_trigger)) > 0),
    reason_gap TEXT NOT NULL CHECK (length(trim(reason_gap)) > 0),
    reason_response TEXT NOT NULL CHECK (length(trim(reason_response)) > 0),
    provenance TEXT NOT NULL CHECK (provenance IN ('Human', 'AI', 'System')),
    state TEXT NOT NULL CHECK (state IN ('proposed', 'active', 'modified', 'deprecated')),
    supersedes_relation_id INTEGER REFERENCES semantic_relations(relation_id),
    created_at TEXT NOT NULL,
    created_by TEXT NOT NULL,
    --: 同一条边的第几代（v9）。append-only 下"退休→复活→再退休"靠它区分，
    --: 否则 UNIQUE(..., state) 会挡住第二条 active 或第二条 deprecated 行。
    generation INTEGER NOT NULL DEFAULT 0,
    UNIQUE(source_type, source_id, relation_type, target_type, target_id, state, generation)
);"""


SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS metadata (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS counters (
    name TEXT PRIMARY KEY,
    next_value INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
    project_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    root_path TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS files (
    file_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(project_id),
    current_path TEXT NOT NULL,
    file_name TEXT NOT NULL,
    parent_path TEXT NOT NULL,
    file_type TEXT,
    language TEXT,
    size INTEGER NOT NULL,
    content_hash TEXT NOT NULL,
    modified_time_ns INTEGER NOT NULL,
    change_time_ns INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('active', 'deleted')),
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    deleted_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_files_project_status
    ON files(project_id, status);
CREATE UNIQUE INDEX IF NOT EXISTS idx_files_active_path
    ON files(project_id, current_path) WHERE status = 'active';

CREATE TABLE IF NOT EXISTS file_paths (
    file_id TEXT NOT NULL REFERENCES files(file_id),
    relative_path TEXT NOT NULL,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    is_current INTEGER NOT NULL CHECK (is_current IN (0, 1)),
    PRIMARY KEY (file_id, relative_path)
);

CREATE INDEX IF NOT EXISTS idx_file_paths_project_path
    ON file_paths(relative_path);

CREATE TABLE IF NOT EXISTS directories (
    directory_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(project_id),
    relative_path TEXT NOT NULL,
    parent_path TEXT NOT NULL,
    name TEXT NOT NULL,
    depth INTEGER NOT NULL,
    UNIQUE (project_id, relative_path)
);

CREATE TABLE IF NOT EXISTS index_runs (
    run_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(project_id),
    started_at TEXT NOT NULL,
    completed_at TEXT,
    status TEXT NOT NULL CHECK (status IN ('running', 'completed', 'failed')),
    scanned_count INTEGER NOT NULL DEFAULT 0,
    added_count INTEGER NOT NULL DEFAULT 0,
    changed_count INTEGER NOT NULL DEFAULT 0,
    moved_count INTEGER NOT NULL DEFAULT 0,
    deleted_count INTEGER NOT NULL DEFAULT 0,
    hash_recomputed_count INTEGER NOT NULL DEFAULT 0,
    error_message TEXT
);

CREATE TABLE IF NOT EXISTS scan_warnings (
    warning_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL REFERENCES index_runs(run_id),
    warning_type TEXT NOT NULL,
    relative_path TEXT,
    detail TEXT NOT NULL
);

CREATE VIRTUAL TABLE IF NOT EXISTS file_text_fts USING fts5(
    project_id UNINDEXED,
    file_id UNINDEXED,
    relative_path,
    content,
    tokenize = 'unicode61'
);

CREATE TABLE IF NOT EXISTS symbols (
    symbol_id TEXT PRIMARY KEY,
    file_id TEXT NOT NULL REFERENCES files(file_id),
    project_id TEXT NOT NULL REFERENCES projects(project_id),
    parent_symbol_id TEXT REFERENCES symbols(symbol_id),
    name TEXT NOT NULL,
    qualified_name TEXT NOT NULL,
    kind TEXT NOT NULL,
    language TEXT NOT NULL,
    start_line INTEGER NOT NULL,
    end_line INTEGER NOT NULL,
    signature TEXT,
    docstring TEXT,
    UNIQUE(file_id, qualified_name, kind, start_line)
);

CREATE INDEX IF NOT EXISTS idx_symbols_project_name
    ON symbols(project_id, qualified_name);
CREATE INDEX IF NOT EXISTS idx_symbols_file
    ON symbols(file_id);

CREATE TABLE IF NOT EXISTS relations (
    relation_id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id TEXT NOT NULL REFERENCES projects(project_id),
    source_type TEXT NOT NULL,
    source_id TEXT NOT NULL,
    relation_type TEXT NOT NULL,
    target_type TEXT NOT NULL,
    target_id TEXT NOT NULL,
    confidence TEXT NOT NULL DEFAULT 'deterministic',
    UNIQUE(source_type, source_id, relation_type, target_type, target_id)
);

CREATE INDEX IF NOT EXISTS idx_relations_source
    ON relations(project_id, source_type, source_id, relation_type);
CREATE INDEX IF NOT EXISTS idx_relations_target
    ON relations(project_id, target_type, target_id, relation_type);

CREATE TABLE IF NOT EXISTS operation_log (
    operation_id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    agent TEXT NOT NULL,
    project_id TEXT,
    action TEXT NOT NULL,
    target TEXT,
    reason TEXT,
    result TEXT NOT NULL,
    detail TEXT
);

CREATE TABLE IF NOT EXISTS token_audit (
    audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    agent TEXT NOT NULL,
    project_id TEXT,
    task TEXT,
    purpose TEXT NOT NULL,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    cache_tokens INTEGER NOT NULL DEFAULT 0,
    total_tokens INTEGER NOT NULL DEFAULT 0,
    context_sources TEXT NOT NULL DEFAULT '[]',
    result TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS decision_log (
    decision_id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    project_id TEXT,
    decision TEXT NOT NULL,
    reason TEXT NOT NULL,
    alternatives TEXT NOT NULL,
    uncertainty TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS change_log (
    change_id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    project_id TEXT,
    task TEXT,
    file_path TEXT NOT NULL,
    before_hash TEXT,
    after_hash TEXT,
    test_result TEXT NOT NULL,
    decision_id INTEGER,
    FOREIGN KEY(decision_id) REFERENCES decision_log(decision_id)
);

CREATE TABLE IF NOT EXISTS gateway_usage (
    session_id TEXT NOT NULL,
    project_id TEXT NOT NULL REFERENCES projects(project_id),
    request_count INTEGER NOT NULL DEFAULT 0,
    read_count INTEGER NOT NULL DEFAULT 0,
    token_count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(session_id, project_id)
);

CREATE TABLE IF NOT EXISTS gateway_sessions (
    session_id TEXT PRIMARY KEY,
    max_total_tokens INTEGER NOT NULL,
    max_files INTEGER NOT NULL,
    max_read_operations INTEGER NOT NULL,
    max_single_file_tokens INTEGER NOT NULL,
    max_request_count INTEGER NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS gateway_file_usage (
    session_id TEXT NOT NULL,
    project_id TEXT NOT NULL REFERENCES projects(project_id),
    file_id TEXT NOT NULL REFERENCES files(file_id),
    PRIMARY KEY(session_id, project_id, file_id)
);

-- 任务级工作集：记录"这一段内容本任务已经给过"，重复请求只回指针不回正文。
-- 只有显式带 session 的请求会写这张表（控制台 UI 不受影响）。
CREATE TABLE IF NOT EXISTS gateway_deliveries (
    session_id TEXT NOT NULL,
    project_id TEXT NOT NULL,
    object_id TEXT NOT NULL,
    range_key TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    delivered_seq INTEGER NOT NULL,
    delivered_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY(session_id, project_id, object_id, range_key, content_hash)
);

CREATE TABLE IF NOT EXISTS semantic_problems (
    problem_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    definition TEXT NOT NULL,
    formalization TEXT NOT NULL,
    constraints TEXT NOT NULL,
    provenance TEXT NOT NULL CHECK (provenance = 'Human'),
    state TEXT NOT NULL CHECK (state IN ('proposed', 'active', 'modified', 'deprecated')),
    created_at TEXT NOT NULL,
    created_by TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS semantic_goals (
    goal_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    provenance TEXT NOT NULL CHECK (provenance IN ('Human', 'AI', 'System')),
    state TEXT NOT NULL CHECK (state IN ('proposed', 'active', 'modified', 'deprecated')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    created_by TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS semantic_modules (
    module_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    function TEXT NOT NULL,
    primary_goal_id TEXT NOT NULL REFERENCES semantic_goals(goal_id),
    provenance TEXT NOT NULL CHECK (provenance IN ('Human', 'AI', 'System')),
    state TEXT NOT NULL CHECK (state IN ('proposed', 'active', 'modified', 'deprecated')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    created_by TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS semantic_implementations (
    implementation_id TEXT PRIMARY KEY,
    reference_type TEXT NOT NULL CHECK (reference_type IN ('file', 'symbol', 'runtime', 'other')),
    reference_id TEXT NOT NULL,
    project_id TEXT REFERENCES projects(project_id),
    observed_meaning TEXT NOT NULL,
    provenance TEXT NOT NULL CHECK (provenance = 'System'),
    state TEXT NOT NULL CHECK (state IN ('proposed', 'active', 'modified', 'deprecated')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    created_by TEXT NOT NULL
);

""" + SEMANTIC_RELATIONS_DDL + """

CREATE INDEX IF NOT EXISTS idx_semantic_relations_source
    ON semantic_relations(source_type, source_id, relation_type);
CREATE INDEX IF NOT EXISTS idx_semantic_relations_target
    ON semantic_relations(target_type, target_id, relation_type);

CREATE TABLE IF NOT EXISTS semantic_annotations (
    annotation_id INTEGER PRIMARY KEY AUTOINCREMENT,
    object_type TEXT NOT NULL CHECK (object_type IN ('problem', 'goal', 'module', 'implementation')),
    object_id TEXT NOT NULL,
    meaning TEXT NOT NULL,
    engineering_problem TEXT NOT NULL DEFAULT '',
    engineering_goal TEXT NOT NULL DEFAULT '',
    mathematical_problem TEXT NOT NULL DEFAULT '',
    origin_type TEXT NOT NULL,
    origin_id TEXT,
    reason_trigger TEXT NOT NULL DEFAULT '',
    reason_gap TEXT NOT NULL DEFAULT '',
    reason_response TEXT NOT NULL DEFAULT '',
    provenance TEXT NOT NULL CHECK (provenance IN ('Human', 'AI', 'System')),
    state TEXT NOT NULL CHECK (state IN ('proposed', 'active', 'modified', 'deprecated')),
    created_at TEXT NOT NULL,
    created_by TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_semantic_annotations_object
    ON semantic_annotations(object_type, object_id, state);

CREATE TABLE IF NOT EXISTS semantic_tags (
    tag_id INTEGER PRIMARY KEY AUTOINCREMENT,
    object_type TEXT NOT NULL CHECK (object_type IN ('problem', 'goal', 'module', 'implementation')),
    object_id TEXT NOT NULL,
    tag TEXT NOT NULL CHECK (length(trim(tag)) > 0),
    rationale TEXT NOT NULL DEFAULT '',
    provenance TEXT NOT NULL CHECK (provenance IN ('Human', 'AI', 'System')),
    actor TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('active', 'deprecated')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_semantic_tags_object
    ON semantic_tags(object_type, object_id, state);
CREATE INDEX IF NOT EXISTS idx_semantic_tags_tag
    ON semantic_tags(tag);
CREATE UNIQUE INDEX IF NOT EXISTS idx_semantic_tags_active_unique
    ON semantic_tags(object_type, object_id, tag) WHERE state = 'active';

CREATE TABLE IF NOT EXISTS semantic_history (
    history_id INTEGER PRIMARY KEY AUTOINCREMENT,
    object_type TEXT NOT NULL,
    object_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    event_type TEXT NOT NULL,
    snapshot TEXT NOT NULL,
    provenance TEXT NOT NULL CHECK (provenance IN ('Human', 'AI', 'System')),
    actor TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(object_type, object_id, version)
);

CREATE TABLE IF NOT EXISTS semantic_drift (
    drift_id INTEGER PRIMARY KEY AUTOINCREMENT,
    implementation_id TEXT NOT NULL REFERENCES semantic_implementations(implementation_id),
    declared_meaning TEXT NOT NULL,
    observed_meaning TEXT NOT NULL,
    evidence TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('review_required', 'accepted', 'rejected')),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS module_tasks (
    task_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(project_id),
    module_id TEXT NOT NULL,
    actor TEXT NOT NULL,
    task_text TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('open', 'completed', 'rejected')),
    semantic_hash_before TEXT NOT NULL,
    baseline_json TEXT NOT NULL,
    context_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS module_evidence (
    evidence_id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id TEXT NOT NULL REFERENCES module_tasks(task_id),
    evidence_type TEXT NOT NULL,
    file_path TEXT,
    before_hash TEXT,
    after_hash TEXT,
    test_result TEXT,
    payload TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS module_checkpoints (
    checkpoint_id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id TEXT NOT NULL REFERENCES module_tasks(task_id),
    project_id TEXT NOT NULL REFERENCES projects(project_id),
    module_id TEXT NOT NULL,
    baseline_json TEXT NOT NULL,
    current_json TEXT NOT NULL,
    semantic_hash_before TEXT NOT NULL,
    semantic_hash_after TEXT NOT NULL,
    drift_detected INTEGER NOT NULL CHECK (drift_detected IN (0, 1)),
    status TEXT NOT NULL CHECK (status IN ('review_required', 'accepted', 'rejected')),
    evidence_summary TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_module_tasks_project
    ON module_tasks(project_id, created_at);
CREATE INDEX IF NOT EXISTS idx_module_evidence_task
    ON module_evidence(task_id, evidence_id);
CREATE INDEX IF NOT EXISTS idx_module_checkpoints_task
    ON module_checkpoints(task_id, checkpoint_id);

CREATE TABLE IF NOT EXISTS semantic_project_objects (
    project_id TEXT NOT NULL REFERENCES projects(project_id),
    object_type TEXT NOT NULL CHECK (object_type IN ('problem', 'goal', 'module', 'implementation')),
    object_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY(project_id, object_type, object_id)
);

CREATE INDEX IF NOT EXISTS idx_semantic_project_objects_object
    ON semantic_project_objects(object_type, object_id);

CREATE TRIGGER IF NOT EXISTS semantic_problem_no_update
BEFORE UPDATE ON semantic_problems BEGIN SELECT RAISE(ABORT, 'mathematical problem requires human confirmation'); END;
CREATE TRIGGER IF NOT EXISTS semantic_problem_no_delete
BEFORE DELETE ON semantic_problems BEGIN SELECT RAISE(ABORT, 'mathematical problem history is immutable'); END;
CREATE TRIGGER IF NOT EXISTS semantic_history_no_update
BEFORE UPDATE ON semantic_history BEGIN SELECT RAISE(ABORT, 'semantic history is append-only'); END;
CREATE TRIGGER IF NOT EXISTS semantic_history_no_delete
BEFORE DELETE ON semantic_history BEGIN SELECT RAISE(ABORT, 'semantic history is append-only'); END;
CREATE TRIGGER IF NOT EXISTS semantic_relations_no_update
BEFORE UPDATE ON semantic_relations BEGIN SELECT RAISE(ABORT, 'semantic relations are append-only'); END;
CREATE TRIGGER IF NOT EXISTS semantic_relations_no_delete
BEFORE DELETE ON semantic_relations BEGIN SELECT RAISE(ABORT, 'semantic relations are append-only'); END;
CREATE TRIGGER IF NOT EXISTS semantic_tags_no_delete
BEFORE DELETE ON semantic_tags BEGIN SELECT RAISE(ABORT, 'semantic tags are append-only; deprecate instead'); END;
CREATE TRIGGER IF NOT EXISTS semantic_annotations_no_delete
BEFORE DELETE ON semantic_annotations BEGIN SELECT RAISE(ABORT, 'semantic annotations are append-only; deprecate instead'); END;

CREATE TRIGGER IF NOT EXISTS operation_log_no_update
BEFORE UPDATE ON operation_log BEGIN SELECT RAISE(ABORT, 'append-only audit'); END;
CREATE TRIGGER IF NOT EXISTS operation_log_no_delete
BEFORE DELETE ON operation_log BEGIN SELECT RAISE(ABORT, 'append-only audit'); END;
CREATE TRIGGER IF NOT EXISTS decision_log_no_update
BEFORE UPDATE ON decision_log BEGIN SELECT RAISE(ABORT, 'append-only audit'); END;
CREATE TRIGGER IF NOT EXISTS decision_log_no_delete
BEFORE DELETE ON decision_log BEGIN SELECT RAISE(ABORT, 'append-only audit'); END;
CREATE TRIGGER IF NOT EXISTS change_log_no_update
BEFORE UPDATE ON change_log BEGIN SELECT RAISE(ABORT, 'append-only audit'); END;
CREATE TRIGGER IF NOT EXISTS change_log_no_delete
BEFORE DELETE ON change_log BEGIN SELECT RAISE(ABORT, 'append-only audit'); END;
CREATE TRIGGER IF NOT EXISTS token_audit_no_update
BEFORE UPDATE ON token_audit BEGIN SELECT RAISE(ABORT, 'append-only audit'); END;
CREATE TRIGGER IF NOT EXISTS token_audit_no_delete
BEFORE DELETE ON token_audit BEGIN SELECT RAISE(ABORT, 'append-only audit'); END;

CREATE TABLE IF NOT EXISTS workspace_actors (
    actor TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('Human', 'AI', 'System')),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS workspace_commands (
    command_id TEXT PRIMARY KEY,
    project_id TEXT,
    actor TEXT NOT NULL,
    operation TEXT NOT NULL,
    target_type TEXT,
    target_id TEXT,
    parameters TEXT NOT NULL,
    reason TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('accepted', 'rejected')),
    error TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_workspace_commands_project
    ON workspace_commands(project_id, created_at);
CREATE INDEX IF NOT EXISTS idx_workspace_commands_status
    ON workspace_commands(status);

CREATE TABLE IF NOT EXISTS workspace_events (
    event_id TEXT PRIMARY KEY,
    command_id TEXT NOT NULL,
    project_id TEXT,
    event_type TEXT NOT NULL,
    actor TEXT NOT NULL,
    object_type TEXT,
    object_id TEXT,
    payload TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_workspace_events_project
    ON workspace_events(project_id, created_at);
CREATE INDEX IF NOT EXISTS idx_workspace_events_object
    ON workspace_events(object_type, object_id);

CREATE TABLE IF NOT EXISTS workspace_ownership (
    ownership_id INTEGER PRIMARY KEY AUTOINCREMENT,
    object_type TEXT NOT NULL CHECK (object_type IN ('goal', 'module', 'implementation')),
    object_id TEXT NOT NULL,
    owner TEXT NOT NULL,
    previous_owner TEXT,
    assigned_by TEXT NOT NULL,
    reason TEXT NOT NULL,
    command_id TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_workspace_ownership_object
    ON workspace_ownership(object_type, object_id, ownership_id);

CREATE TRIGGER IF NOT EXISTS workspace_commands_no_update
BEFORE UPDATE ON workspace_commands BEGIN SELECT RAISE(ABORT, 'workspace commands are append-only'); END;
CREATE TRIGGER IF NOT EXISTS workspace_commands_no_delete
BEFORE DELETE ON workspace_commands BEGIN SELECT RAISE(ABORT, 'workspace commands are append-only'); END;
CREATE TRIGGER IF NOT EXISTS workspace_events_no_update
BEFORE UPDATE ON workspace_events BEGIN SELECT RAISE(ABORT, 'workspace events are append-only'); END;
CREATE TRIGGER IF NOT EXISTS workspace_events_no_delete
BEFORE DELETE ON workspace_events BEGIN SELECT RAISE(ABORT, 'workspace events are append-only'); END;
CREATE TRIGGER IF NOT EXISTS workspace_ownership_no_update
BEFORE UPDATE ON workspace_ownership BEGIN SELECT RAISE(ABORT, 'workspace ownership is append-only'); END;
CREATE TRIGGER IF NOT EXISTS workspace_ownership_no_delete
BEFORE DELETE ON workspace_ownership BEGIN SELECT RAISE(ABORT, 'workspace ownership is append-only'); END;

CREATE TABLE IF NOT EXISTS agent_sessions (
    session_id TEXT PRIMARY KEY,
    agent TEXT NOT NULL,
    project_id TEXT,
    policy_mode TEXT NOT NULL,
    metadata TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_agent_sessions_agent
    ON agent_sessions(agent, created_at);

CREATE TABLE IF NOT EXISTS agent_behavior_log (
    behavior_id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES agent_sessions(session_id),
    agent TEXT NOT NULL,
    project_id TEXT,
    policy_mode TEXT NOT NULL,
    interface TEXT NOT NULL DEFAULT 'http',
    action TEXT NOT NULL,
    arguments TEXT NOT NULL,
    result_summary TEXT NOT NULL,
    status TEXT NOT NULL,
    error TEXT,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    workspace_command_id TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_agent_behavior_session
    ON agent_behavior_log(session_id, created_at);
CREATE INDEX IF NOT EXISTS idx_agent_behavior_project
    ON agent_behavior_log(project_id, created_at);
CREATE INDEX IF NOT EXISTS idx_agent_behavior_created
    ON agent_behavior_log(created_at);
CREATE INDEX IF NOT EXISTS idx_agent_behavior_action
    ON agent_behavior_log(action, created_at);

CREATE TRIGGER IF NOT EXISTS agent_behavior_log_no_update
BEFORE UPDATE ON agent_behavior_log BEGIN SELECT RAISE(ABORT, 'agent behavior log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS agent_behavior_log_no_delete
BEFORE DELETE ON agent_behavior_log BEGIN SELECT RAISE(ABORT, 'agent behavior log is append-only'); END;
"""

SCHEMA_VERSION = "9"


class IndexDatabase:
    """SQLite 连接和最小事务 API。"""

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Dashboard requests use separate connections on separate HTTP threads.
        # Wait for concurrent writers instead of failing immediately with
        # "database is locked" while a scan or index update is in progress.
        self.connection = sqlite3.connect(self.path, timeout=30)
        self.connection.row_factory = sqlite3.Row
        self._savepoint_sequence = 0
        self.connection.execute("PRAGMA busy_timeout = 30000")
        self.connection.execute("PRAGMA foreign_keys = ON")
        self.connection.execute("PRAGMA journal_mode = WAL")
        self.connection.executescript(SCHEMA)
        self._ensure_relation_generation()
        existing_version = self.connection.execute(
            "SELECT value FROM metadata WHERE key = 'schema_version'"
        ).fetchone()
        if existing_version is not None and existing_version["value"] in {"2", "3", "4", "5", "6", "7", "8"}:
            self.connection.execute(
                "UPDATE metadata SET value = ? WHERE key = 'schema_version'", (SCHEMA_VERSION,)
            )
            existing_version = None
        if existing_version is not None and existing_version["value"] != SCHEMA_VERSION:
            self.connection.close()
            raise RuntimeError(
                f"不支持的 Index schema 版本: {existing_version['value']}，"
                f"当前版本为 {SCHEMA_VERSION}"
            )
        self.connection.execute(
            "INSERT OR IGNORE INTO metadata(key, value) VALUES ('schema_version', ?)",
            (SCHEMA_VERSION,),
        )
        self.connection.commit()
        self.connection.set_authorizer(self._authorize_audit_tables)

    def _ensure_relation_generation(self) -> None:
        """v8 → v9：给 ``semantic_relations`` 加 ``generation``。

        为什么需要：append-only 语义下"退休" = 追加一条 deprecated 行，旧行仍是 active；
        旧唯一键 ``UNIQUE(..., state)`` 因此让同一条边最多只有一条 active、一条 deprecated，
        "退休→代码回滚→重新派生"时插不进第二条 active。把 generation 加进唯一键后，
        每一代各占一行，历史完整保留，循环也能走通。
        """

        columns = {row[1] for row in self.connection.execute("PRAGMA table_info(semantic_relations)")}
        if not columns or "generation" in columns:
            return
        self.connection.execute("PRAGMA foreign_keys = OFF")
        try:
            self.connection.executescript(
                "BEGIN;\n"
                "ALTER TABLE semantic_relations RENAME TO semantic_relations_v8;\n"
                + SEMANTIC_RELATIONS_DDL + ";\n"
                "INSERT INTO semantic_relations("
                "relation_id, source_type, source_id, relation_type, target_type, target_id, "
                "rationale, reason_trigger, reason_gap, reason_response, provenance, state, "
                "supersedes_relation_id, created_at, created_by, generation) "
                "SELECT relation_id, source_type, source_id, relation_type, target_type, target_id, "
                "rationale, reason_trigger, reason_gap, reason_response, provenance, state, "
                "supersedes_relation_id, created_at, created_by, 0 FROM semantic_relations_v8;\n"
                "DROP TABLE semantic_relations_v8;\n"
                "COMMIT;\n"
            )
        finally:
            self.connection.execute("PRAGMA foreign_keys = ON")
        # 改名把旧触发器带走了，重建索引与触发器。
        self.connection.executescript(SCHEMA)

    @staticmethod
    def _authorize_audit_tables(
        action: int, arg1: str | None, arg2: str | None,
        database: str | None, trigger: str | None,
    ) -> int:
        """在本连接上禁止审计表 UPDATE/DELETE；INSERT 仍由审计写入器使用。"""

        if action in {sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE} and arg1 in {
            "operation_log", "decision_log", "change_log", "token_audit",
            "workspace_commands", "workspace_events", "workspace_ownership",
            "agent_behavior_log",
        }:
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Provide an explicit transaction; nested calls use savepoints."""

        if self.connection.in_transaction:
            self._savepoint_sequence += 1
            name = f"idx_sp_{self._savepoint_sequence}"
            self.connection.execute(f"SAVEPOINT {name}")
            try:
                yield self.connection
            except Exception:
                self.connection.execute(f"ROLLBACK TO SAVEPOINT {name}")
                self.connection.execute(f"RELEASE SAVEPOINT {name}")
                raise
            else:
                self.connection.execute(f"RELEASE SAVEPOINT {name}")
            return
        self.connection.execute("BEGIN")
        try:
            yield self.connection
        except Exception:
            self.connection.rollback()
            raise
        else:
            self.connection.commit()

    def close(self) -> None:
        self.connection.close()

    def __enter__(self) -> "IndexDatabase":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

