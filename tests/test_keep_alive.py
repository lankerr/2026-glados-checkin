"""Exercise the same keep-alive command as Actions against a disposable Git remote."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / ".github/scripts/keep-alive.sh"
ACTIVITY = "refs/heads/automation/keep-alive"


@unittest.skipUnless(os.name == "posix" and shutil.which("bash") and shutil.which("git"),
                     "requires POSIX bash and git")
class KeepAliveTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.remote = self.root / "upstream.git"
        self.repo = self.root / "checkout"
        self.repo.mkdir()
        self.env = {**os.environ, "HOME": temp.name, "GIT_CONFIG_NOSYSTEM": "1",
                    "GIT_CONFIG_GLOBAL": os.devnull}
        self.git("init", "--bare", str(self.remote))
        self.git("init")
        self.git("symbolic-ref", "HEAD", "refs/heads/main")
        self.git("config", "user.name", "test")
        self.git("config", "user.email", "test@example.invalid")
        self.git("remote", "add", "origin", str(self.remote))
        self.git("commit", "--allow-empty", "-m", "base")
        self.git("push", "origin", "HEAD:refs/heads/main")
        self.base = self.git("rev-parse", "HEAD")
        # Enforce the same protected-main boundary as the remote incident.
        hook = self.remote / "hooks/update"
        hook.write_text('#!/bin/sh\ntest "$1" != "refs/heads/main"\n')
        hook.chmod(0o755)

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.repo, env=self.env, check=True,
                              text=True, capture_output=True).stdout.strip()

    def remote_git(self, *args):
        return self.git("--git-dir", str(self.remote), *args)

    def record(self, month, check=True):
        return subprocess.run(["bash", str(SCRIPT), month], cwd=self.repo, env=self.env,
                              text=True, capture_output=True, timeout=20, check=check)

    def test_create_repeat_rollover_without_touching_default_branch_or_index(self):
        (self.repo / "private").write_text("never publish checkout files")
        self.git("add", "private")
        before = self.git("status", "--porcelain")
        self.record("2026-12")
        first = self.remote_git("rev-parse", ACTIVITY)
        self.assertEqual(self.remote_git("ls-tree", "--name-only", first), "last-active.txt")
        self.assertEqual(self.remote_git("rev-list", "--count", first), "1")
        self.record("2026-12")
        self.assertEqual(self.remote_git("rev-parse", ACTIVITY), first)
        self.record("2027-01")
        self.assertEqual(self.remote_git("rev-parse", ACTIVITY + "^"), first)
        self.assertEqual(self.remote_git("show", ACTIVITY + ":last-active.txt"), "UTC month: 2027-01")
        self.assertNotEqual(self.record("2026-11", check=False).returncode, 0)
        self.assertEqual(self.remote_git("rev-list", "--count", ACTIVITY), "2")
        self.assertEqual(self.remote_git("rev-parse", "main"), self.base)
        self.assertEqual(self.git("status", "--porcelain"), before)
        self.assertEqual(self.git("rev-parse", "HEAD"), self.base)

    def test_existing_unrelated_branch_and_invalid_month_are_not_modified(self):
        self.assertNotEqual(self.record("2026-13", check=False).returncode, 0)
        self.git("push", "origin", "HEAD:" + ACTIVITY)
        self.assertNotEqual(self.record("2026-12", check=False).returncode, 0)
        self.assertEqual(self.remote_git("rev-parse", ACTIVITY), self.base)

    def test_concurrent_update_is_not_overwritten(self):
        self.record("2026-11")
        previous = self.remote_git("rev-parse", ACTIVITY)
        # Diverge the remote right before git push sends its update.
        self.git("fetch", "origin", ACTIVITY)
        competitor = self.git("commit-tree", previous + "^{tree}", "-p", previous, "-m", "concurrent")
        self.git("push", "origin", competitor + ":refs/heads/fixture")
        hook = self.repo / ".git/hooks/pre-push"
        hook.write_text(f'#!/bin/sh\ngit --git-dir="{self.remote}" update-ref '
                        f'{ACTIVITY} {competitor} {previous}\n')
        hook.chmod(0o755)
        self.assertNotEqual(self.record("2026-12", check=False).returncode, 0)
        self.assertEqual(self.remote_git("rev-parse", ACTIVITY), competitor)
