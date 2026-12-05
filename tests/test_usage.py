"""Exercise the Linux per-process usage launcher with real processes."""
import errno
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest


ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(sys.platform.startswith('linux') and shutil.which('g++'), 'requires Linux and g++')
class UsageLauncherTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tools = tempfile.TemporaryDirectory()
        cls.launcher = str(Path(cls.tools.name) / 'prento-usage')
        subprocess.run(['g++', '-std=c++20', '-O2', '-Wall', '-Wextra', '-Wpedantic', '-Werror',
                        str(ROOT / 'tools' / 'prento_usage.cpp'), '-o', cls.launcher], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.tools.cleanup()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.result = Path(self.temp.name) / 'usage.json'

    def run_child(self, *command):
        return subprocess.run([self.launcher, str(self.result), '--', *command],
                              capture_output=True, text=True, timeout=5)

    def test_small_child_rss_excludes_large_python_parent(self):
        parent_memory = bytearray(100 * 1024 * 1024)
        for offset in range(0, len(parent_memory), 4096):
            parent_memory[offset] = 1
        result = self.run_child('/bin/sleep', '0.05')
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(self.result.read_text())
        self.assertEqual(data['schema_version'], 1)
        self.assertGreater(data['child_pid'], 0)
        self.assertGreater(data['peak_rss_kib'], 0)
        self.assertLess(data['peak_rss_kib'], 20 * 1024, data)
        self.assertGreaterEqual(data['cpu_seconds'], 0)
        self.assertEqual((data['exit_code'], data['term_signal'], data['exec_errno']), (0, 0, 0))
        self.assertEqual(parent_memory[0], 1)

    def test_child_streams_and_exit_status(self):
        result = self.run_child('/bin/sh', '-c', 'printf hello; printf error >&2; exit 7')
        self.assertEqual((result.returncode, result.stdout, result.stderr), (7, 'hello', 'error'))
        data = json.loads(self.result.read_text())
        self.assertEqual((data['exit_code'], data['term_signal'], data['exec_errno']), (7, 0, 0))

    def test_exec_failure_records_errno_and_exit(self):
        result = self.run_child('/this-path-does-not-exist')
        self.assertEqual(result.returncode, 127)
        data = json.loads(self.result.read_text())
        self.assertEqual(data['exit_code'], 127)
        self.assertEqual(data['exec_errno'], errno.ENOENT)

    def test_existing_output_is_not_overwritten_or_launched(self):
        self.result.write_text('keep')
        result = self.run_child('/bin/sh', '-c', 'printf executed')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, '')
        self.assertEqual(self.result.read_text(), 'keep')

    def test_signal_forwarding_records_termination(self):
        for sig in (signal.SIGTERM, signal.SIGINT):
            with self.subTest(signal=sig):
                path = self.result.with_name(f'usage-{sig}.json')
                proc = subprocess.Popen([self.launcher, str(path), '--', '/bin/sh', '-c', 'printf "ready\\n"; exec /bin/sleep 10'],
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                self.addCleanup(lambda p=proc: p.kill() if p.poll() is None else None)
                self.assertEqual(proc.stdout.readline().strip(), 'ready')
                proc.send_signal(sig)
                _, stderr = proc.communicate(timeout=3)
                self.assertEqual(proc.returncode, 128 + sig, stderr)
                data = json.loads(path.read_text())
                self.assertEqual((data['exit_code'], data['term_signal']), (128 + sig, sig))

    def test_child_dies_when_launcher_is_killed(self):
        proc = subprocess.Popen([self.launcher, str(self.result), '--', '/bin/sh', '-c', 'printf "%s\\n" "$$"; exec /bin/sleep 3'],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(lambda: proc.kill() if proc.poll() is None else None)
        child = int(proc.stdout.readline().strip())
        proc.kill()
        proc.communicate(timeout=2)
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            try:
                state = Path(f'/proc/{child}/stat').read_text().rsplit(')', 1)[1].split()[0]
            except FileNotFoundError:
                return
            if state == 'Z':
                return
            time.sleep(.01)
        self.fail('child survived launcher death')


if __name__ == '__main__':
    unittest.main()
