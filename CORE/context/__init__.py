"""Context Engine：确定性候选筛选和渐进式 Context 组装。

同时提供「读内容整形」工具（``shaping``）：把正文换成结构 + 规模 + 取用指针，
避免正文进入对话后被每一步反复计费。
"""

from .engine import ContextEngine, ContextItem, ContextPackage
from .shaping import (
    content_fingerprint,
    diff_lines,
    estimate_tokens,
    python_outline,
    read_summary,
    select_lines,
)

__all__ = [
    "ContextEngine",
    "ContextItem",
    "ContextPackage",
    "content_fingerprint",
    "diff_lines",
    "estimate_tokens",
    "python_outline",
    "read_summary",
    "select_lines",
]
