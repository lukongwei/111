"""把「读到的内容」整形为低 token、可回溯的形态。

设计目标（对应实验里的成本问题）：

Agent 的每一步都要把整段历史重新发给模型，所以**任何进入对话的正文都会被反复计费**。
因此读文件不应该默认把正文塞进对话，而应该给：

1. 结构（符号名 / 行范围 / 签名 / 首行 docstring）
2. 规模（行数 / 字节数 / 内容指纹）
3. 取用指针（要看具体哪几行，用行范围再取一次）

三条原则：

- **确定性**：只用标准库做静态分析（``ast``）与切片，不调用任何模型、不猜内容。
- **无损**：丢掉的只是"没有逐字给出"，原文随时可按行范围取回，指针里带着行号。
- **不越权**：不查索引、不查数据库，只对"调用方已经拿到的这段内容"做整形，
  因此 Baseline 与 Workspace 两个实验条件可以共用同一套整形逻辑，不引入额外信息。
"""

from __future__ import annotations

import ast
from typing import Any


#: 非 Python 文件在摘要里最多预览多少行。
DEFAULT_PREVIEW_LINES = 15

#: 正文小于这个 token 量时直接给正文：摘要本身的头部说明比正文还贵。
SMALL_FILE_TOKENS = 150


def estimate_tokens(text: str) -> int:
    """与 CORE.context.engine 相同口径的 Token 估算（无 LLM Provider 时的确定性代理）。"""

    return max(1, (len(text) + 3) // 4) if text else 0


def content_fingerprint(content: str) -> str:
    """内容指纹；用于"这个文件变了没有"，避免重复投喂同一份正文。"""

    import hashlib

    return hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]


def python_outline(content: str) -> list[dict[str, Any]]:
    """用 AST 列出顶层类/函数（以及类的一层方法）及其行范围。

    语法错误时返回空列表，由调用方退化为文本预览。
    """

    try:
        tree = ast.parse(content)
    except (SyntaxError, ValueError):
        return []
    lines = content.splitlines()
    outline: list[dict[str, Any]] = []
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        is_class = isinstance(node, ast.ClassDef)
        outline.append(_symbol_entry(node, lines, "class" if is_class else "function"))
        if is_class:
            for child in node.body:
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    outline.append(
                        _symbol_entry(child, lines, "method", prefix=f"{node.name}.")
                    )
    return outline


def read_summary(
    path: str | None,
    content: str,
    preview_lines: int = DEFAULT_PREVIEW_LINES,
) -> dict[str, Any]:
    """把一段正文整形成「结构 + 规模 + 取用指针」。

    返回的 ``summary`` 是可以直接放进对话的文本；``symbols`` 是结构化符号表；
    ``lines`` / ``bytes`` / ``fingerprint`` 用于判断规模与是否变化。
    """

    lines = content.splitlines()
    total_lines = len(lines)
    size_bytes = len(content.encode("utf-8"))
    fingerprint = content_fingerprint(content)
    symbols = python_outline(content) if (path or "").endswith(".py") else []
    full_tokens = estimate_tokens(content)

    if full_tokens <= SMALL_FILE_TOKENS:
        # 小文件：直接给正文比给摘要便宜（摘要头部说明本身也有成本）。
        summary = (
            f"{path or '内容'}：{total_lines} 行 / {size_bytes} 字节 / 指纹 {fingerprint}\n"
            f"{content.rstrip(chr(10))}"
        )
        return {
            "summary": summary,
            "symbols": symbols,
            "lines": total_lines,
            "bytes": size_bytes,
            "fingerprint": fingerprint,
            "summary_tokens": estimate_tokens(summary),
            "full_tokens": full_tokens,
            "inline_full_text": True,
        }

    parts: list[str] = [
        f"{path or '内容'}：{total_lines} 行 / {size_bytes} 字节 / 指纹 {fingerprint}"
    ]
    if symbols:
        parts.append(f"顶层结构（{len(symbols)} 项，未列出正文）：")
        for symbol in symbols:
            head = f"  L{symbol['start_line']}-{symbol['end_line']}  {symbol['signature']}"
            if symbol.get("doc"):
                head += f"   # {symbol['doc']}"
            parts.append(head)
    else:
        preview = lines[: max(0, int(preview_lines))]
        parts.append(f"前 {len(preview)} 行预览（未列出全部正文）：")
        parts.extend(f"  {index:>4}| {line}" for index, line in enumerate(preview, start=1))
        if total_lines > len(preview):
            parts.append(f"  …（其余 {total_lines - len(preview)} 行未列出）")

    parts.append(
        "说明：以上是摘要；需要正文请按行范围取用"
        "（例如 start_line=12, end_line=30），不要要求整文件正文。"
    )
    summary = "\n".join(parts)
    return {
        "summary": summary,
        "symbols": symbols,
        "lines": total_lines,
        "bytes": size_bytes,
        "fingerprint": fingerprint,
        "summary_tokens": estimate_tokens(summary),
        "full_tokens": full_tokens,
        "inline_full_text": False,
    }


def _symbol_entry(
    node: ast.AST,
    lines: list[str],
    kind: str,
    prefix: str = "",
) -> dict[str, Any]:
    start = int(getattr(node, "lineno", 1))
    end = int(getattr(node, "end_lineno", start))
    doc = ast.get_docstring(node) or ""
    return {
        "kind": kind,
        "name": f"{prefix}{getattr(node, 'name', '?')}",
        "start_line": start,
        "end_line": end,
        "signature": _signature(node, lines, kind),
        "doc": doc.splitlines()[0].strip() if doc.strip() else "",
    }


def _signature(node: ast.AST, lines: list[str], kind: str) -> str:
    """取定义的首行作为签名，去掉结尾冒号并限制长度。"""

    start = int(getattr(node, "lineno", 1))
    if not 1 <= start <= len(lines):
        return f"{kind} {getattr(node, 'name', '?')}"
    text = lines[start - 1].strip()
    if text.endswith(":"):
        text = text[:-1].rstrip()
    if len(text) > 120:
        text = text[:117] + "..."
    return text or f"{kind} {getattr(node, 'name', '?')}"


def select_lines(content: str, start_line: int, end_line: int) -> str:
    """按 1-based 行号取正文（含两端）；越界抛 ``ValueError``。"""

    lines = content.splitlines()
    total = len(lines)
    if start_line < 1:
        raise ValueError("start_line 必须 >= 1")
    if end_line < start_line:
        raise ValueError("end_line 不能小于 start_line")
    if start_line > total:
        raise ValueError(f"start_line {start_line} 超出文件行数 {total}")
    end = min(end_line, total)
    return "\n".join(lines[start_line - 1:end])


def diff_lines(before: str, after: str, context: int = 0) -> dict[str, Any]:
    """给出两份文本的行级差异（只报告改动，不报告全文）。

    用于"这个文件我上次已经看过了、这次只有这几行变了"的场景。
    """

    import difflib

    diff = list(difflib.unified_diff(
        before.splitlines(), after.splitlines(),
        fromfile="before", tofile="after", lineterm="", n=max(0, int(context)),
    ))
    added = sum(1 for line in diff if line.startswith("+") and not line.startswith("+++"))
    removed = sum(1 for line in diff if line.startswith("-") and not line.startswith("---"))
    return {
        "changed": bool(added or removed),
        "added_lines": added,
        "removed_lines": removed,
        "diff": "\n".join(diff),
        "diff_tokens": estimate_tokens("\n".join(diff)),
        "full_tokens": estimate_tokens(after),
    }
