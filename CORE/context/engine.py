"""Deterministic progressive Context Engine.

上下文整形策略（成本相关，改动前请先读）：

Agent 每一步都要把整段历史重新发给模型，所以**进入 ContextItem 的正文会被反复计费**。
因此这里默认只给「结构 + 规模 + 取用指针」（见 ``CORE.context.shaping``），
正文按行范围按需取用，而不是一次性塞进上下文包。

整形是确定性的：只用 ``ast`` 与切片，不调用模型、不猜内容，也不额外查索引，
因此 Baseline 与 Workspace 两个实验条件可以共用同一套逻辑。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from CORE.context.shaping import read_summary
from CORE.gateway.service import ContextGateway
from CORE.protocol.models import GatewayRequest


RELATION_EXPANSION = ["imports", "tests", "calls", "contains"]
RELATION_WEIGHTS = {
    "imports": 0.80,
    "tests": 0.90,
    "calls": 0.90,
    "contains": 0.70,
}


@dataclass(frozen=True)
class ContextItem:
    kind: str
    id: str
    path: str | None
    score: float
    reason: str
    content: str | None = None
    semantic: dict[str, Any] | None = None
    #: 结构化符号表（来自 CORE.context.shaping）：给指针，不给正文。
    outline: list[dict[str, Any]] | None = None
    #: 该对象"整份正文"的 token 估算，用于说明摘要替它省了多少。
    full_tokens: int | None = None


@dataclass(frozen=True)
class ContextPackage:
    task: str
    project_id: str
    items: list[ContextItem]
    total_tokens: int


class ContextEngine:
    """Select and assemble a narrow context through the Gateway only."""

    def __init__(self, gateway: ContextGateway, semantic: Any | None = None) -> None:
        self.gateway = gateway
        self.semantic = semantic

    def assemble(
        self, project_id: str, task: str, agent: str = "context-engine", max_items: int = 8
    ) -> ContextPackage:
        """Search, expand relations, add semantic candidates and read until the budget is full."""

        if not task.strip():
            raise ValueError("task 不能为空")
        max_items = max(0, int(max_items))
        max_requests = int(getattr(self.gateway.budget, "max_request_count", 20))
        reserved_reads = min(max_items, max_requests)
        state = {"used": 1}  # the search request below

        def can_request() -> bool:
            return state["used"] + 1 <= max_requests - reserved_reads

        search = self.gateway.handle(GatewayRequest(
            op="search", project_id=project_id, agent=agent, task=task,
            query=task, mode="text", limit=max_items,
        ))
        if not search.ok:
            raise RuntimeError(search.error)
        candidates = list(search.data or [])
        candidates.sort(key=lambda item: (-float(item.get("score", 0)), item.get("path", "")))
        collected: list[tuple[dict[str, object], str, dict[str, Any] | None]] = [
            (candidate, "text search", None) for candidate in candidates
        ]

        expanded_seeds: set[str] = set()
        for candidate in candidates[:max_items]:
            seed_id = str(candidate.get("id") or "")
            if not seed_id:
                continue
            self._expand_relations(
                project_id, agent, task, seed_id, float(candidate.get("score", 0)),
                collected, expanded_seeds, state, can_request,
            )

        semantic_candidates: list[dict[str, Any]] = []
        if self.semantic is not None:
            try:
                semantic_candidates = list(self.semantic.search_context(project_id, task, limit=max_items))
            except Exception:
                semantic_candidates = []
            for candidate in semantic_candidates:
                collected.append((
                    {"id": str(candidate.get("id") or ""), "score": float(candidate.get("score", 0))},
                    str(candidate.get("reason") or "semantic match"),
                    candidate.get("semantic") if isinstance(candidate.get("semantic"), dict) else None,
                ))
            for candidate in semantic_candidates[:2]:
                seed_id = str(candidate.get("id") or "")
                if not seed_id:
                    continue
                self._expand_relations(
                    project_id, agent, task, seed_id, float(candidate.get("score", 0)),
                    collected, expanded_seeds, state, can_request,
                )

        merged: dict[str, dict[str, Any]] = {}
        order: list[str] = []
        for candidate, reason, semantic in collected:
            candidate_id = str(candidate.get("id") or "")
            if not candidate_id:
                continue
            score = float(candidate.get("score", 0))
            existing = merged.get(candidate_id)
            if existing is None:
                merged[candidate_id] = {
                    "id": candidate_id, "score": score,
                    "reason": reason, "semantic": semantic,
                }
                order.append(candidate_id)
                continue
            if semantic is not None:
                if score > existing["score"]:
                    existing["score"] = score
                existing["reason"] = reason
                existing["semantic"] = semantic
                continue
            if score > existing["score"]:
                existing["score"] = score
                if reason != "text search":
                    existing["reason"] = reason
            elif score == existing["score"] and reason != "text search" and existing["reason"] == "text search":
                existing["reason"] = reason

        ordered_ids = sorted(order, key=lambda candidate_id: (-merged[candidate_id]["score"], candidate_id))
        items: list[ContextItem] = []
        seen: set[str] = set()
        for candidate_id in ordered_ids:
            if len(items) >= max_items:
                break
            if candidate_id in seen:
                continue
            seen.add(candidate_id)
            response = self.gateway.handle(GatewayRequest(
                op="read", project_id=project_id, agent=agent, task=task, id=candidate_id
            ))
            if not response.ok:
                continue
            read = response.data
            shaped = read_summary(read.get("path"), str(read.get("content") or ""))
            items.append(ContextItem(
                kind=read["kind"], id=read["id"], path=read["path"],
                score=float(merged[candidate_id]["score"]),
                reason=str(merged[candidate_id]["reason"]),
                content=shaped["summary"],
                semantic=merged[candidate_id]["semantic"],
                outline=shaped["symbols"],
                full_tokens=shaped["full_tokens"],
            ))
        return ContextPackage(task, project_id, items, sum(
            int(self._estimate_tokens(item.content or "")) for item in items
        ))

    def assemble_for_files(
        self,
        project_id: str,
        file_ids: list[str],
        task: str,
        agent: str = "module-context",
        max_items: int = 8,
    ) -> ContextPackage:
        """Assemble context from explicit module implementation files.

        Unlike :meth:`assemble`, this path does not depend on free-text search
        finding the module files.  The selected module is the seed set, then
        normal relation expansion and Gateway budget enforcement still apply.
        """

        if not task.strip():
            raise ValueError("task must not be empty")
        max_items = max(0, int(max_items))
        max_requests = int(getattr(self.gateway.budget, "max_request_count", 20))
        reserved_reads = min(max_items, max_requests)
        state = {"used": 0}

        def can_request() -> bool:
            return state["used"] + 1 <= max_requests - reserved_reads

        seeded = list(dict.fromkeys(str(file_id) for file_id in file_ids if file_id))[:max_items]
        collected: list[tuple[dict[str, object], str, dict[str, Any] | None]] = [
            ({"id": file_id, "score": 1.0}, "module implementation", None)
            for file_id in seeded
        ]
        expanded_seeds: set[str] = set()
        for file_id in seeded:
            self._expand_relations(
                project_id, agent, task, file_id, 1.0,
                collected, expanded_seeds, state, can_request,
            )

        merged: dict[str, dict[str, Any]] = {}
        order: list[str] = []
        for candidate, reason, semantic in collected:
            candidate_id = str(candidate.get("id") or "")
            if not candidate_id:
                continue
            score = float(candidate.get("score", 0))
            existing = merged.get(candidate_id)
            if existing is None:
                merged[candidate_id] = {
                    "id": candidate_id, "score": score,
                    "reason": reason, "semantic": semantic,
                }
                order.append(candidate_id)
            elif score > existing["score"]:
                existing["score"] = score
                if reason != "module implementation":
                    existing["reason"] = reason

        ordered_ids = sorted(order, key=lambda candidate_id: (-merged[candidate_id]["score"], candidate_id))
        items: list[ContextItem] = []
        seen: set[str] = set()
        for candidate_id in ordered_ids:
            if len(items) >= max_items:
                break
            if candidate_id in seen:
                continue
            seen.add(candidate_id)
            response = self.gateway.handle(GatewayRequest(
                op="read", project_id=project_id, agent=agent, task=task, id=candidate_id
            ))
            if not response.ok:
                continue
            read = response.data
            shaped = read_summary(read.get("path"), str(read.get("content") or ""))
            items.append(ContextItem(
                kind=read["kind"], id=read["id"], path=read["path"],
                score=float(merged[candidate_id]["score"]),
                reason=str(merged[candidate_id]["reason"]),
                content=shaped["summary"],
                semantic=merged[candidate_id]["semantic"],
                outline=shaped["symbols"],
                full_tokens=shaped["full_tokens"],
            ))
        return ContextPackage(task, project_id, items, sum(
            int(self._estimate_tokens(item.content or "")) for item in items
        ))

    def _expand_relations(
        self,
        project_id: str,
        agent: str,
        task: str,
        seed_id: str,
        seed_score: float,
        collected: list[tuple[dict[str, object], str, dict[str, Any] | None]],
        expanded_seeds: set[str],
        state: dict[str, int],
        can_request: Callable[[], bool],
    ) -> None:
        """Expand engineering relations around one file or symbol seed through the Gateway."""

        if seed_id in expanded_seeds:
            return
        expanded_seeds.add(seed_id)
        if not can_request():
            return
        state["used"] += 1
        response = self.gateway.handle(GatewayRequest(
            op="relate", project_id=project_id, agent=agent, task=task,
            id=seed_id, relation=RELATION_EXPANSION,
        ))
        if not response.ok:
            return
        second_hop_symbols: list[str] = []
        for relation in response.data or []:
            relation_type = str(relation.get("relation_type") or "")
            source_type = relation.get("source_type")
            target_type = relation.get("target_type")
            source_id = relation.get("source_id")
            target_id = relation.get("target_id")
            seed_is_source = source_id == seed_id
            if relation_type == "contains" and target_type == "symbol":
                second_hop_symbols.append(str(target_id))
            elif source_type == "file" or target_type == "file":
                other_id = target_id if seed_is_source else source_id
                other_type = target_type if seed_is_source else source_type
                if other_type == "file" and other_id != seed_id:
                    weight = RELATION_WEIGHTS.get(relation_type, 0.7)
                    self._add_file_candidate(
                        collected, str(other_id), seed_score * weight,
                        self._relation_reason(relation_type, seed_is_source),
                    )
            elif relation_type == "calls" and "symbol" in (source_type, target_type):
                other_symbol = target_id if seed_is_source else source_id
                other_type = target_type if seed_is_source else source_type
                if other_type == "symbol":
                    owner = self._symbol_owner(project_id, agent, task, str(other_symbol), state, can_request)
                    if owner:
                        self._add_file_candidate(
                            collected, owner, seed_score * RELATION_WEIGHTS["calls"],
                            f"关联:{'调用' if seed_is_source else '被调用'}",
                        )
        for symbol_id in dict.fromkeys(second_hop_symbols):
            if not can_request():
                break
            state["used"] += 1
            sub = self.gateway.handle(GatewayRequest(
                op="relate", project_id=project_id, agent=agent, task=task,
                id=symbol_id, relation=["calls", "tests"],
            ))
            if not sub.ok:
                continue
            for relation in sub.data or []:
                relation_type = str(relation.get("relation_type") or "")
                source_type = relation.get("source_type")
                target_type = relation.get("target_type")
                source_id = relation.get("source_id")
                target_id = relation.get("target_id")
                if "symbol" not in (source_type, target_type):
                    continue
                other_symbol = target_id if source_id == symbol_id else source_id
                other_type = target_type if source_id == symbol_id else source_type
                if other_type != "symbol":
                    continue
                owner = self._symbol_owner(project_id, agent, task, str(other_symbol), state, can_request)
                if owner:
                    reason = "关联:测试" if relation_type == "tests" else "关联:调用"
                    weight = RELATION_WEIGHTS.get(relation_type, 0.75)
                    self._add_file_candidate(collected, owner, seed_score * weight, reason)

    def _symbol_owner(
        self, project_id: str, agent: str, task: str, symbol_id: str,
        state: dict[str, int], can_request: Callable[[], bool],
    ) -> str | None:
        if not can_request():
            return None
        state["used"] += 1
        response = self.gateway.handle(GatewayRequest(
            op="describe", project_id=project_id, agent=agent, task=task, id=symbol_id
        ))
        if not response.ok or not isinstance(response.data, dict):
            return None
        owner = response.data.get("file_id")
        return str(owner) if owner else None

    @staticmethod
    def _add_file_candidate(
        collected: list[tuple[dict[str, object], str, dict[str, Any] | None]],
        file_id: str,
        score: float,
        reason: str,
    ) -> None:
        collected.append(({"id": file_id, "score": max(0.0, score)}, reason, None))

    @staticmethod
    def _relation_reason(relation_type: str, seed_is_source: bool) -> str:
        if relation_type == "imports":
            return "关联:导入" if seed_is_source else "关联:被导入"
        if relation_type == "tests":
            return "关联:测试" if seed_is_source else "关联:被测试"
        if relation_type == "calls":
            return "关联:调用" if seed_is_source else "关联:被调用"
        if relation_type == "contains":
            return "关联:包含"
        return f"关联:{relation_type}"

    @staticmethod
    def _estimate_tokens(text: str) -> int:
        return max(1, (len(text) + 3) // 4) if text else 0
