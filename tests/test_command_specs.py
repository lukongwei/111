"""能力说明（capabilities）必须自带命令参数形状。

背景（E3 黑箱实跑）：Agent 只能看到命令名，参数形状靠试错发现——
一轮里 17 次被拒的 "schema probe"，折合 ¥0.09、占总成本 12%。

这里固定：每条命令都有 intent / required / optional / example，
且 example 覆盖 required 里的键（"A 或 B" 视为任一）。
"""

from DASHBOARD.backend.console import ConsoleService
from CORE.kernel.command import COMMAND_ENVELOPE, COMMAND_OPERATIONS, COMMAND_SPECS
import unittest


class CommandSpecsTests(unittest.TestCase):
    def test_every_operation_has_a_spec(self) -> None:
        self.assertEqual(set(COMMAND_SPECS), set(COMMAND_OPERATIONS))

    def test_spec_shape(self) -> None:
        for operation, spec in COMMAND_SPECS.items():
            with self.subTest(operation=operation):
                self.assertIsInstance(spec.get("intent"), str)
                self.assertIn("required", spec)
                self.assertIn("optional", spec)
                self.assertIsInstance(spec.get("example"), dict)
                for group, fields in (("required", spec["required"]), ("optional", spec["optional"])):
                    self.assertIsInstance(fields, dict, f"{operation}.{group} 必须是对象")

    def test_examples_cover_required_keys(self) -> None:
        for operation, spec in COMMAND_SPECS.items():
            example = spec["example"]
            for key in spec["required"]:
                with self.subTest(operation=operation, key=key):
                    alternatives = [part.strip() for part in key.split(" 或 ")]
                    self.assertTrue(
                        any(alternative in example for alternative in alternatives),
                        f"{operation} 的 example 缺少必填键 {key}",
                    )

    def test_capabilities_expose_specs(self) -> None:
        data = ConsoleService.agent_capabilities()
        self.assertIn("kernel_operations_detail", data)
        self.assertEqual(set(data["kernel_operations_detail"]), set(COMMAND_OPERATIONS))
        self.assertEqual(data["command_envelope"], COMMAND_ENVELOPE)
        for operation in COMMAND_OPERATIONS:
            detail = data["kernel_operations_detail"][operation]
            self.assertIn("example", detail)
            self.assertIn("required", detail)


if __name__ == "__main__":
    unittest.main()
