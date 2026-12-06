"""能力说明必须让"批量读取"可发现。

背景（E3 实测）：`capabilities` 只列 op 名字时，黑箱 Agent 一个文件一次 `read`，
12 个文件 12 步；而网关早就支持一次带 8 个对象（`targets`）和 8 段窗口（`windows`）。
这里固定：能力说明里有推荐流程、有可直接照抄的批量示例，且示例能通过协议校验。
"""

import unittest

from CORE.protocol import GatewayRequest
from DASHBOARD.backend.agent_view import CAPS, shape_capabilities
from DASHBOARD.backend.console import ConsoleService


class AgentCapabilitiesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.data = ConsoleService.agent_capabilities()

    def test_recommended_flow_mentions_map_and_batch_read(self) -> None:
        flow = " ".join(self.data["recommended_flow"])
        self.assertIn("/api/agent/map", flow)
        self.assertIn("targets", flow)

    def test_read_batch_example_is_protocol_valid(self) -> None:
        example = dict(self.data["request_examples"]["read_batch"])
        example.pop("note", None)
        request = GatewayRequest.from_dict(example)
        self.assertEqual(request.op, "read")
        self.assertIsNotNone(request.targets)
        self.assertLessEqual(len(request.targets), 8)
        for target in request.targets:
            self.assertLessEqual(len(target.get("windows") or ()), 8)

    def test_map_example_shape(self) -> None:
        example = self.data["request_examples"]["map"]
        self.assertIn("/api/agent/map", example["method"])
        self.assertIn("task", example["body"])
        self.assertLessEqual(int(example["body"]["max_files"]), 8)

    def test_capabilities_fit_after_shaping(self) -> None:
        shaped = shape_capabilities(self.data)
        self.assertTrue(shaped["_budget"]["within_cap"], shaped["_budget"])
        self.assertLessEqual(shaped["_budget"]["chars"], CAPS["capabilities"])


if __name__ == "__main__":
    unittest.main()
