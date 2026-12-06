"""唯一的 Agent -> Index 访问边界。"""

from __future__ import annotations

from pathlib import Path
import hashlib
import json
import sqlite3
import threading

from CORE.common.logging import log_event
from CORE.gateway.window_policy import (
    DEFAULT_REMAINING_STEPS,
    estimate_tokens,
    optimal_read_tokens,
    slice_window,
)
from CORE.index.service import IndexService
from CORE.protocol.models import ContextBudget, GatewayRequest, GatewayResponse


SENSITIVE_MARKERS = frozenset({
    "env", "credential", "credentials", "password", "passwords", "secret",
    "secrets", "token", "tokens", "private", "apikey", "api_key",
})

#: 任务级会话前缀。显式带 `session` 的请求会切到独立会话与独立预算。
TASK_SESSION_PREFIX = "task:"

#: 任务级预算：一次任务（一个 Run）的上限，防止跑飞，也让用量可归属。
TASK_BUDGET = ContextBudget(
    max_total_tokens=200_000,
    max_files=24,
    max_read_operations=60,
    max_single_file_tokens=20_000,
    max_request_count=200,
)


class GatewayError(Exception):
    """A request was rejected before it could expose local information."""


class ContextGateway:
    """Validate, authorize, budget and audit structured context requests."""

    def __init__(
        self,
        index: IndexService,
        budget: ContextBudget | None = None,
        connection: sqlite3.Connection | None = None,
    ) -> None:
        self.index = index
        self.budget = budget or ContextBudget()
        self.connection = connection or index.database.connection
        # 同一数据库连接使用固定受控预算；请求中的 agent 名称不是安全身份，
        # 也不接受调用方传入 session_id 伪造新额度。多会话隔离应由外部受信服务管理。
        self.session_id = "process-default"
        self._budget_lock = threading.RLock()
        self._register_budget()

    def handle(self, request: GatewayRequest | dict[str, object]) -> GatewayResponse:
        """Handle one request; all rejected requests are audited."""

        try:
            parsed = request if isinstance(request, GatewayRequest) else GatewayRequest.from_dict(request)
            if parsed.session:
                self._adopt_task_session(parsed.session)
            self._check_budget(parsed)
            data = self._dispatch(parsed)
            self._audit(parsed, "gateway", "accepted", json.dumps({"op": parsed.op}, ensure_ascii=False))
            usage = self._usage(parsed)
            log_event(
                "gateway", "request_accepted", op=parsed.op, project_id=parsed.project_id,
                agent=parsed.agent, usage=usage,
            )
            return GatewayResponse(True, parsed.op, data=data, usage=usage)
        except (GatewayError, KeyError, ValueError, OSError, sqlite3.Error) as error:
            op = request.op if isinstance(request, GatewayRequest) else str(request.get("op", "unknown"))
            agent = request.agent if isinstance(request, GatewayRequest) else str(request.get("agent", "unknown"))
            project_id = request.project_id if isinstance(request, GatewayRequest) else str(request.get("project_id", ""))
            self._audit_fields(agent, project_id, "gateway", "rejected", str(error))
            log_event(
                "gateway", "request_rejected", op=op, project_id=project_id,
                agent=agent, error=str(error)[:500],
            )
            return GatewayResponse(False, op, error=str(error))

    def _adopt_task_session(self, name: str) -> None:
        """把本次请求切到"任务级会话"：独立预算、独立用量、独立工作集。

        动机（E1/E2 实测）：所有 Agent 请求原本共用一条永久会话（100 万 token / 5000 次读），
        预算形同虚设、用量无法按任务归属、同一段内容可以反复下发。
        """

        session_id = TASK_SESSION_PREFIX + str(name)[:120]
        if session_id == self.session_id:
            return
        self.session_id = session_id
        self.budget = TASK_BUDGET
        self._register_budget()

    def _register_budget(self) -> None:
        values = (
            self.session_id, self.budget.max_total_tokens, self.budget.max_files,
            self.budget.max_read_operations, self.budget.max_single_file_tokens,
            self.budget.max_request_count,
        )
        row = self.connection.execute(
            "SELECT max_total_tokens, max_files, max_read_operations, max_single_file_tokens, "
            "max_request_count FROM gateway_sessions WHERE session_id = ?",
            (self.session_id,),
        ).fetchone()
        if row is not None and tuple(row) != values[1:]:
            raise ValueError("Gateway session 的 Context Budget 不可在运行中放宽或改变")
        self.connection.execute(
            "INSERT OR IGNORE INTO gateway_sessions(session_id, max_total_tokens, max_files, "
            "max_read_operations, max_single_file_tokens, max_request_count) VALUES (?, ?, ?, ?, ?, ?)",
            values,
        )
        self.connection.commit()

    def _dispatch(self, request: GatewayRequest) -> object:
        if request.scope != "current_project":
            raise GatewayError("当前只允许 scope=current_project")
        if request.op == "search":
            if not request.query:
                raise GatewayError("search 需要 query")
            return [result.__dict__ for result in self.index.search(
                request.project_id, request.query, request.mode, request.limit, request.language
            ) if not self._is_sensitive_path(result.path)]
        if request.op == "describe":
            if not request.id:
                raise GatewayError("describe 需要 id")
            return self._describe(request.project_id, request.id)
        if request.op == "read":
            if not request.id and not request.targets:
                raise GatewayError("read 需要 id 或 targets")
            return self._read(request)
        if request.op == "relate":
            if not request.id:
                raise GatewayError("relate 需要 id")
            self._assert_object_scope(request.project_id, request.id, allow_deleted=False)
            return self.index.relate(request.project_id, request.id, request.relation)
        if request.op == "history":
            if not request.id:
                raise GatewayError("history 需要 id")
            file = self.index.get_file(request.id)
            if file.project_id != request.project_id:
                raise GatewayError("文件不属于当前项目")
            if file.status != "active":
                raise GatewayError("已删除或非活动文件历史禁止读取")
            history = self.index.history(request.project_id, request.id)
            if any(self._is_sensitive_path(item["relative_path"]) for item in history):
                raise GatewayError("敏感文件历史禁止读取")
            return history
        return self.index.status(request.project_id)

    def _describe(self, project_id: str, object_id: str) -> dict[str, object]:
        try:
            file = self.index.get_file(object_id)
            if file.project_id != project_id:
                raise GatewayError("对象不属于当前项目")
            if self._is_sensitive_path(file.current_path):
                raise GatewayError("敏感文件禁止描述")
            return {"kind": "file", **file.__dict__}
        except KeyError:
            symbol = self.index.get_symbol(object_id)
            if symbol["project_id"] != project_id:
                raise GatewayError("对象不属于当前项目")
            owner = self.index.get_file(symbol["file_id"])
            if owner.status != "active" or self._is_sensitive_path(owner.current_path):
                raise GatewayError("Symbol 所属文件禁止描述")
            return {"kind": "symbol", **symbol}

    def _read(self, request: GatewayRequest) -> dict[str, object]:
        if request.targets:
            return self._read_targets(request)
        try:
            symbol = self.index.get_symbol(request.id or "")
        except KeyError:
            symbol = None
        if symbol is not None:
            if symbol["project_id"] != request.project_id:
                raise GatewayError("Symbol 不属于当前项目")
            self._assert_file_id_allowed(symbol["file_id"])
            file = self.index.get_file(symbol["file_id"])
            self._reserve_read(request)
            content = self._read_path(request.project_id, file.current_path, file.file_id)
            if request.windows:
                return self._read_windows(request, file.file_id, file.current_path, content)
            if request.line_window is None:
                selected, start, end, next_start = self._auto_window(
                    request, content, symbol["start_line"], symbol["end_line"],
                )
                return self._bounded_read(
                    request, file.file_id, symbol["symbol_id"], file.current_path,
                    selected, "symbol", start, end,
                    total_lines=len(content.splitlines()),
                    extra=self._window_meta(next_start),
                )
            start, end = request.line_window
            selected = self._slice_lines(content, start, end)
            return self._bounded_read(
                request, file.file_id, symbol["symbol_id"], file.current_path,
                selected, "symbol", start, end,
            )
        file = self.index.get_file(request.id or "")
        if file.project_id != request.project_id:
            raise GatewayError("文件不属于当前项目")
        self._assert_file_id_allowed(file.file_id)
        self._reserve_read(request)
        content = self._read_path(request.project_id, file.current_path, file.file_id)
        if request.windows:
            return self._read_windows(request, file.file_id, file.current_path, content)
        window = request.line_window
        if window is None:
            selected, start, end, next_start = self._auto_window(request, content, 1, None)
            return self._bounded_read(
                request, file.file_id, file.file_id, file.current_path,
                selected, "file", start, end,
                total_lines=len(content.splitlines()),
                extra=self._window_meta(next_start),
            )
        start, end = window
        selected = self._slice_lines(content, start, end)
        return self._bounded_read(
            request, file.file_id, file.file_id, file.current_path,
            selected, "lines", start, end,
        )

    def _auto_window(
        self,
        request: GatewayRequest,
        content: str,
        start_line: int,
        min_end_line: int | None,
    ) -> tuple[str, int, int, int | None]:
        """按经济窗口给正文（见 ``CORE.gateway.window_policy``）。

        默认读整对象；文件比"经济窗口"大时，返回窗口内的部分并给 ``next_start_line``，
        Agent 需要更多就按这个行号续读，而不是猜范围或整读。
        """

        remaining = request.remaining_steps or DEFAULT_REMAINING_STEPS
        budget = optimal_read_tokens(
            estimate_tokens(content), remaining, cap=self.budget.max_single_file_tokens,
        )
        return slice_window(content, start_line, budget, min_end_line=min_end_line)

    @staticmethod
    def _window_meta(next_start_line: int | None) -> dict[str, object]:
        return {
            "window": "auto",
            "truncated": next_start_line is not None,
            "next_start_line": next_start_line,
        }

    @staticmethod
    def _slice_lines(content: str, start_line: int, end_line: int) -> str:
        """按 1-based 行范围取正文；越界给出明确错误而不是静默截断。"""

        from CORE.context.shaping import select_lines

        try:
            return select_lines(content, int(start_line), int(end_line))
        except ValueError as error:
            raise GatewayError(str(error)) from error

    def _read_path(self, project_id: str, relative_path: str, file_id: str) -> str:
        if self._is_sensitive_path(relative_path):
            raise GatewayError("敏感文件禁止读取")
        try:
            return self.index.read_file_content(project_id, relative_path, file_id)
        except (ValueError, OSError) as error:
            raise GatewayError(str(error)) from error

    def _read_windows(
        self, request: GatewayRequest, file_id: str, path: str, content: str,
    ) -> dict[str, object]:
        """一次返回多段窗口：一次读文件、一次计费、一次请求。

        动机：E2 实测「只读窗口」生效后，Agent 变成一段一段地取，步数 +32%；
        合并成一次多段能保留窗口边界，同时把取数次数降回一档。
        """

        slices: list[dict[str, object]] = []
        total_chars = 0
        for window in request.windows or ():
            text = self._slice_lines(content, window["start_line"], window["end_line"])
            total_chars += len(text)
            slices.append({
                "start_line": window["start_line"],
                "end_line": window["end_line"],
                "lines": len(text.splitlines()),
                "content": text,
            })
        joined = "\n".join(str(item["content"]) for item in slices)
        range_key = "windows:" + ",".join(
            f"{item['start_line']}-{item['end_line']}" for item in slices
        )
        stub = self._stub_if_delivered(request.project_id, file_id, range_key, joined)
        if stub is not None:
            self._charge_read(request, [file_id], 8)
            return stub
        tokens = max(1, (total_chars + 3) // 4)
        self._charge_read(request, [file_id], tokens)
        return {
            "kind": "lines", "id": file_id, "path": path, "windows": slices,
            "tokens": tokens, "total_lines": len(content.splitlines()),
        }

    def _read_targets(self, request: GatewayRequest) -> dict[str, object]:
        """一次请求读多个对象（最多 8 个），每个对象可带自己的窗口。

        动机：一次调用只给一个对象 = 一步一个往返，而每一步都要重发整段前缀。
        E2 实测 49 次网关读里 35 次是"再取一段"；批量读能把几十步压成几步。
        """

        self._reserve_read(request)
        items: list[dict[str, object]] = []
        file_ids: list[str] = []
        total_chars = 0
        for target in request.targets or ():
            object_id = str(target.get("id") or "")
            try:
                symbol = self.index.get_symbol(object_id)
            except KeyError:
                symbol = None
            if symbol is not None:
                if symbol["project_id"] != request.project_id:
                    raise GatewayError("Symbol 不属于当前项目")
                self._assert_file_id_allowed(symbol["file_id"])
                file = self.index.get_file(symbol["file_id"])
                content = self._read_path(request.project_id, file.current_path, file.file_id)
                windows = target.get("windows") or ()
                if windows:
                    slices = [self._slice_lines(content, w["start_line"], w["end_line"]) for w in windows]
                    text = "\n".join(slices)
                    entry: dict[str, object] = {
                        "kind": "lines", "id": object_id, "path": file.current_path,
                        "windows": [
                            {"start_line": w["start_line"], "end_line": w["end_line"], "content": s}
                            for w, s in zip(windows, slices)
                        ],
                    }
                else:
                    start = int(target.get("start_line") or symbol["start_line"])
                    end = int(target.get("end_line") or symbol["end_line"])
                    text = self._slice_lines(content, start, end)
                    entry = {"kind": "symbol", "id": object_id, "path": file.current_path,
                             "start_line": start, "end_line": end, "content": text}
            else:
                file = self.index.get_file(object_id)
                if file.project_id != request.project_id:
                    raise GatewayError("文件不属于当前项目")
                self._assert_file_id_allowed(file.file_id)
                content = self._read_path(request.project_id, file.current_path, file.file_id)
                windows = target.get("windows") or ()
                if windows:
                    slices = [self._slice_lines(content, w["start_line"], w["end_line"]) for w in windows]
                    text = "\n".join(slices)
                    entry = {
                        "kind": "lines", "id": object_id, "path": file.current_path,
                        "windows": [
                            {"start_line": w["start_line"], "end_line": w["end_line"], "content": s}
                            for w, s in zip(windows, slices)
                        ],
                    }
                else:
                    start = int(target.get("start_line") or 1)
                    end = int(target.get("end_line") or len(content.splitlines()) or 1)
                    text = self._slice_lines(content, start, end)
                    entry = {"kind": "lines", "id": object_id, "path": file.current_path,
                             "start_line": start, "end_line": end, "content": text}
            total_chars += len(text)
            file_ids.append(file.file_id)
            stub = self._stub_if_delivered(
                request.project_id, object_id, f"target:{len(items)}", text,
            )
            if stub is not None:
                stub["path"] = file.current_path
                items.append(stub)
            else:
                items.append(entry)

        tokens = max(1, (total_chars + 3) // 4)
        self._charge_read(request, file_ids, tokens)
        return {"kind": "batch", "items": items, "tokens": tokens}

    @staticmethod
    def _range_key(start_line: int | None, end_line: int | None, kind: str) -> str:
        if kind == "file" or start_line is None:
            return "file"
        return f"{start_line}-{end_line}"

    def _stub_if_delivered(
        self, project_id: str, object_id: str, range_key: str, content: str,
    ) -> dict[str, object] | None:
        """任务级工作集：同一任务里同一段内容只下发一次。

        重复请求返回"已给过"指针（含 hash 与序号），不再重发正文——正文已经在对话里，
        重发等于把这坨内容在上下文里放两份。只有任务级会话生效，控制台 UI 不受影响。
        """

        if not self.session_id.startswith(TASK_SESSION_PREFIX):
            return None
        digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
        row = self.connection.execute(
            "SELECT delivered_seq FROM gateway_deliveries "
            "WHERE session_id = ? AND project_id = ? AND object_id = ? "
            "AND range_key = ? AND content_hash = ?",
            (self.session_id, project_id, object_id, range_key, digest),
        ).fetchone()
        if row is not None:
            return {
                "kind": "already_delivered",
                "id": object_id,
                "range": range_key,
                "content_hash": digest[:12],
                "delivered_at_seq": int(row["delivered_seq"]),
                "note": "本任务已给过且内容未变，正文不重复下发",
            }
        seq = self.connection.execute(
            "SELECT COUNT(*) FROM gateway_deliveries WHERE session_id = ? AND project_id = ?",
            (self.session_id, project_id),
        ).fetchone()[0] + 1
        self.connection.execute(
            "INSERT OR IGNORE INTO gateway_deliveries(session_id, project_id, object_id, "
            "range_key, content_hash, delivered_seq) VALUES (?, ?, ?, ?, ?, ?)",
            (self.session_id, project_id, object_id, range_key, digest, seq),
        )
        self.connection.commit()
        return None

    def _charge_read(self, request: GatewayRequest, file_ids: list[str], tokens: int) -> None:
        """按预算记账：单次请求 token、总会话 token、文件数。

        `file_ids` 是列表：一次批量读可能涉及多个文件，每个文件都要计入 max_files。
        """

        if tokens > self.budget.max_single_file_tokens:
            raise GatewayError("超过 max_single_file_tokens")
        with self._budget_lock:
            row = self._usage_row(request.project_id)
            if row["token_count"] + tokens > self.budget.max_total_tokens:
                raise GatewayError("超过 max_total_tokens")
            file_count = self.connection.execute(
                "SELECT COUNT(*) FROM gateway_file_usage WHERE session_id = ? AND project_id = ?",
                (self.session_id, request.project_id),
            ).fetchone()[0]
            for file_id in file_ids:
                file_exists = self.connection.execute(
                    "SELECT 1 FROM gateway_file_usage WHERE session_id = ? AND project_id = ? AND file_id = ?",
                    (self.session_id, request.project_id, file_id),
                ).fetchone()
                if not file_exists:
                    if file_count >= self.budget.max_files:
                        raise GatewayError("超过 max_files")
                    file_count += 1
                self.connection.execute(
                    "INSERT OR IGNORE INTO gateway_file_usage(session_id, project_id, file_id) VALUES (?, ?, ?)",
                    (self.session_id, request.project_id, file_id),
                )
            self.connection.execute(
                "UPDATE gateway_usage SET token_count = token_count + ? "
                "WHERE session_id = ? AND project_id = ?",
                (tokens, self.session_id, request.project_id),
            )
            self.connection.commit()

    def _bounded_read(
        self, request, file_id, object_id, path, content, kind,
        start_line: int | None = None, end_line: int | None = None,
        total_lines: int | None = None, extra: dict[str, object] | None = None,
    ):
        tokens = max(1, (len(content) + 3) // 4)
        stub = self._stub_if_delivered(
            request.project_id, object_id, self._range_key(start_line, end_line, kind), content,
        )
        if stub is not None:
            self._charge_read(request, [file_id], 8)
            return stub
        self._charge_read(request, [file_id], tokens)
        result: dict[str, object] = {
            "kind": kind, "id": object_id, "path": path, "content": content,
            "tokens": tokens,
            "total_lines": total_lines if total_lines is not None else len(content.splitlines()),
        }
        if start_line is not None:
            result["start_line"] = start_line
        if end_line is not None:
            result["end_line"] = end_line
        if extra:
            result.update(extra)
        return result

    def _reserve_read(self, request: GatewayRequest) -> None:
        """Reserve a read slot before touching the project file."""

        with self._budget_lock:
            row = self._usage_row(request.project_id)
            if row["read_count"] >= self.budget.max_read_operations:
                raise GatewayError("超过 max_read_operations")
            self.connection.execute(
                "UPDATE gateway_usage SET read_count = read_count + 1 "
                "WHERE session_id = ? AND project_id = ?",
                (self.session_id, request.project_id),
            )
            self.connection.commit()

    def _assert_file_id_allowed(self, file_id: str) -> None:
        file = self.index.get_file(file_id)
        if file.status != "active":
            raise GatewayError("已删除或非活动文件禁止读取")
        if self._is_sensitive_path(file.current_path):
            raise GatewayError("敏感文件禁止读取")

    def _assert_object_scope(self, project_id: str, object_id: str, allow_deleted: bool) -> None:
        try:
            file = self.index.get_file(object_id)
        except KeyError:
            symbol = self.index.get_symbol(object_id)
            if symbol["project_id"] != project_id:
                raise GatewayError("对象不属于当前项目")
            owner = self.index.get_file(symbol["file_id"])
            if not allow_deleted and owner.status != "active":
                raise GatewayError("对象所属文件不是 active")
            if self._is_sensitive_path(owner.current_path):
                raise GatewayError("敏感对象禁止访问")
            return
        if file.project_id != project_id:
            raise GatewayError("对象不属于当前项目")
        if not allow_deleted and file.status != "active":
            raise GatewayError("对象不是 active")
        if self._is_sensitive_path(file.current_path):
            raise GatewayError("敏感对象禁止访问")

    @staticmethod
    def _is_sensitive_path(relative_path: str) -> bool:
        for part in Path(relative_path).parts:
            lowered = part.casefold()
            if lowered.startswith(".env"):
                return True
            stem = lowered.split(".", 1)[0]
            normalized = "".join(character for character in stem if character.isalnum() or character == "_")
            compact = normalized.replace("_", "")
            segments = {segment for segment in normalized.replace("_", " ").split()}
            if stem in SENSITIVE_MARKERS or segments & SENSITIVE_MARKERS:
                return True
            if any(marker in compact for marker in ("credential", "password", "secret", "token", "privatekey", "apikey")):
                return True
        return False

    def _check_budget(self, request: GatewayRequest) -> None:
        with self._budget_lock:
            self.connection.execute(
                "INSERT OR IGNORE INTO gateway_usage(session_id, project_id) VALUES (?, ?)",
                (self.session_id, request.project_id),
            )
            row = self._usage_row(request.project_id)
            if row["request_count"] >= self.budget.max_request_count:
                raise GatewayError("超过 max_request_count")
            self.connection.execute(
                "UPDATE gateway_usage SET request_count = request_count + 1 "
                "WHERE session_id = ? AND project_id = ?",
                (self.session_id, request.project_id),
            )
            self.connection.commit()

    def _usage_row(self, project_id: str) -> sqlite3.Row:
        self.connection.execute(
            "INSERT OR IGNORE INTO gateway_usage(session_id, project_id) VALUES (?, ?)",
            (self.session_id, project_id),
        )
        return self.connection.execute(
            "SELECT * FROM gateway_usage WHERE session_id = ? AND project_id = ?",
            (self.session_id, project_id),
        ).fetchone()

    def _usage(self, request: GatewayRequest) -> dict[str, int]:
        row = self._usage_row(request.project_id)
        self.connection.commit()
        return {
            "requests": row["request_count"],
            "reads": row["read_count"],
            "tokens": row["token_count"],
        }

    def _audit(self, request: GatewayRequest, action: str, result: str, detail: str) -> None:
        self._audit_fields(request.agent, request.project_id, action, result, detail)

    def _audit_fields(self, agent: str, project_id: str, action: str, result: str, detail: str) -> None:
        self.connection.execute(
            "INSERT INTO operation_log(timestamp, agent, project_id, action, target, reason, result, detail) "
            "VALUES (datetime('now'), ?, ?, ?, NULL, 'gateway request', ?, ?)",
            (agent, project_id or None, action, result, detail),
        )
        self.connection.commit()

