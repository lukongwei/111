"""Agent 端点整形层的测试：给指针不给正文、预算与降级行为。

对应 `DASHBOARD/backend/agent_view.py`。背景：E1 实测发现 `impact` 一次返回 5 万字符、
`context` 每条带正文，这些内容会在上下文里被反复重发。
"""

from __future__ import annotations

import json
import unittest

from DASHBOARD.backend.agent_view import (
    BUDGET_KEY,
    CAPS,
    fit,
    shape_capabilities,
    shape_context,
    shape_events,
    shape_impact,
    shape_uml,
)


def size(payload) -> int:
    return len(json.dumps(payload, ensure_ascii=False))


class AgentViewTests(unittest.TestCase):
    def test_context_drops_content_by_default(self) -> None:
        package = {
            "project_id": "P-1",
            "task": "t",
            "total_tokens": 10,
            "items": [{
                "id": "F-1", "kind": "file", "path": "a.py", "score": 0.5,
                "reason": "r", "semantic": {"tags": ["x"]},
                "content": "body\n" * 500,
                "outline": [{"name": "f", "start_line": 3}, {"name": "g", "start_line": 9}],
            }],
        }
        shaped = shape_context(package)
        item = shaped["items"][0]
        self.assertNotIn("content", item)
        self.assertIn("semantic", item)
        self.assertEqual(item["outline"], ["f@3", "g@9"])

    def test_context_can_opt_in_to_content(self) -> None:
        package = {
            "project_id": "P-1", "task": "t", "total_tokens": 10,
            "items": [{"id": "F-1", "kind": "file", "path": "a.py", "score": 0.5,
                       "reason": "r", "semantic": {}, "content": "body", "outline": []}],
        }
        shaped = shape_context(package, include_content=True)
        self.assertEqual(shaped["items"][0]["content"], "body")

    def test_impact_is_capped(self) -> None:
        data = {
            "candidates": [
                {
                    "object_type": "module", "object_id": f"M-{index:03d}",
                    "title": "t" * 200, "reason": "r" * 400,
                    "evidence": [{"detail": "d" * 300} for _ in range(20)],
                    "related_file_paths": ["src/a.py"] * 30,
                }
                for index in range(30)
            ]
        }
        shaped = shape_impact(data)
        self.assertLessEqual(size(shaped), CAPS["impact"] + 200)
        self.assertTrue(shaped[BUDGET_KEY]["within_cap"])
        self.assertTrue(shaped[BUDGET_KEY]["truncated"])

    def test_uml_keeps_contract_fields(self) -> None:
        data = {
            "project": {"project_id": "P-1", "name": "p"},
            "purpose": "看结构",
            "diagrams": [
                {
                    "id": f"D-{index}", "title": "图", "math_hint": "h" * 100,
                    "nodes": [
                        {"id": f"N-{n}", "kind": "module", "label": "L" * 80,
                         "name": "n", "purpose": "p" * 200, "paths": ["a.py"],
                         "detail": "x" * 500}
                        for n in range(20)
                    ],
                }
                for index in range(5)
            ],
        }
        shaped = shape_uml(data)
        self.assertLessEqual(size(shaped), CAPS["uml"] + 200)
        self.assertLessEqual(len(shaped["diagrams"]), 3)
        for diagram in shaped["diagrams"]:
            self.assertTrue(diagram["title"])
            self.assertTrue(diagram["math_hint"])
            for node in diagram["nodes"]:
                self.assertIn("purpose", node)
                self.assertIn("paths", node)
                self.assertNotIn("detail", node)

    def test_events_and_capabilities_respect_contract(self) -> None:
        events = {"events": [{"event_id": f"E-{i}", "event_type": "GoalCreated",
                              "command_id": "C", "actor": "a", "object_id": "G-1",
                              "payload": {"goal_id": "G-1", "blob": "x" * 500}}
                             for i in range(50)]}
        shaped_events = shape_events(events)
        self.assertLessEqual(size(shaped_events), CAPS["events"] + 200)
        self.assertIn("goal_id", shaped_events["events"][0]["payload"])

        capabilities = {
            "name": "AI Workspace Agent API",
            "gateway_operations": ["search", "read"],
            "command_operations": [f"op-{index}" for index in range(13)],
            "endpoints": {"POST /api/agent/context": "准备上下文" * 100},
        }
        shaped_caps = shape_capabilities(capabilities)
        # 操作清单是契约，不能被截断
        self.assertEqual(shaped_caps["command_operations"],
                         [f"op-{index}" for index in range(13)])

    def test_fit_marks_budget_and_never_exceeds_cap(self) -> None:
        payload = {"items": [{"text": "x" * 5000} for _ in range(10)]}
        shaped = fit(payload, "context")
        self.assertIn(BUDGET_KEY, shaped)
        self.assertLessEqual(size(shaped), CAPS["context"] + 200)


if __name__ == "__main__":
    unittest.main()
