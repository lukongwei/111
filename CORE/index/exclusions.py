"""Filesystem Index 的默认忽略规则。"""

from __future__ import annotations

from pathlib import Path


DEFAULT_IGNORED_DIRECTORIES = frozenset(
    {
        ".git",
        "__pycache__",
        ".venv",
        "venv",
        "node_modules",
        "dist",
        "build",
        "release",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        # 实验运行器的生成目录：每次 Run 都会重建的工作副本，不是作者编写的项目状态。
        "_experiment_sandbox",
    }
)

DEFAULT_IGNORED_FILES = frozenset({".coverage"})

# Code/context indexing deliberately skips binary, media and office package
# formats.  They are not useful as text context and can be hundreds of MB.
DEFAULT_IGNORED_SUFFIXES = frozenset(
    {
        ".exe", ".msi", ".dll", ".pyd", ".so", ".dylib", ".bin", ".iso",
        ".zip", ".7z", ".rar", ".tar", ".gz", ".bz2", ".xz",
        ".wav", ".mp3", ".flac", ".aac", ".ogg", ".mp4", ".mkv", ".avi",
        ".mov", ".wmv", ".webm", ".png", ".jpg", ".jpeg", ".gif", ".bmp",
        ".ico", ".tif", ".tiff", ".pdf", ".doc", ".docx", ".xls", ".xlsx",
        ".ppt", ".pptx", ".pak", ".qm", ".ppm", ".ttf", ".woff", ".woff2",
        ".class", ".jar", ".apk", ".db", ".sqlite", ".sqlite3",
    }
)


def should_ignore_directory(path: Path) -> bool:
    """判断目录名是否属于系统默认忽略目录。"""

    if path.name in DEFAULT_IGNORED_DIRECTORIES:
        return True
    # Runtime JSONL logs are high-frequency operational artifacts, not project
    # source facts.  They must not be re-indexed on every request.
    return path.name == "runtime" and path.parent.name == "LOGS"


def should_ignore_file(path: Path) -> bool:
    """判断文件名或扩展名是否属于系统默认忽略文件。"""

    return path.name in DEFAULT_IGNORED_FILES or path.suffix.lower() in DEFAULT_IGNORED_SUFFIXES

