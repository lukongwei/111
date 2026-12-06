"""``scripts/git_sync_hook.py`` 的行为。

钩子必须是**fail-open** 的：后端没起、网络不通都不能让 commit 失败。
这里用真实临时 git 仓库验证：
1. 能从 HEAD~1..HEAD 读出本次改动的文件；
2. ``--dry-run`` 输出的 payload 形状可以直接发给 ``/api/agent/command``；
3. 后端不可达时退出码仍为 0。
"""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "git_sync_hook.py"


class GitSyncHookTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name)
        self._git("init", "-q")
        self._git("config", "user.email", "hook@test.local")
        self._git("config", "user.name", "hook-test")
        self._git("config", "core.autocrlf", "false")
        (self.repo / "a.txt").write_text("first\n", encoding="utf-8")
        self._git("add", ".")
        self._git("commit", "-q", "-m", "first")

    def _git(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["git", "-C", str(self.repo), *args],
            check=True, capture_output=True, text=True, encoding="utf-8", errors="replace",
        )

    def _run(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--repo", str(self.repo), *args],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )

    def test_dry_run_reports_changed_paths(self) -> None:
        (self.repo / "b.txt").write_text("second\n", encoding="utf-8")
        self._git("add", ".")
        self._git("commit", "-q", "-m", "second")

        result = self._run("--dry-run", "--project", "P-000001")
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["operation"], "sync_after_commit")
        self.assertEqual(payload["project_id"], "P-000001")
        self.assertEqual(payload["parameters"]["paths"], ["b.txt"])
        self.assertTrue(payload["reason"])

    def test_project_can_come_from_git_config(self) -> None:
        (self.repo / "b.txt").write_text("second\n", encoding="utf-8")
        self._git("add", ".")
        self._git("commit", "-q", "-m", "second")
        self._git("config", "workspace.project", "P-000042")

        result = self._run("--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["project_id"], "P-000042")

    def test_skips_silently_without_any_project(self) -> None:
        (self.repo / "b.txt").write_text("second\n", encoding="utf-8")
        self._git("add", ".")
        self._git("commit", "-q", "-m", "second")

        result = self._run("--dry-run")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), "")
        self.assertIn("[git-sync]", result.stderr)

    def test_fail_open_when_api_is_down(self) -> None:
        (self.repo / "b.txt").write_text("second\n", encoding="utf-8")
        self._git("add", ".")
        self._git("commit", "-q", "-m", "second")

        result = self._run("--project", "P-000001", "--api", "http://127.0.0.1:1", "--timeout", "1")
        self.assertEqual(result.returncode, 0, "钩子不能因为后端不可达而阻塞提交")
        self.assertIn("同步失败", result.stderr)

    def test_strict_turns_failure_into_nonzero(self) -> None:
        (self.repo / "b.txt").write_text("second\n", encoding="utf-8")
        self._git("add", ".")
        self._git("commit", "-q", "-m", "second")

        result = self._run(
            "--project", "P-000001", "--api", "http://127.0.0.1:1", "--timeout", "1", "--strict",
        )
        self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
