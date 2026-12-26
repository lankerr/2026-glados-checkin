import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


INSTALL = Path(__file__).resolve().parents[1] / 'install.sh'
CRON = INSTALL.read_text(encoding='utf-8').split("<<'CRON'\n", 1)[1].split('\nCRON\n', 1)[0]


class CronInstallTests(unittest.TestCase):
    def build(self, path, previous=b'', rc=0, error=b''):
        read = subprocess.CompletedProcess([], rc, previous, error)
        with mock.patch.object(sys, 'argv', ['-', path]), \
                mock.patch('subprocess.run', side_effect=[read, None]) as run:
            exec(compile(CRON, str(INSTALL), 'exec'), {})
        self.assertEqual(run.call_args.args[0], ['crontab', '-'])
        return run.call_args.kwargs['input']

    def test_upgrade_rerun_and_shell_quoting(self):
        path = "/tmp/team's files [demo]/run-checkin.sh"
        keep = b'# unrelated\n30 9 * * * /other/run-checkin.sh #GLADOS-CHECKIN\n'
        old = f'30 9 * * * GLADOS-CHECKIN {path} #GLADOS-CHECKIN\n'.encode()
        new = self.build(path, keep + old)
        self.assertTrue(new.startswith(keep))
        self.assertEqual(self.build(path, new), new)
        tasks = new[len(keep):].decode().splitlines()
        self.assertEqual(len(tasks), 3)
        for hour, task in zip((9, 12, 20), tasks):
            self.assertTrue(task.startswith(f'30 {hour} * * * '))
            self.assertEqual(shlex.split(task.split(' ', 5)[-1], comments=True), [path])

    def test_empty_install_and_read_failures(self):
        for error in [b'no crontab for qa', b'crontab: no crontab for qa']:
            result = self.build('/tmp/100%/run-checkin.sh', rc=1, error=error)
            self.assertEqual(result.count(b'100\\%'), 3)
        for rc, error in [(1, b'Permission denied'), (2, b'no crontab for qa'), (1, b'')]:
            with self.assertRaises(SystemExit):
                self.build('/tmp/run-checkin.sh', rc=rc, error=error)

    @unittest.skipUnless(os.name == 'posix', 'requires POSIX shell and executable files')
    def test_installer_with_fake_crontab_and_executable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "team's folder"
            root.mkdir()
            (root / 'install.sh').write_bytes(INSTALL.read_bytes())
            scripts = {
                'python3': 'if [ "$1" = "-" ]; then exec "$REAL_PY" "$@"; fi',
                'crontab': 'if [ "$1" = "-l" ]; then cat "$DATA"; else cat > "$DATA"; fi',
                'run-checkin.sh': 'echo ran >> "$DATA.log"',
            }
            for name, script in scripts.items():
                path = root / name
                path.write_text('#!/bin/sh\n' + script + '\n')
                path.chmod(0o700)
            data = root / 'table'
            data.write_text('# preserve this line\n')
            env = {'HOME': tmp, 'REAL_PY': sys.executable, 'DATA': str(data),
                   'PATH': str(root) + os.pathsep + os.defpath}
            for _ in range(2):
                subprocess.run(['bash', 'install.sh'], cwd=root, env=env, capture_output=True, check=True)
            lines = data.read_text().splitlines()
            self.assertEqual(lines[0], '# preserve this line')
            self.assertEqual(len(lines), 4)
            for line in lines[1:]:
                subprocess.run(['/bin/sh', '-c', line.split(' ', 5)[-1]], env=env, check=True)
            self.assertEqual((root / 'table.log').read_text().splitlines(), ['ran'] * 3)
