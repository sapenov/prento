"""Linux child exit accounting used by comparison trials."""
import importlib.util
import hashlib
import os
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('prento_bench', ROOT / 'scripts' / 'bench.py')
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)


@unittest.skipUnless(hasattr(os, 'wait4') and hasattr(os, 'waitid') and hasattr(os, 'WNOWAIT'), 'Linux wait4/waitid required')
class ResourceCaptureTest(unittest.TestCase):
    def test_reaps_completed_child_with_cpu_and_peak_rss(self):
        child = subprocess.Popen([sys.executable, '-c', 'sum(i*i for i in range(1000000))'])
        usage = bench.reap_with_usage(child, timeout=10)
        self.assertEqual(child.returncode, 0)
        self.assertGreater(usage['cpu_seconds'], 0)
        self.assertGreater(usage['peak_rss_kib'], 0)
        self.assertFalse(bench.child_running(child))

    @unittest.skipUnless(os.environ.get('PRENTO_CPP_BINARY') and os.environ.get('PRENTO_USAGE_BINARY'), 'set PRENTO_CPP_BINARY and PRENTO_USAGE_BINARY')
    def test_runner_records_final_usage_for_each_role(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / 'runs'
            command = [sys.executable, str(ROOT / 'scripts' / 'bench.py'), '--binary', os.environ['PRENTO_CPP_BINARY'],
                       '--output', str(output), '--scenarios', 'steady', '--duration-ms', '40', '--rate', '50',
                       '--producers', '1', '--bulk-bytes', '16', '--critical-bytes', '8', '--repeats', '1',
                       '--skip-report', '--exact-resources', '--usage-binary', os.environ['PRENTO_USAGE_BINARY']]
            subprocess.run(command, check=True, capture_output=True, text=True, timeout=30)
            cases = list(output.glob('*/run.json'))
            self.assertEqual(len(cases), 4)
            for case in cases:
                measured = json.loads(case.read_text())['measurements']
                self.assertEqual(measured['resource_method'], 'tiny_launcher_wait4_v1')
                self.assertEqual(measured['resource_launcher']['sha256'], hashlib.sha256(Path(os.environ['PRENTO_USAGE_BINARY']).read_bytes()).hexdigest())
                for role in ('producer', 'collector', 'sink'):
                    self.assertGreaterEqual(measured[role + '_cpu_seconds'], 0)
                    self.assertGreater(measured[role + '_peak_rss_kib'], 0)
                    info = measured['resource_files'][role]
                    raw = (case.parent / info['path']).read_bytes()
                    self.assertEqual(info['sha256'], hashlib.sha256(raw).hexdigest())
                    data = json.loads(raw)
                    self.assertEqual(measured[role + '_cpu_seconds'], data['cpu_seconds'])
                    self.assertEqual(measured[role + '_peak_rss_kib'], data['peak_rss_kib'])

    @unittest.skipUnless(os.environ.get('PRENTO_GO_BINARY') and os.environ.get('PRENTO_USAGE_BINARY'), 'set PRENTO_GO_BINARY and PRENTO_USAGE_BINARY')
    def test_runner_retains_gc_sidecars_for_each_go_role(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / 'runs'
            command = [sys.executable, str(ROOT / 'scripts' / 'bench.py'), '--impl', 'go',
                       '--go-binary', os.environ['PRENTO_GO_BINARY'], '--output', str(output),
                       '--scenarios', 'steady', '--duration-ms', '40', '--rate', '50', '--producers', '1',
                       '--bulk-bytes', '16', '--critical-bytes', '8', '--repeats', '1',
                       '--skip-report', '--exact-resources', '--go-metrics', '--usage-binary', os.environ['PRENTO_USAGE_BINARY']]
            subprocess.run(command, check=True, capture_output=True, text=True, timeout=30)
            cases = list(output.glob('*/run.json'))
            self.assertEqual(len(cases), 4)
            for case in cases:
                files = json.loads(case.read_text())['measurements']['go_gc_files']
                self.assertEqual(set(files), {'producer', 'collector', 'sink'})
                for role, name in files.items():
                    self.assertEqual(json.loads((case.parent / name).read_text())['role'], role)

    @unittest.skipUnless(os.environ.get('PRENTO_GO_BINARY') and os.environ.get('PRENTO_USAGE_BINARY'), 'set PRENTO_GO_BINARY and PRENTO_USAGE_BINARY')
    def test_runner_retains_complete_event_sidecars(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / 'runs'
            command = [sys.executable, str(ROOT / 'scripts' / 'bench.py'), '--impl', 'go',
                       '--go-binary', os.environ['PRENTO_GO_BINARY'], '--output', str(output),
                       '--scenarios', 'steady', '--duration-ms', '40', '--rate', '50', '--producers', '1',
                       '--bulk-bytes', '16', '--critical-bytes', '8', '--repeats', '1', '--skip-report',
                       '--exact-resources', '--usage-binary', os.environ['PRENTO_USAGE_BINARY'], '--events']
            subprocess.run(command, check=True, capture_output=True, text=True, timeout=30)
            cases = list(output.glob('*/run.json'))
            self.assertEqual(len(cases), 4)
            for case in cases:
                files = json.loads(case.read_text())['measurements']['event_files']
                self.assertEqual(set(files), {'producer', 'collector', 'sink'})
                for role, info in files.items():
                    raw = (case.parent / info['path']).read_bytes()
                    self.assertEqual(info['sha256'], hashlib.sha256(raw).hexdigest())
                    trailer = json.loads(raw.splitlines()[-1])
                    self.assertEqual((trailer['role'], trailer['record_type'], trailer['complete']), (role, 'trailer', True))
    def test_stop_reaps_running_child(self):
        child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])
        usage = bench.stop_with_usage(child, timeout=5)
        self.assertIsNotNone(child.returncode)
        self.assertNotEqual(child.returncode, 0)
        self.assertGreater(usage['peak_rss_kib'], 0)


if __name__ == '__main__':
    unittest.main()
