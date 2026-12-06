"""Exercise Termux config creation with synthetic data and temporary homes."""
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(os.name == "posix", "Termux uses POSIX file permissions")
class InitConfigTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.env = {"HOME": temp.name, "PATH": os.defpath}
        self.default = self.home / ".config/glados-termux/env"

    def run_init(self, **options):
        return subprocess.run([sys.executable, str(ROOT / "termux/init-config.py")],
                              env={**self.env, **options}, cwd=self.home, capture_output=True,
                              text=True, timeout=10)

    def test_initial_setup_and_repeat_do_not_load_or_replace_credentials(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: self.run_init(), range(2)))
        self.assertEqual([r.returncode for r in results], [0, 0])
        self.assertEqual(self.default.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.default.parent.stat().st_mode & 0o777, 0o700)
        self.assertIn("GLADOS_COOKIE=''", self.default.read_text())
        self.default.write_text("touch executed\nGLADOS_COOKIE='private-fixture'\n")
        original = self.default.read_bytes()
        result = self.run_init()
        self.assertEqual(result.returncode, 0)
        self.assertEqual(self.default.read_bytes(), original)
        self.assertNotIn("private-fixture", result.stdout + result.stderr)
        self.assertFalse((self.home / "executed").exists())

    def test_custom_paths_match_the_ledger_runner(self):
        custom = self.home / "other account"
        self.assertEqual(self.run_init(GLADOS_TERMUX_CONFIG=str(custom)).returncode, 0)
        self.assertTrue((custom / "env").is_file())
        # A relative filename must refer to the working directory even if PATH
        # contains an identically named file and that file can be sourced.
        pathdir = self.home / "bin"
        pathdir.mkdir()
        (pathdir / "chosen").write_text("exit 76\n")
        stub = pathdir / "python"
        stub.write_text('#!/bin/sh\nprintf "%s" "$GLADOS_COOKIE"\n')
        stub.chmod(0o700)
        opts = dict(GLADOS_TERMUX_CONFIG=str(custom), GLADOS_TERMUX_ENV="chosen",
                    PATH=str(pathdir) + os.pathsep + os.defpath)
        self.assertEqual(self.run_init(**opts).returncode, 0)
        (self.home / "chosen").write_text("GLADOS_COOKIE='fixture'\n")
        result = subprocess.run(["bash", str(ROOT / "termux/run-ledger.sh")],
                                env={**self.env, **opts}, cwd=self.home, capture_output=True,
                                text=True, timeout=10)
        self.assertEqual((result.returncode, result.stdout), (0, "fixture"))
        self.assertFalse(self.default.exists())

    def test_refuses_unsafe_targets_without_modifying_them(self):
        target = self.home / "target"
        target.write_text("private-fixture")
        link = self.home / "link"
        link.symlink_to(target)
        dangling = self.home / "dangling"
        dangling.symlink_to(self.home / "missing")
        fifo = self.home / "pipe"
        os.mkfifo(fifo)
        target.chmod(0o644)
        for path in (link, dangling, fifo, self.home, target):
            with self.subTest(path=path):
                result = self.run_init(GLADOS_TERMUX_ENV=str(path))
                self.assertEqual(result.returncode, 2)
                self.assertNotIn("private-fixture", result.stderr + result.stdout)
        self.assertEqual(target.read_text(), "private-fixture")
        self.assertTrue(stat.S_ISFIFO(fifo.stat().st_mode))
        self.assertFalse((self.home / "missing").exists())
