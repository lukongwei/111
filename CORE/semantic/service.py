"""Semantic Layer v0.1 的持久化服务。

本服务记录 Problem、Goal、Module、Implementation 及其解释性关系、标签和注释。
它不做 Goal 优化、冲突消解、必要性判断或自动修改 Mathematical Problem。
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import re
from typing import Any

from CORE.index.database import IndexDatabase
from .models import SemanticObject, SemanticRelation


OBJECT_TYPES = {"problem", "goal", "module", "implementation"}
PROVENANCE = {"Human", "AI", "System"}
STATES = {"proposed", "active", "modified", "deprecated"}
TABLES = {
    "problem": "semantic_problems",
    "goal": "semantic_goals",
    "module": "semantic_modules",
    "implementation": "semantic_implementations",
}
ID_COLUMNS = {
    "problem": "problem_id",
    "goal": "goal_id",
    "module": "module_id",
    "implementation": "implementation_id",
}
SEARCH_COLUMNS = {
    "problem": ("title", "definition", "formalization", "constraints"),
    "goal": ("title", "description"),
    "module": ("name", "function"),
    "implementation": ("observed_meaning", "reference_id"),
}
RELATION_SHAPES = {
    ("problem", "derives", "goal"),
    ("module", "implements", "goal"),
    ("module", "realized_by", "implementation"),
    ("goal", "conflict", "goal"),
    # 工程结构表达：模块之间的真实依赖与共享数据。
    # 没有这两条，Agent 就无法把「这个模块依赖谁」写进语义层，
    # 而架构上下文恰恰主要靠它们回答「改这里会影响什么」。
    ("module", "depends_on", "module"),
    ("module", "shares_data_with", "module"),
}
_ASCII_WORD = re.compile(r"[a-z0-9_]+")
_CJK_RUN = re.compile(r"[\u3400-\u9fff]+")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _required_text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} 不能为空")
    return value.strip()


def _normalize(text: Any) -> str:
    """Lowercase and drop whitespace/punctuation so Chinese substrings still match."""

    if not isinstance(text, str):
        return ""
    return re.sub(r"[^\w\u3400-\u9fff]+", "", text).lower()


def _search_terms(text: str) -> list[str]:
    """Generate deterministic ASCII words plus Chinese bi-grams."""

    terms: list[str] = []
    for run in _CJK_RUN.findall(text):
        if len(run) <= 1:
            terms.append(run)
        else:
            terms.extend(run[index:index + 2] for index in range(len(run) - 1))
    terms.extend(_ASCII_WORD.findall(text))
    seen: set[str] = set()
    ordered: list[str] = []
    for term in terms:
        if term and term not in seen:
            seen.add(term)
            ordered.append(term)
    return ordered


def _truncate(text: Any, length: int = 80) -> str:
    value = text.strip() if isinstance(text, str) else str(text or "")
    value = " ".join(value.split())
    if len(value) <= length:
        return value
    return value[: max(1, length - 1)] + ""


def _match_score(query_norm: str, query_terms: list[str], text: Any) -> float:
    """Score one searchable field against the normalized query (0.0 - 1.0)."""

    text_norm = _normalize(text)
    if not text_norm:
        return 0.0
    if text_norm == query_norm:
        return 1.0
    if query_norm and query_norm in text_norm:
        return 0.9
    if text_norm and text_norm in query_norm:
        return 0.85
    query_set = set(query_terms)
    text_set = set(_search_terms(text_norm))
    if not query_set or not text_set:
        return 0.0
    overlap = query_set & text_set
    if not overlap:
        return 0.0
    ratio = len(overlap) / max(len(query_set), 1)
    return 0.4 + 0.4 * ratio


def _match_reason(match_kind: str | None, label: Any, fallback: Any = "") -> str:
    value = _truncate(label or fallback, 40)
    if match_kind == "name":
        return f"匹配名称\u201c{value}\u201d"
    if match_kind == "tag":
        return f"匹配标签\u201c{value}\u201d"
    if match_kind == "annotation":
        return f"匹配注释\u201c{value}\u201d"
    if match_kind == "relation":
        return f"匹配关系理由\u201c{value}\u201d"
    if match_kind == "description":
        return f"匹配描述\u201c{value}\u201d"
    return "语义匹配"


class SemanticService:
    """在现有 Index 数据库上提供 Semantic Layer 的最小闭环。"""

    def __init__(self, database: IndexDatabase) -> None:
        self.database = database
        self.connection = database.connection

    # ------------------------------------------------------------------
    # 创建
    # ------------------------------------------------------------------

    def create_problem(
        self, title: str, definition: str, formalization: str = "",
        constraints: str = "", human: str = "Human", project_id: str | None = None,
    ) -> SemanticObject:
        """创建由 Human 定义的问题；不接受 AI/System 作为定义者。"""

        if human != "Human":
            raise PermissionError("Mathematical Problem 只能由 Human 定义")
        if project_id is not None:
            self._project_exists(project_id)
        values = (
            _required_text(title, "title"), _required_text(definition, "definition"),
            formalization.strip(), constraints.strip(), _now(), human,
        )
        with self.database.transaction():
            problem_id = self._allocate_id("semantic_problem", "MP")
            self.connection.execute(
                "INSERT INTO semantic_problems(problem_id, title, definition, formalization, "
                "constraints, provenance, state, created_at, created_by) "
                "VALUES (?, ?, ?, ?, ?, 'Human', 'active', ?, ?)",
                (problem_id, *values),
            )
            self._link_project(project_id, "problem", problem_id)
            self._history("problem", problem_id, "created", self._get("problem", problem_id), "Human", human)
        return self.get("problem", problem_id)

    def create_goal(
        self, title: str, description: str, provenance: str = "AI", created_by: str = "AI",
        project_id: str | None = None,
    ) -> SemanticObject:
        return self._create_simple("goal", title, description, provenance, created_by, project_id)

    def create_module(
        self, name: str, function: str, goal_id: str, rationale: str,
        trigger: str, gap: str, response: str,
        provenance: str = "AI", created_by: str = "AI", project_id: str | None = None,
    ) -> SemanticObject:
        self._validate_provenance(provenance)
        self._get("goal", goal_id)
        if project_id is not None:
            self._project_exists(project_id)
        name = _required_text(name, "name")
        function = _required_text(function, "function")
        relation_values = tuple(_required_text(value, field) for value, field in (
            (rationale, "rationale"), (trigger, "trigger"),
            (gap, "gap"), (response, "response"),
        ))
        timestamp = _now()
        with self.database.transaction():
            module_id = self._allocate_id("semantic_module", "M")
            self.connection.execute(
                "INSERT INTO semantic_modules(module_id, name, function, primary_goal_id, provenance, state, created_at, updated_at, created_by) "
                "VALUES (?, ?, ?, ?, ?, 'active', ?, ?, ?)",
                (module_id, name, function, goal_id, provenance, timestamp, timestamp, created_by),
            )
            self._history("module", module_id, "created", self._get("module", module_id), provenance, created_by)
            self.connection.execute(
                "INSERT INTO semantic_relations(source_type, source_id, relation_type, target_type, target_id, "
                "rationale, reason_trigger, reason_gap, reason_response, provenance, state, created_at, created_by) "
                "VALUES ('module', ?, 'implements', 'goal', ?, ?, ?, ?, ?, ?, 'active', ?, ?)",
                (module_id, goal_id, *relation_values, provenance, timestamp, created_by),
            )
            self._link_project(project_id, "module", module_id)
        return self.get("module", module_id)

    def create_implementation(
        self, reference_type: str, reference_id: str, observed_meaning: str,
        project_id: str | None = None, created_by: str = "System",
    ) -> SemanticObject:
        if reference_type not in {"file", "symbol", "runtime", "other"}:
            raise ValueError("不支持的 implementation reference_type")
        meaning = _required_text(observed_meaning, "observed_meaning")
        reference_id = _required_text(reference_id, "reference_id")
        if reference_type in {"file", "symbol"} and project_id is None:
            raise ValueError("file / symbol implementation 必须指定 project_id")
        if project_id is not None:
            self._project_exists(project_id)
        if reference_type == "file":
            row = self.connection.execute(
                "SELECT 1 FROM files WHERE file_id = ? AND project_id = ? AND status = 'active'",
                (reference_id, project_id),
            ).fetchone()
            if row is None:
                raise KeyError("Implementation File 不存在、已删除或不属于指定 Project")
        elif reference_type == "symbol":
            row = self.connection.execute(
                "SELECT 1 FROM symbols WHERE symbol_id = ? AND project_id = ?",
                (reference_id, project_id),
            ).fetchone()
            if row is None:
                raise KeyError("Implementation Symbol 不存在或不属于指定 Project")
        timestamp = _now()
        with self.database.transaction():
            implementation_id = self._allocate_id("semantic_implementation", "I")
            self.connection.execute(
                "INSERT INTO semantic_implementations(implementation_id, reference_type, reference_id, "
                "project_id, observed_meaning, provenance, state, created_at, updated_at, created_by) "
                "VALUES (?, ?, ?, ?, ?, 'System', 'active', ?, ?, ?)",
                (implementation_id, reference_type, reference_id,
                 project_id, meaning, timestamp, timestamp, created_by),
            )
            self._link_project(project_id, "implementation", implementation_id)
            self._history("implementation", implementation_id, "created", self._get("implementation", implementation_id), "System", created_by)
        return self.get("implementation", implementation_id)

    def relate(
        self, source_type: str, source_id: str, relation_type: str,
        target_type: str, target_id: str, rationale: str,
        trigger: str, gap: str, response: str,
        provenance: str = "AI", created_by: str = "AI", state: str = "active",
    ) -> SemanticRelation:
        self._validate_type(source_type)
        self._validate_type(target_type)
        self._validate_state(state)
        self._validate_provenance(provenance)
        if (source_type, relation_type, target_type) not in RELATION_SHAPES:
            raise ValueError("Semantic relation 类型与端点不符合 v0.1 关系模型")
        self._get(source_type, source_id)
        self._get(target_type, target_id)
        values = tuple(_required_text(value, field) for value, field in (
            (relation_type, "relation_type"), (rationale, "rationale"),
            (trigger, "trigger"), (gap, "gap"), (response, "response"),
        ))
        with self.database.transaction():
            generation = self._next_relation_generation(
                source_type, source_id, relation_type, target_type, target_id,
            )
            cursor = self.connection.execute(
                "INSERT INTO semantic_relations(source_type, source_id, relation_type, target_type, target_id, "
                "rationale, reason_trigger, reason_gap, reason_response, provenance, state, created_at, created_by, generation) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (source_type, source_id, values[0], target_type, target_id, *values[1:], provenance, state, _now(), created_by, generation),
            )
            relation_id = int(cursor.lastrowid)
        return self.get_relation(relation_id)

    # ------------------------------------------------------------------
    # 标签
    # ------------------------------------------------------------------

    def retire_relation(
        self, relation_id: int, actor: str, rationale: str, provenance: str = "System",
    ) -> SemanticRelation:
        """退休一条关系：追加一条 deprecated 的替代行。

        ``semantic_relations`` 是 append-only（UPDATE/DELETE 会被触发器拒绝），
        所以"删除"在这里的正确形式是**追加一条 ``state='deprecated'`` 且
        ``supersedes_relation_id`` 指向旧行的替代记录**——历史保留，读取方按
        "未被替代"过滤（见 ``live_relation_condition``）。
        """

        self._validate_provenance(provenance)
        current = self.get_relation(relation_id)
        if str(current.state) != "active":
            raise ValueError(f"只能退休 active 关系，当前 state={current.state}")
        already = self.connection.execute(
            "SELECT 1 FROM semantic_relations WHERE supersedes_relation_id = ?",
            (relation_id,),
        ).fetchone()
        if already is not None:
            raise ValueError(f"关系 {relation_id} 已经被替代过")
        rationale = _required_text(rationale, "rationale")
        with self.database.transaction():
            generation = self._next_relation_generation(
                current.source_type, current.source_id, current.relation_type,
                current.target_type, current.target_id,
            )
            cursor = self.connection.execute(
                "INSERT INTO semantic_relations(source_type, source_id, relation_type, "
                "target_type, target_id, rationale, reason_trigger, reason_gap, reason_response, "
                "provenance, state, supersedes_relation_id, created_at, created_by, generation) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'deprecated', ?, ?, ?, ?)",
                (
                    current.source_type, current.source_id, current.relation_type,
                    current.target_type, current.target_id, rationale,
                    "关系不再成立时", "旧关系已经过期", "追加替代记录并保留历史",
                    provenance, relation_id, _now(), actor, generation,
                ),
            )
            new_id = int(cursor.lastrowid or 0)
        return self.get_relation(new_id)

    def _next_relation_generation(
        self, source_type: str, source_id: str, relation_type: str,
        target_type: str, target_id: str,
    ) -> int:
        """同一条边的下一代编号（v9）：retire / reactivate 都靠它避开唯一约束。"""

        row = self.connection.execute(
            "SELECT COALESCE(MAX(generation), 0) + 1 FROM semantic_relations "
            "WHERE source_type = ? AND source_id = ? AND relation_type = ? "
            "AND target_type = ? AND target_id = ?",
            (source_type, source_id, relation_type, target_type, target_id),
        ).fetchone()
        return int(row[0])

    @staticmethod
    def live_relation_condition(alias: str = "semantic_relations") -> str:
        """SQL 条件：这条关系是"当前有效"的（active 且没有被别的行替代）。"""

        return (
            f"{alias}.state = 'active' AND NOT EXISTS ("
            f"SELECT 1 FROM semantic_relations superseding "
            f"WHERE superseding.supersedes_relation_id = {alias}.relation_id)"
        )

    def tags_for(
        self, object_type: str, object_id: str, include_deprecated: bool = False,
    ) -> list[dict[str, Any]]:
        self._validate_type(object_type)
        self._get(object_type, object_id)
        sql = "SELECT * FROM semantic_tags WHERE object_type = ? AND object_id = ?"
        if not include_deprecated:
            sql += " AND state = 'active'"
        sql += " ORDER BY tag_id"
        rows = self.connection.execute(sql, (object_type, object_id)).fetchall()
        return [dict(row) for row in rows]

    def get_tag(self, tag_id: int) -> dict[str, Any]:
        row = self.connection.execute(
            "SELECT * FROM semantic_tags WHERE tag_id = ?", (int(tag_id),)
        ).fetchone()
        if row is None:
            raise KeyError(f"未知 semantic tag: {tag_id}")
        return dict(row)

    def add_tag(
        self, object_type: str, object_id: str, tag: str, rationale: str = "",
        provenance: str = "AI", actor: str = "AI",
    ) -> dict[str, Any]:
        self._validate_type(object_type)
        self._validate_provenance(provenance)
        self._get(object_type, object_id)
        tag = _required_text(tag, "tag")
        rationale = (rationale or "").strip() if isinstance(rationale, str) else str(rationale or "").strip()
        actor = _required_text(actor, "actor")
        existing = self.connection.execute(
            "SELECT tag_id FROM semantic_tags WHERE object_type = ? AND object_id = ? "
            "AND tag = ? AND state = 'active'",
            (object_type, object_id, tag),
        ).fetchone()
        if existing is not None:
            raise ValueError(f"对象已存在 active 标签: {tag}")
        timestamp = _now()
        with self.database.transaction():
            cursor = self.connection.execute(
                "INSERT INTO semantic_tags(object_type, object_id, tag, rationale, provenance, "
                "actor, state, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?)",
                (object_type, object_id, tag, rationale, provenance, actor, timestamp, timestamp),
            )
            tag_id = int(cursor.lastrowid)
            row = self.connection.execute(
                "SELECT * FROM semantic_tags WHERE tag_id = ?", (tag_id,)
            ).fetchone()
            self._history(object_type, object_id, "tag:add", dict(row), provenance, actor)
        return dict(row)

    def update_tag(
        self, tag_id: int, tag: str | None = None, rationale: str | None = None,
        provenance: str | None = None, actor: str | None = None,
    ) -> dict[str, Any]:
        """Deprecate the old active tag and append a new active version (no hard delete)."""

        current = self.connection.execute(
            "SELECT * FROM semantic_tags WHERE tag_id = ?", (tag_id,)
        ).fetchone()
        if current is None:
            raise KeyError(f"未知 semantic tag: {tag_id}")
        if current["state"] != "active":
            raise ValueError("只能更新 active 语义标签")
        new_tag = _required_text(tag if tag is not None else current["tag"], "tag")
        raw_rationale = rationale if rationale is not None else current["rationale"]
        new_rationale = (raw_rationale or "").strip() if isinstance(raw_rationale, str) else str(raw_rationale or "").strip()
        new_provenance = provenance if provenance is not None else current["provenance"]
        self._validate_provenance(new_provenance)
        new_actor = _required_text(actor if actor is not None else current["actor"], "actor")
        duplicate = self.connection.execute(
            "SELECT tag_id FROM semantic_tags WHERE object_type = ? AND object_id = ? "
            "AND tag = ? AND state = 'active' AND tag_id <> ?",
            (current["object_type"], current["object_id"], new_tag, tag_id),
        ).fetchone()
        if duplicate is not None:
            raise ValueError(f"对象已存在 active 标签: {new_tag}")
        timestamp = _now()
        with self.database.transaction():
            self.connection.execute(
                "UPDATE semantic_tags SET state = 'deprecated', updated_at = ? WHERE tag_id = ?",
                (timestamp, tag_id),
            )
            cursor = self.connection.execute(
                "INSERT INTO semantic_tags(object_type, object_id, tag, rationale, provenance, "
                "actor, state, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?)",
                (current["object_type"], current["object_id"], new_tag, new_rationale,
                 new_provenance, new_actor, timestamp, timestamp),
            )
            new_id = int(cursor.lastrowid)
            row = self.connection.execute(
                "SELECT * FROM semantic_tags WHERE tag_id = ?", (new_id,)
            ).fetchone()
            snapshot = {"before": dict(current), "after": dict(row), "superseded_tag_id": tag_id}
            self._history(
                current["object_type"], current["object_id"], "tag:update",
                snapshot, new_provenance, new_actor,
            )
        return dict(row)

    # ------------------------------------------------------------------
    # 注释
    # ------------------------------------------------------------------

    def annotate(
        self, object_type: str, object_id: str, meaning: str,
        engineering_problem: str = "", engineering_goal: str = "",
        mathematical_problem: str = "", origin_type: str = "Manual",
        origin_id: str | None = None, trigger: str = "", gap: str = "",
        response: str = "", provenance: str = "AI", created_by: str = "AI",
        state: str = "active",
    ) -> int:
        self._validate_type(object_type)
        self._validate_provenance(provenance)
        self._validate_state(state)
        self._get(object_type, object_id)
        self._required_annotation_reason(origin_type, trigger, gap, response)
        if object_type == "module":
            _required_text(engineering_problem, "engineering_problem")
            _required_text(engineering_goal, "engineering_goal")
            _required_text(mathematical_problem, "mathematical_problem")
        with self.database.transaction():
            cursor = self.connection.execute(
                "INSERT INTO semantic_annotations(object_type, object_id, meaning, engineering_problem, "
                "engineering_goal, mathematical_problem, origin_type, origin_id, reason_trigger, reason_gap, "
                "reason_response, provenance, state, created_at, created_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (object_type, object_id, _required_text(meaning, "meaning"), engineering_problem,
                 engineering_goal, mathematical_problem, _required_text(origin_type, "origin_type"), origin_id,
                 trigger, gap, response, provenance, state, _now(), created_by),
            )
            return int(cursor.lastrowid)

    def annotations_for(self, object_type: str, object_id: str) -> list[dict[str, Any]]:
        self._validate_type(object_type)
        self._get(object_type, object_id)
        rows = self.connection.execute(
            "SELECT * FROM semantic_annotations WHERE object_type = ? AND object_id = ? ORDER BY annotation_id",
            (object_type, object_id),
        ).fetchall()
        return [self._annotation_view(dict(row)) for row in rows]

    def get_annotation(self, annotation_id: int) -> dict[str, Any]:
        row = self.connection.execute(
            "SELECT * FROM semantic_annotations WHERE annotation_id = ?", (int(annotation_id),)
        ).fetchone()
        if row is None:
            raise KeyError(f"未知 semantic annotation: {annotation_id}")
        return dict(row)

    def update_annotation(
        self, annotation_id: int, changes: dict[str, Any] | None = None,
        provenance: str | None = None, actor: str | None = None,
        rationale: str | None = None, **fields: Any,
    ) -> dict[str, Any]:
        """Update an annotation row and append a history event on the owning object.

        ``changes`` accepts the raw semantic_annotations columns.  Keyword aliases
        ``trigger``/``gap``/``response`` are accepted for ConsoleService callers.
        """

        current = self.connection.execute(
            "SELECT * FROM semantic_annotations WHERE annotation_id = ?", (annotation_id,)
        ).fetchone()
        if current is None:
            raise KeyError(f"未知 semantic annotation: {annotation_id}")
        payload: dict[str, Any] = {}
        if changes:
            if not isinstance(changes, dict):
                raise ValueError("changes 必须是字典")
            payload.update(changes)
        payload.update(fields)
        aliases = {"trigger": "reason_trigger", "gap": "reason_gap", "response": "reason_response"}
        normalized: dict[str, Any] = {}
        for key, value in payload.items():
            normalized[aliases.get(key, key)] = value
        allowed = {
            "meaning", "engineering_problem", "engineering_goal", "mathematical_problem",
            "origin_type", "origin_id", "reason_trigger", "reason_gap", "reason_response",
            "state",
        }
        unknown = set(normalized) - allowed
        if unknown:
            raise ValueError(f"可修改字段仅限: {sorted(allowed)}")
        if not normalized and provenance is None:
            raise ValueError("annotation 更新至少需要一个字段")
        merged = dict(current)
        merged.update(normalized)
        merged["meaning"] = _required_text(merged.get("meaning", ""), "meaning")
        merged["origin_type"] = _required_text(merged.get("origin_type", ""), "origin_type")
        self._required_annotation_reason(
            merged["origin_type"], merged.get("reason_trigger", ""),
            merged.get("reason_gap", ""), merged.get("reason_response", ""),
        )
        if current["object_type"] == "module":
            _required_text(merged.get("engineering_problem", ""), "engineering_problem")
            _required_text(merged.get("engineering_goal", ""), "engineering_goal")
            _required_text(merged.get("mathematical_problem", ""), "mathematical_problem")
        if "state" in normalized:
            self._validate_state(merged["state"])
        new_provenance = provenance if provenance is not None else current["provenance"]
        self._validate_provenance(new_provenance)
        new_actor = _required_text(actor if actor is not None else current["created_by"], "actor")
        change_rationale = (rationale or "").strip() or "annotation update"

        assignments: list[str] = []
        parameters: list[Any] = []
        for field in (
            "meaning", "engineering_problem", "engineering_goal", "mathematical_problem",
            "origin_type", "origin_id", "reason_trigger", "reason_gap", "reason_response",
            "state",
        ):
            if field in normalized:
                value = merged.get(field)
                if field == "origin_id":
                    value = value or None
                assignments.append(f"{field} = ?")
                parameters.append(value)
        if provenance is not None:
            assignments.append("provenance = ?")
            parameters.append(new_provenance)
        if not assignments:
            raise ValueError("annotation 更新至少需要一个字段")
        with self.database.transaction():
            self.connection.execute(
                f"UPDATE semantic_annotations SET {', '.join(assignments)} WHERE annotation_id = ?",
                (*parameters, annotation_id),
            )
            updated = self.connection.execute(
                "SELECT * FROM semantic_annotations WHERE annotation_id = ?", (annotation_id,)
            ).fetchone()
            snapshot = {"before": dict(current), "after": dict(updated), "rationale": change_rationale}
            self._history(
                current["object_type"], current["object_id"], "annotation:update",
                snapshot, new_provenance, new_actor,
            )
        return self._annotation_view(dict(updated))

    # ------------------------------------------------------------------
    # 查询/搜索
    # ------------------------------------------------------------------

    def list_objects(
        self, object_type: str, limit: int = 100, query: str | None = None,
        project_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """List semantic objects newest first with stable id tie-break."""

        self._validate_type(object_type)
        limit = self._validate_limit(limit, maximum=500)
        if project_id is not None:
            self._project_exists(project_id)
        fetch_limit = min(limit * 5, 500) if project_id is not None else limit
        table = TABLES[object_type]
        id_column = ID_COLUMNS[object_type]
        where: list[str] = []
        parameters: list[Any] = []
        if query and query.strip():
            pattern = f"%{query.strip()}%"
            columns = SEARCH_COLUMNS[object_type]
            where.append("(" + " OR ".join(f"{column} LIKE ? COLLATE NOCASE" for column in columns) + ")")
            parameters.extend([pattern] * len(columns))
        sql = f"SELECT * FROM {table}"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += f" ORDER BY created_at DESC, {id_column} DESC LIMIT ?"
        parameters.append(fetch_limit)
        rows = self.connection.execute(sql, parameters).fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["object_type"] = object_type
            item["object_id"] = row[id_column]
            if object_type == "implementation":
                item["resolved"] = self._resolve_implementation_data(item)
            if project_id is not None and not self.object_belongs_to_project(
                project_id, object_type, str(item["object_id"])
            ):
                continue
            result.append(item)
        return result[:limit]

    def search_semantics(
        self, query: str, limit: int = 20, project_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Deterministic semantic search across names, tags, annotations and relations."""

        query = _required_text(query, "query")
        limit = self._validate_limit(limit, maximum=200)
        if project_id is not None:
            self._project_exists(project_id)
        query_norm = _normalize(query)
        if not query_norm:
            return []
        query_terms = _search_terms(query_norm)
        hits: list[dict[str, Any]] = []
        for document in self._semantic_documents():
            best_score = 0.0
            best_kind: str | None = None
            best_label: Any = ""
            for weight, kind, label, text in document["fields"]:
                score = _match_score(query_norm, query_terms, text)
                if score <= 0:
                    continue
                weighted = min(score * weight, 1.0)
                if weighted > best_score:
                    best_score = weighted
                    best_kind = kind
                    best_label = label
            if best_score <= 0:
                continue
            hit = {
                "object_type": document["object_type"],
                "object_id": document["object_id"],
                "title": document["title"],
                "score": round(best_score, 4),
                "reason": _match_reason(best_kind, best_label),
                "snippet": _truncate(best_label or document["title"]),
                "match_kind": best_kind,
                "match_text": best_label,
            }
            if document.get("module_id"):
                hit["module_id"] = document["module_id"]
            if project_id is not None and not self.object_belongs_to_project(
                project_id, str(hit["object_type"]), str(hit["object_id"])
            ):
                continue
            hits.append(hit)
        hits.sort(key=lambda item: (-item["score"], item["object_type"], item["object_id"]))
        return hits[:limit]

    def search_context(self, project_id: str, task: str, limit: int = 8) -> list[dict[str, Any]]:
        """Follow Problem -> Goal -> Module -> Implementation -> file/symbol for ContextEngine."""

        project_id = _required_text(project_id, "project_id")
        task = _required_text(task, "task")
        limit = self._validate_limit(limit, maximum=50)
        self._project_exists(project_id)
        hits = self.search_semantics(task, limit=max(limit * 4, 20), project_id=project_id)
        candidates: dict[tuple[str, str], dict[str, Any]] = {}

        def add(kind: str, object_id: str, score: float, reason: str, semantic: dict[str, Any]) -> None:
            key = (kind, object_id)
            bounded = round(min(max(float(score), 0.0), 1.0), 4)
            existing = candidates.get(key)
            if existing is None or bounded > existing["score"]:
                candidates[key] = {
                    "kind": kind, "id": object_id, "score": bounded,
                    "reason": reason, "semantic": semantic,
                }

        for hit in hits:
            object_type = str(hit["object_type"])
            object_id = str(hit["object_id"])
            base = float(hit["score"])
            semantic = self._context_semantic(hit)
            if object_type == "implementation":
                resolved = self.resolve_implementation(object_id).get("resolved")
                if self._resolved_usable(resolved, project_id):
                    add(resolved["kind"], resolved["id"], 0.85 + 0.15 * base,
                        self._direct_reason(hit, f"实现{hit['title']}"), semantic)
            elif object_type == "module":
                reason = self._direct_reason(hit, f"模块{hit['title']}的实现")
                for implementation in self.implementations_for_module(object_id):
                    resolved = implementation.get("resolved")
                    if self._resolved_usable(resolved, project_id):
                        add(resolved["kind"], resolved["id"], 0.70 + 0.30 * base, reason, semantic)
            elif object_type == "goal":
                reason = self._direct_reason(hit, f"实现{hit['title']}目标")
                for module in self._modules_for_goal(object_id):
                    for implementation in self.implementations_for_module(module["object_id"]):
                        resolved = implementation.get("resolved")
                        if self._resolved_usable(resolved, project_id):
                            add(resolved["kind"], resolved["id"], 0.45 + 0.30 * base, reason, semantic)
            elif object_type == "problem":
                reason = self._direct_reason(hit, f"追溯问题{hit['title']}")
                for goal in self._goals_for_problem(object_id):
                    for module in self._modules_for_goal(goal["object_id"]):
                        for implementation in self.implementations_for_module(module["object_id"]):
                            resolved = implementation.get("resolved")
                            if self._resolved_usable(resolved, project_id):
                                add(resolved["kind"], resolved["id"], 0.30 + 0.20 * base, reason, semantic)
        ordered = sorted(candidates.values(), key=lambda item: (-item["score"], item["kind"], item["id"]))
        return ordered[:limit]

    # ------------------------------------------------------------------
    # 组合查询
    # ------------------------------------------------------------------

    def implementations_for_module(self, module_id: str) -> list[dict[str, Any]]:
        self._get("module", module_id)
        rows = self.connection.execute(
            "SELECT target_id FROM semantic_relations WHERE source_type = 'module' AND source_id = ? "
            "AND relation_type = 'realized_by' AND target_type = 'implementation' AND state = 'active' "
            "ORDER BY target_id",
            (module_id,),
        ).fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            try:
                implementation = self.get("implementation", row["target_id"])
            except KeyError:
                continue
            if implementation.data.get("state") == "deprecated":
                continue
            result.append(self._object_view(implementation))
        return result

    def resolve_implementation(self, implementation_id: str) -> dict[str, Any]:
        """Resolve an implementation to its file/symbol reference and owner project."""

        return self._object_view(self.get("implementation", implementation_id))

    def get_module_meaning(self, module_id: str) -> dict[str, Any]:
        module = self._object_view(self.get("module", module_id))
        primary_goal: dict[str, Any] | None = None
        primary_goal_id = module.get("primary_goal_id")
        if primary_goal_id:
            try:
                primary_goal = self._object_view(self.get("goal", primary_goal_id))
            except KeyError:
                primary_goal = None
        relations = self.relations_for("module", module_id)
        goals: list[dict[str, Any]] = []
        seen_goals: set[str] = set()
        for relation in relations:
            if (
                relation.source_type == "module" and relation.source_id == module_id
                and relation.relation_type == "implements" and relation.target_type == "goal"
                and relation.state == "active" and relation.target_id not in seen_goals
            ):
                try:
                    goals.append(self._object_view(self.get("goal", relation.target_id)))
                    seen_goals.add(relation.target_id)
                except KeyError:
                    continue
        if primary_goal is not None and primary_goal["object_id"] not in seen_goals:
            goals.insert(0, primary_goal)
            seen_goals.add(primary_goal["object_id"])
        return {
            "module": module,
            "primary_goal": primary_goal,
            "goals": goals,
            "tags": self.tags_for("module", module_id),
            "annotations": self.annotations_for("module", module_id),
            "relations": [self._relation_view(relation) for relation in relations],
            "problem_chain": self.get_module_problem_chain(module_id),
            "history": self.history("module", module_id),
            "implementations": self.implementations_for_module(module_id),
            "review_required": self._review_required("module", module_id),
        }

    def get_goal_modules(self, goal_id: str) -> dict[str, Any]:
        goal = self._object_view(self.get("goal", goal_id))
        modules = self._modules_for_goal(goal_id)
        implementations: list[dict[str, Any]] = []
        seen: set[str] = set()
        for module in modules:
            for implementation in self.implementations_for_module(module["object_id"]):
                implementation_id = implementation.get("object_id")
                if implementation_id and implementation_id not in seen:
                    seen.add(implementation_id)
                    implementations.append(implementation)
        return {
            "goal": goal,
            "modules": modules,
            "implementations": implementations,
            "tags": self.tags_for("goal", goal_id),
            "annotations": self.annotations_for("goal", goal_id),
            "history": self.history("goal", goal_id),
        }

    def get_problem_chain(self, problem_id: str) -> dict[str, Any]:
        problem = self._object_view(self.get("problem", problem_id))
        goals = self._goals_for_problem(problem_id)
        modules: list[dict[str, Any]] = []
        implementations: list[dict[str, Any]] = []
        seen_modules: set[str] = set()
        seen_implementations: set[str] = set()
        for goal in goals:
            for module in self._modules_for_goal(goal["object_id"]):
                if module["object_id"] in seen_modules:
                    continue
                seen_modules.add(module["object_id"])
                modules.append(module)
                for implementation in self.implementations_for_module(module["object_id"]):
                    implementation_id = implementation.get("object_id")
                    if implementation_id and implementation_id not in seen_implementations:
                        seen_implementations.add(implementation_id)
                        implementations.append(implementation)
        return {
            "problem": problem,
            "goals": goals,
            "modules": modules,
            "implementations": implementations,
        }

    def get_module_problem_chain(self, module_id: str) -> dict[str, Any]:
        module = self._object_view(self.get("module", module_id))
        primary_goal: dict[str, Any] | None = None
        primary_goal_id = module.get("primary_goal_id")
        if primary_goal_id:
            try:
                primary_goal = self._object_view(self.get("goal", primary_goal_id))
            except KeyError:
                primary_goal = None
        goals: list[dict[str, Any]] = []
        seen_goals: set[str] = set()
        for relation in self.relations_for("module", module_id):
            if (
                relation.source_type == "module" and relation.source_id == module_id
                and relation.relation_type == "implements" and relation.target_type == "goal"
                and relation.state == "active" and relation.target_id not in seen_goals
            ):
                try:
                    goals.append(self._object_view(self.get("goal", relation.target_id)))
                    seen_goals.add(relation.target_id)
                except KeyError:
                    continue
        if primary_goal is not None and primary_goal["object_id"] not in seen_goals:
            goals.insert(0, primary_goal)
            seen_goals.add(primary_goal["object_id"])
        problems: list[dict[str, Any]] = []
        seen_problems: set[str] = set()
        for goal in goals:
            for problem in self._problems_for_goal(goal["object_id"]):
                if problem["object_id"] not in seen_problems:
                    seen_problems.add(problem["object_id"])
                    problems.append(problem)
        return {
            "module": module,
            "primary_goal": primary_goal,
            "goals": goals,
            "problems": problems,
            "implementations": self.implementations_for_module(module_id),
        }

    def drift_records(self, project_id: str | None = None) -> list[dict[str, Any]]:
        sql = (
            "SELECT d.*, i.project_id AS project_id FROM semantic_drift d "
            "LEFT JOIN semantic_implementations i ON i.implementation_id = d.implementation_id"
        )
        parameters: list[Any] = []
        if project_id:
            sql += " WHERE i.project_id = ?"
            parameters.append(project_id)
        sql += " ORDER BY d.drift_id"
        rows = self.connection.execute(sql, parameters).fetchall()
        return [dict(row) for row in rows]

    def record_drift(self, implementation_id: str, declared_meaning: str, observed_meaning: str, evidence: str) -> int:
        self._get("implementation", implementation_id)
        with self.database.transaction():
            cursor = self.connection.execute(
                "INSERT INTO semantic_drift(implementation_id, declared_meaning, observed_meaning, evidence, state, created_at) "
                "VALUES (?, ?, ?, ?, 'review_required', ?)",
                (implementation_id, _required_text(declared_meaning, "declared_meaning"),
                 _required_text(observed_meaning, "observed_meaning"), _required_text(evidence, "evidence"), _now()),
            )
            return int(cursor.lastrowid)

    # ------------------------------------------------------------------
    # 生命周期
    # ------------------------------------------------------------------

    def set_state(
        self, object_type: str, object_id: str, state: str,
        provenance: str, actor: str, rationale: str,
    ) -> SemanticObject:
        """追加生命周期版本；Mathematical Problem 不允许通过此接口修改。"""

        self._validate_type(object_type)
        self._validate_state(state)
        self._validate_provenance(provenance)
        if object_type == "problem":
            raise PermissionError("Mathematical Problem 只能经 Human 确认流程修改；该流程尚未实现")
        rationale = _required_text(rationale, "rationale")
        current = self._get(object_type, object_id)
        table = TABLES[object_type]
        id_column = f"{object_type}_id"
        timestamp = _now()
        with self.database.transaction():
            self._history(object_type, object_id, "before_state_change", current, provenance, actor)
            self.connection.execute(
                f"UPDATE {table} SET state = ?, updated_at = ? WHERE {id_column} = ?",
                (state, timestamp, object_id),
            )
            updated = self._get(object_type, object_id)
            self._history(object_type, object_id, f"state:{state}; rationale:{rationale}", updated, provenance, actor)
        return self.get(object_type, object_id)

    def revise(
        self, object_type: str, object_id: str, changes: dict[str, str],
        provenance: str, actor: str, rationale: str,
    ) -> SemanticObject:
        """Append before/after snapshots for a meaning change; Problem is excluded."""

        self._validate_type(object_type)
        self._validate_provenance(provenance)
        if object_type == "problem":
            raise PermissionError("Mathematical Problem 修改必须经 Human 提案确认流程；该流程尚未实现")
        allowed = {
            "goal": {"title", "description"},
            "module": {"name", "function"},
            "implementation": {"observed_meaning"},
        }[object_type]
        if not changes or set(changes) - allowed:
            raise ValueError(f"可修改字段仅限: {sorted(allowed)}")
        normalized = {key: _required_text(value, key) for key, value in changes.items()}
        rationale = _required_text(rationale, "rationale")
        current = self._get(object_type, object_id)
        if object_type == "implementation" and provenance != "System":
            raise PermissionError("Implementation 是 System observed fact，只能由 System provenance 修订")
        table = TABLES[object_type]
        id_column = f"{object_type}_id"
        assignments = ", ".join(f"{field} = ?" for field in normalized)
        parameters = [*normalized.values(), _now(), object_id]
        with self.database.transaction():
            self._history(object_type, object_id, "before_revision", current, provenance, actor)
            self.connection.execute(
                f"UPDATE {table} SET {assignments}, updated_at = ? WHERE {id_column} = ?", parameters
            )
            updated = self._get(object_type, object_id)
            self._history(object_type, object_id, f"revision:{rationale}", updated, provenance, actor)
        return self.get(object_type, object_id)

    # ------------------------------------------------------------------
    # 读取
    # ------------------------------------------------------------------

    def get(self, object_type: str, object_id: str) -> SemanticObject:
        self._validate_type(object_type)
        if object_type == "implementation":
            row = self.connection.execute(
                "SELECT * FROM semantic_implementations WHERE implementation_id = ?", (object_id,)
            ).fetchone()
        else:
            row = self.connection.execute(
                f"SELECT * FROM {TABLES[object_type]} WHERE {object_type}_id = ?", (object_id,)
            ).fetchone()
        if row is None:
            raise KeyError(f"未知 Semantic {object_type}: {object_id}")
        return SemanticObject(object_type, object_id, dict(row))

    def get_relation(self, relation_id: int) -> SemanticRelation:
        row = self.connection.execute(
            "SELECT * FROM semantic_relations WHERE relation_id = ?", (relation_id,)
        ).fetchone()
        if row is None:
            raise KeyError(f"未知 semantic relation: {relation_id}")
        return SemanticRelation(**{key: row[key] for key in SemanticRelation.__dataclass_fields__})

    def relations_for(self, object_type: str, object_id: str) -> list[SemanticRelation]:
        self._get(object_type, object_id)
        rows = self.connection.execute(
            "SELECT * FROM semantic_relations WHERE (source_type = ? AND source_id = ?) "
            "OR (target_type = ? AND target_id = ?) ORDER BY relation_id",
            (object_type, object_id, object_type, object_id),
        ).fetchall()
        return [SemanticRelation(**{key: row[key] for key in SemanticRelation.__dataclass_fields__}) for row in rows]

    def history(self, object_type: str, object_id: str) -> list[dict[str, Any]]:
        self._get(object_type, object_id)
        rows = self.connection.execute(
            "SELECT * FROM semantic_history WHERE object_type = ? AND object_id = ? ORDER BY version",
            (object_type, object_id),
        ).fetchall()
        return [dict(row) for row in rows]

    # ------------------------------------------------------------------
    # 内部辅助
    # ------------------------------------------------------------------

    def link_project(self, project_id: str, object_type: str, object_id: str) -> None:
        """Attach a semantic object to a project for GUI/API scoping."""
        self._validate_type(object_type)
        self._project_exists(project_id)
        self._get(object_type, object_id)
        with self.database.transaction():
            self._link_project(project_id, object_type, object_id)

    def object_belongs_to_project(self, project_id: str, object_type: str, object_id: str) -> bool:
        """Return whether an object is explicitly linked or chain-reachable from project."""
        self._validate_type(object_type)
        self._project_exists(project_id)
        self._get(object_type, object_id)
        if object_type == "implementation":
            row = self.connection.execute(
                "SELECT project_id FROM semantic_implementations WHERE implementation_id = ?",
                (object_id,),
            ).fetchone()
            return bool(row and row["project_id"] == project_id)
        if self._has_project_link(project_id, object_type, object_id):
            return True
        if object_type == "module":
            for implementation in self.implementations_for_module(object_id):
                if implementation.get("project_id") == project_id:
                    return True
            return False
        if object_type == "goal":
            for module in self._modules_for_goal(object_id):
                if self.object_belongs_to_project(project_id, "module", module["object_id"]):
                    return True
            return False
        if object_type == "problem":
            for goal in self._goals_for_problem(object_id):
                if self.object_belongs_to_project(project_id, "goal", goal["object_id"]):
                    return True
            return False
        return False

    def _has_project_link(self, project_id: str, object_type: str, object_id: str) -> bool:
        row = self.connection.execute(
            "SELECT 1 FROM semantic_project_objects "
            "WHERE project_id = ? AND object_type = ? AND object_id = ?",
            (project_id, object_type, object_id),
        ).fetchone()
        return row is not None

    def _link_project(self, project_id: str | None, object_type: str, object_id: str) -> None:
        if not project_id:
            return
        self.connection.execute(
            "INSERT OR IGNORE INTO semantic_project_objects(project_id, object_type, object_id, created_at) "
            "VALUES (?, ?, ?, ?)",
            (project_id, object_type, object_id, _now()),
        )

    def _create_simple(
        self, object_type: str, name: str, description: str, provenance: str,
        created_by: str, project_id: str | None = None,
    ) -> SemanticObject:
        if object_type != "goal":
            raise ValueError("仅 Goal 使用通用创建路径；Module 创建必须绑定 Goal")
        self._validate_provenance(provenance)
        if project_id is not None:
            self._project_exists(project_id)
        name = _required_text(name, "name")
        description = _required_text(description, "description")
        timestamp = _now()
        with self.database.transaction():
            object_id = self._allocate_id("semantic_goal", "G")
            self.connection.execute(
                "INSERT INTO semantic_goals(goal_id, title, description, provenance, state, created_at, updated_at, created_by) VALUES (?, ?, ?, ?, 'active', ?, ?, ?)",
                (object_id, name, description, provenance, timestamp, timestamp, created_by),
            )
            self._link_project(project_id, "goal", object_id)
            self._history(object_type, object_id, "created", self._get(object_type, object_id), provenance, created_by)
        return self.get(object_type, object_id)

    def _history(
        self, object_type: str, object_id: str, event_type: str,
        snapshot: SemanticObject | dict[str, Any], provenance: str, actor: str,
    ) -> None:
        data = snapshot.data if isinstance(snapshot, SemanticObject) else snapshot
        row = self.connection.execute(
            "SELECT COALESCE(MAX(version), 0) + 1 FROM semantic_history WHERE object_type = ? AND object_id = ?",
            (object_type, object_id),
        ).fetchone()
        self.connection.execute(
            "INSERT INTO semantic_history(object_type, object_id, version, event_type, snapshot, provenance, actor, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (object_type, object_id, row[0], event_type,
             json.dumps(data, ensure_ascii=False, default=str), provenance, actor, _now()),
        )

    def _get(self, object_type: str, object_id: str) -> SemanticObject:
        return self.get(object_type, object_id)

    def _allocate_id(self, counter: str, prefix: str) -> str:
        row = self.connection.execute("SELECT next_value FROM counters WHERE name = ?", (counter,)).fetchone()
        value = row[0] if row else 1
        self.connection.execute(
            "INSERT INTO counters(name, next_value) VALUES (?, ?) ON CONFLICT(name) DO UPDATE SET next_value = excluded.next_value",
            (counter, value + 1),
        )
        return f"{prefix}-{value:06d}"

    def _project_exists(self, project_id: str) -> None:
        if self.connection.execute("SELECT 1 FROM projects WHERE project_id = ?", (project_id,)).fetchone() is None:
            raise KeyError(f"未知项目 ID: {project_id}")

    @staticmethod
    def _validate_type(object_type: str) -> None:
        if object_type not in OBJECT_TYPES:
            raise ValueError(f"不支持的 Semantic object type: {object_type}")

    @staticmethod
    def _validate_provenance(provenance: str) -> None:
        if provenance not in PROVENANCE:
            raise ValueError(f"不支持的 provenance: {provenance}")

    @staticmethod
    def _validate_state(state: str) -> None:
        if state not in STATES:
            raise ValueError(f"不支持的 semantic state: {state}")

    @staticmethod
    def _validate_limit(limit: int, maximum: int = 500) -> int:
        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
            raise ValueError("limit 必须是正整数")
        return min(limit, maximum)

    @staticmethod
    def _required_annotation_reason(origin_type: str, trigger: str, gap: str, response: str) -> None:
        _required_text(origin_type, "origin_type")
        _required_text(trigger, "trigger")
        _required_text(gap, "gap")
        _required_text(response, "response")

    @staticmethod
    def _relation_view(relation: SemanticRelation) -> dict[str, Any]:
        return {name: getattr(relation, name) for name in SemanticRelation.__dataclass_fields__}

    @staticmethod
    def _title_from_data(object_type: str, data: dict[str, Any]) -> str:
        if object_type in {"problem", "goal"}:
            return str(data.get("title") or "")
        if object_type == "module":
            return str(data.get("name") or "")
        return str(data.get("observed_meaning") or data.get("reference_id") or "")

    def _object_view(self, obj: SemanticObject) -> dict[str, Any]:
        data = dict(obj.data)
        data["object_type"] = obj.object_type
        data["object_id"] = obj.object_id
        if obj.object_type == "implementation":
            data["resolved"] = self._resolve_implementation_data(data)
        return data

    def _annotation_view(self, row: dict[str, Any]) -> dict[str, Any]:
        view = dict(row)
        view["actor"] = row.get("created_by")
        view["review_required"] = self._review_required(row.get("object_type", ""), row.get("object_id", ""))
        return view

    def _resolve_implementation_data(self, data: dict[str, Any]) -> dict[str, Any] | None:
        reference_type = data.get("reference_type")
        reference_id = data.get("reference_id")
        if reference_type == "file":
            row = self.connection.execute(
                "SELECT file_id, project_id, current_path, file_name, language, status, file_type "
                "FROM files WHERE file_id = ?",
                (reference_id,),
            ).fetchone()
            if row is None:
                return None
            return {
                "kind": "file", "id": row["file_id"], "file_id": row["file_id"],
                "project_id": row["project_id"], "path": row["current_path"],
                "name": row["file_name"], "language": row["language"],
                "status": row["status"], "file_type": row["file_type"],
            }
        if reference_type == "symbol":
            symbol = self.connection.execute(
                "SELECT symbol_id, file_id, project_id, name, qualified_name, kind, language, "
                "start_line, end_line FROM symbols WHERE symbol_id = ?",
                (reference_id,),
            ).fetchone()
            if symbol is None:
                return None
            file = self.connection.execute(
                "SELECT file_id, project_id, current_path, file_name, language, status "
                "FROM files WHERE file_id = ?",
                (symbol["file_id"],),
            ).fetchone()
            if file is None:
                return None
            return {
                "kind": "symbol", "id": symbol["symbol_id"], "symbol_id": symbol["symbol_id"],
                "file_id": symbol["file_id"], "project_id": symbol["project_id"],
                "path": file["current_path"], "name": symbol["qualified_name"],
                "language": symbol["language"], "status": file["status"],
                "start_line": symbol["start_line"], "end_line": symbol["end_line"],
                "symbol_kind": symbol["kind"],
            }
        return None

    def _modules_for_goal(self, goal_id: str) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT source_id FROM semantic_relations WHERE target_type = 'goal' AND target_id = ? "
            "AND relation_type = 'implements' AND source_type = 'module' AND state = 'active' "
            "ORDER BY source_id",
            (goal_id,),
        ).fetchall()
        modules: list[dict[str, Any]] = []
        for row in rows:
            try:
                module = self.get("module", row["source_id"])
            except KeyError:
                continue
            if module.data.get("state") == "deprecated":
                continue
            modules.append(self._object_view(module))
        return modules

    def _goals_for_problem(self, problem_id: str) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT target_id FROM semantic_relations WHERE source_type = 'problem' AND source_id = ? "
            "AND relation_type = 'derives' AND target_type = 'goal' AND state = 'active' "
            "ORDER BY target_id",
            (problem_id,),
        ).fetchall()
        goals: list[dict[str, Any]] = []
        for row in rows:
            try:
                goal = self.get("goal", row["target_id"])
            except KeyError:
                continue
            if goal.data.get("state") == "deprecated":
                continue
            goals.append(self._object_view(goal))
        return goals

    def _problems_for_goal(self, goal_id: str) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT source_id FROM semantic_relations WHERE target_type = 'goal' AND target_id = ? "
            "AND relation_type = 'derives' AND source_type = 'problem' AND state = 'active' "
            "ORDER BY source_id",
            (goal_id,),
        ).fetchall()
        problems: list[dict[str, Any]] = []
        for row in rows:
            try:
                problem = self.get("problem", row["source_id"])
            except KeyError:
                continue
            problems.append(self._object_view(problem))
        return problems

    def _review_required(self, object_type: str, object_id: str) -> bool:
        row = None
        if object_type == "implementation":
            row = self.connection.execute(
                "SELECT 1 FROM semantic_drift WHERE implementation_id = ? AND state = 'review_required' LIMIT 1",
                (object_id,),
            ).fetchone()
        elif object_type == "module":
            row = self.connection.execute(
                "SELECT 1 FROM semantic_drift d JOIN semantic_relations r "
                "ON r.target_type = 'implementation' AND r.target_id = d.implementation_id "
                "WHERE r.source_type = 'module' AND r.source_id = ? AND r.relation_type = 'realized_by' "
                "AND r.state = 'active' AND d.state = 'review_required' LIMIT 1",
                (object_id,),
            ).fetchone()
        if row is not None:
            return True
        proposed_annotation = self.connection.execute(
            "SELECT 1 FROM semantic_annotations WHERE object_type = ? AND object_id = ? "
            "AND state = 'proposed' LIMIT 1",
            (object_type, object_id),
        ).fetchone()
        return proposed_annotation is not None

    @staticmethod
    def _resolved_usable(resolved: dict[str, Any] | None, project_id: str) -> bool:
        if not resolved:
            return False
        if resolved.get("kind") not in {"file", "symbol"}:
            return False
        if resolved.get("status") != "active":
            return False
        return resolved.get("project_id") == project_id

    @staticmethod
    def _context_semantic(hit: dict[str, Any]) -> dict[str, Any]:
        semantic = {
            "object_type": hit["object_type"],
            "object_id": hit["object_id"],
            "title": hit["title"],
            "score": hit["score"],
            "reason": hit["reason"],
            "match_kind": hit.get("match_kind"),
            "match_text": hit.get("match_text"),
        }
        if hit.get("module_id"):
            semantic["module_id"] = hit["module_id"]
        return semantic

    @staticmethod
    def _direct_reason(hit: dict[str, Any], fallback: str) -> str:
        match_kind = hit.get("match_kind")
        match_text = hit.get("match_text") or ""
        if match_kind == "tag":
            return f"与标签\u201c{_truncate(match_text, 30)}\u201d相关"
        if match_kind == "annotation":
            return f"与注释\u201c{_truncate(match_text, 30)}\u201d相关"
        if match_kind == "relation":
            return f"与关系理由\u201c{_truncate(match_text, 30)}\u201d相关"
        return fallback

    def _semantic_documents(self) -> list[dict[str, Any]]:
        documents: list[dict[str, Any]] = []
        for object_type in ("problem", "goal", "module", "implementation"):
            id_column = ID_COLUMNS[object_type]
            rows = self.connection.execute(
                f"SELECT * FROM {TABLES[object_type]} WHERE state <> 'deprecated' "
                f"ORDER BY created_at DESC, {id_column} DESC"
            ).fetchall()
            for row in rows:
                data = dict(row)
                object_id = row[ID_COLUMNS[object_type]]
                title = self._title_from_data(object_type, data)
                fields: list[tuple[float, str, Any, Any]] = []
                if object_type == "problem":
                    fields.append((1.0, "name", title, title))
                    fields.append((0.8, "description", data.get("definition", ""), data.get("definition", "")))
                    fields.append((0.6, "description", data.get("formalization", ""), data.get("formalization", "")))
                    fields.append((0.6, "description", data.get("constraints", ""), data.get("constraints", "")))
                elif object_type == "goal":
                    fields.append((1.0, "name", title, title))
                    fields.append((0.8, "description", data.get("description", ""), data.get("description", "")))
                elif object_type == "module":
                    fields.append((1.0, "name", title, title))
                    fields.append((0.8, "description", data.get("function", ""), data.get("function", "")))
                else:
                    fields.append((0.9, "name", title, title))
                    fields.append((0.6, "description", data.get("observed_meaning", ""), data.get("observed_meaning", "")))
                fields.extend(self._tag_fields(object_type, object_id))
                fields.extend(self._annotation_fields(object_type, object_id))
                module_id: str | None = object_id if object_type == "module" else None
                if object_type == "implementation":
                    relation = self.connection.execute(
                        "SELECT source_id FROM semantic_relations WHERE target_type = 'implementation' "
                        "AND target_id = ? AND relation_type = 'realized_by' AND state = 'active' "
                        "ORDER BY relation_id LIMIT 1",
                        (object_id,),
                    ).fetchone()
                    module_id = relation["source_id"] if relation is not None else None
                documents.append({
                    "object_type": object_type, "object_id": object_id,
                    "title": title, "fields": fields, "module_id": module_id,
                })
        relation_fields: dict[tuple[str, str], list[tuple[float, str, Any, Any]]] = {}
        relation_rows = self.connection.execute(
            "SELECT * FROM semantic_relations WHERE state <> 'deprecated' ORDER BY relation_id"
        ).fetchall()
        for row in relation_rows:
            text = " ".join(filter(None, [
                row["rationale"], row["reason_trigger"], row["reason_gap"], row["reason_response"],
            ]))
            for relation_object_type, relation_object_id in (
                (row["source_type"], row["source_id"]), (row["target_type"], row["target_id"]),
            ):
                relation_fields.setdefault((relation_object_type, relation_object_id), []).append(
                    (0.7, "relation", row["rationale"], text)
                )
        for document in documents:
            extra = relation_fields.get((document["object_type"], document["object_id"]))
            if extra:
                document["fields"].extend(extra)
        return documents

    def _tag_fields(self, object_type: str, object_id: str) -> list[tuple[float, str, Any, Any]]:
        fields: list[tuple[float, str, Any, Any]] = []
        rows = self.connection.execute(
            "SELECT tag, rationale FROM semantic_tags WHERE object_type = ? AND object_id = ? "
            "AND state = 'active' ORDER BY tag_id",
            (object_type, object_id),
        ).fetchall()
        for row in rows:
            if row["rationale"]:
                fields.append((0.5, "description", row["rationale"], row["rationale"]))
            fields.append((1.0, "tag", row["tag"], row["tag"]))
        return fields

    def _annotation_fields(self, object_type: str, object_id: str) -> list[tuple[float, str, Any, Any]]:
        fields: list[tuple[float, str, Any, Any]] = []
        rows = self.connection.execute(
            "SELECT meaning, engineering_problem, engineering_goal, mathematical_problem, "
            "reason_trigger, reason_gap, reason_response FROM semantic_annotations "
            "WHERE object_type = ? AND object_id = ? AND state <> 'deprecated' ORDER BY annotation_id",
            (object_type, object_id),
        ).fetchall()
        for row in rows:
            fields.append((0.9, "annotation", row["meaning"], row["meaning"]))
            parts = [
                row["engineering_problem"], row["engineering_goal"],
                row["mathematical_problem"], row["reason_trigger"], row["reason_gap"],
                row["reason_response"],
            ]
            text = " ".join(part for part in parts if part)
            if text:
                fields.append((0.55, "description", text, text))
        return fields
