"""运行全量自动化测试。

常规环境下等价于：

```powershell
python -m unittest discover -s tests -p "test_*.py" -v
```

为什么还需要这个入口：

    Python 3.13 在 Windows 上会让 ``tempfile.mkdtemp()`` 的 0o700 模式写入一个
    “仅所有者”的 DACL，在受限令牌沙箱中新建的临时目录连子目录都不能创建。
    而 ``python -m unittest discover -s tests`` 不会导入 ``tests`` 包
    （模块被当作顶层模块导入），所以包内的兼容层不会生效。

    本入口先导入 ``tests`` 包安装兼容层，再以 ``top_level_dir=仓库根`` 发现测试，
    因此在受限沙箱和常规环境下都能运行同一套测试。

用法：

```powershell
python scripts/run_tests.py
python scripts/run_tests.py tests.test_experiments -v
```
"""

from __future__ import annotations

from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main(argv: list[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)

    # 导入 tests 包即安装 Windows 受限沙箱下的临时目录兼容层。
    import tests  # noqa: F401  (导入副作用即兼容层)
    from tests import WINDOWS_TEMPFILE_COMPAT

    verbosity = 2 if "-v" in arguments else 1
    explicit = [item for item in arguments if not item.startswith("-")]

    loader = unittest.TestLoader()
    if explicit:
        suite = loader.loadTestsFromNames(explicit)
    else:
        suite = loader.discover(str(ROOT / "tests"), "test_*.py", top_level_dir=str(ROOT))

    if WINDOWS_TEMPFILE_COMPAT:
        print("[run_tests] 已启用 Windows 受限沙箱临时目录兼容层", file=sys.stderr)

    runner = unittest.TextTestRunner(verbosity=verbosity)
    result = runner.run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
