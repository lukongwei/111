"""AI Workspace 自动化测试。

本包在被导入时安装一个受限 Windows 环境下的临时目录兼容层。

背景（真实限制，不是测试问题）：
    CPython 3.13 在 Windows 上会让 ``os.mkdir(path, 0o700)`` /
    ``os.chmod(path, 0o700)`` 写入一个“仅所有者”的 DACL。
    ``tempfile.mkdtemp()`` 固定使用 0o700，因此在受限令牌沙箱
    （例如 DSH 的 workspace-write 模式，进程以受限用户 SID 运行）下，
    新建的临时目录连子目录都无法创建，``rmdir`` 也会被拒绝。

    现象是：``tempfile.TemporaryDirectory()`` 在 setUp 阶段就抛
    ``PermissionError: [WinError 5]``，与项目代码无关。

处理方式：
    仅在 Windows 上把 ``tempfile.mkdtemp`` 换成一个不传 0o700 的实现，
    让临时目录沿用父目录继承的正常 ACL。该兼容层只影响测试进程，
    不进入任何生产代码路径。
"""

from __future__ import annotations

import os
import sys
import tempfile


def _install_windows_tempfile_compat() -> bool:
    """在 Windows 上安装不依赖 0o700 的 mkdtemp 实现。"""

    if sys.platform != "win32":
        return False
    original = tempfile.mkdtemp
    if getattr(original, "_dsh_compat", False):
        return True

    def mkdtemp(suffix: str | None = None, prefix: str | None = None,
                dir: str | None = None) -> str:
        prefix, suffix, directory, _ = tempfile._sanitize_params(prefix, suffix, dir)
        for _ in range(tempfile.TMP_MAX):
            name = next(tempfile._get_candidate_names())
            path = os.path.join(directory, prefix + name + suffix)
            try:
                # 关键差异：不传 0o700，让目录继承父目录的 ACL。
                os.mkdir(path)
            except FileExistsError:
                continue
            return path
        raise FileExistsError("无法创建临时目录：候选名称已被用尽")

    mkdtemp._dsh_compat = True  # type: ignore[attr-defined]
    tempfile.mkdtemp = mkdtemp
    return True


WINDOWS_TEMPFILE_COMPAT = _install_windows_tempfile_compat()
