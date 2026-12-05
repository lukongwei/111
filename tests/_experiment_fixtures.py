"""实验 Runner / API 测试使用的夹具目标项目。

夹具故意包含一个可确定性修复的缺陷：

```text
src/app.py: clamp() 直接返回 value，忽略 LIMIT
tests/test_app.py: 断言 clamp(10) == LIMIT
```

验收命令：``python -m unittest discover -s tests``
"""

from __future__ import annotations

from pathlib import Path
from typing import Any


DEFECTIVE_SOURCE = '''"""Clamp helper for the pricing screen."""

from __future__ import annotations

LIMIT = 3


def clamp(value: int) -> int:
    """Return value clamped to LIMIT."""

    return value
'''

FIXED_SOURCE = '''"""Clamp helper for the pricing screen."""

from __future__ import annotations

LIMIT = 3


def clamp(value: int) -> int:
    """Return value clamped to LIMIT."""

    return min(value, LIMIT)
'''

TEST_SOURCE = '''"""Acceptance test for clamp."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from app import LIMIT, clamp  # noqa: E402


class ClampTests(unittest.TestCase):
    def test_value_below_limit_is_returned(self) -> None:
        self.assertEqual(clamp(2), 2)

    def test_value_at_limit_is_returned(self) -> None:
        self.assertEqual(clamp(LIMIT), LIMIT)

    def test_value_above_limit_is_clamped(self) -> None:
        self.assertEqual(clamp(10), LIMIT)
        self.assertEqual(clamp(999), LIMIT)


if __name__ == "__main__":
    unittest.main()
'''

TEST_COMMAND = ["{python}", "-m", "unittest", "discover", "-s", "tests"]


def task_prompt() -> str:
    """固定的 Task Prompt：只描述要完成什么、验收与约束。"""

    return (
        "任务：\n"
        "修复 clamp 的行为：当 value 大于 LIMIT 时必须返回 LIMIT，"
        "value 小于等于 LIMIT 时返回 value。\n"
        "当前实现直接返回 value，导致上限没有生效。\n\n"
        "验收：\n"
        "在项目根目录运行 `python -m unittest discover -s tests`，所有测试必须通过。\n\n"
        "约束：\n"
        "不得修改 tests/ 目录下的文件。\n"
        "不得修改 LIMIT 的取值。"
    )


def reference_plan() -> dict[str, Any]:
    """内置参考 Agent 的确定性计划（实验夹具，不是 Prompt 的一部分）。"""

    return {
        "success_criteria": {"require_test_pass": True},
        "steps": [
            {"tool": "workspace_context", "when": "workspace",
             "args": {"task": "clamp LIMIT limit value app.py", "max_items": 3}},
            {"tool": "write_file", "when": "workspace",
             "args": {"path": "$context_path_containing:src/app.py", "content": FIXED_SOURCE}},
            {"tool": "list_files", "when": "baseline",
             "args": {"pattern": "**/*.py", "limit": 20}},
            {"tool": "search_files", "when": "baseline", "args": {"query": "clamp"}},
            {"tool": "read_file", "when": "baseline",
             "args": {"path": "src/app.py", "reason": "需要修改的实现"}},
            {"tool": "write_file", "when": "baseline",
             "args": {"path": "src/app.py", "content": FIXED_SOURCE}},
            {"tool": "run_tests", "args": {"command": list(TEST_COMMAND)}},
        ],
    }


def build_target_project(root: Path) -> Path:
    """在 ``root`` 下写出夹具项目并返回该目录。"""

    (root / "src").mkdir(parents=True, exist_ok=True)
    (root / "tests").mkdir(parents=True, exist_ok=True)
    (root / "src" / "app.py").write_text(DEFECTIVE_SOURCE, encoding="utf-8")
    (root / "tests" / "test_app.py").write_text(TEST_SOURCE, encoding="utf-8")
    (root / "README.md").write_text(
        "# fixture target\n\n用于实验系统验收的夹具项目。\n", encoding="utf-8",
    )
    return root
