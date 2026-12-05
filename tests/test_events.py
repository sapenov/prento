"""Cross-language event-trace smoke tests using real TCP processes."""
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
import unittest


CPP = os.environ.get('PRENTO_CPP_EVENTS_BINARY')
CPP_DEFAULT = os.environ.get('PRENTO_CPP_BINARY')
GO = os.environ.get('PRENTO_GO_BINARY')
EVENTS_FIXTURE = os.environ.get('PRENTO_CPP_EVENTS_FIXTURE')


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def wait_port(port, proc):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise AssertionError('service exited before ready')
        try:
            with socket.create_connection(('127.0.0.1', port), timeout=.1):
                return
        except OSError:
            time.sleep(.01)
    raise AssertionError('service did not start')


@unittest.skipUnless(CPP_DEFAULT, 'set PRENTO_CPP_BINARY for the default C++ build')
class DefaultCppEventTest(unittest.TestCase):
    def test_default_build_ignores_event_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            bad=root/'not-a-directory';bad.write_text('x')
            output=root/'out.csv'
            work=subprocess.run([CPP_DEFAULT,'producer','--duration-ms','1','--rate','1',
                                 '--start-delay-ms','0','--target','127.0.0.1:1','--output',str(output)],
                                env=dict(os.environ,PRENTO_EVENTS_DIR=str(bad)),capture_output=True,timeout=5)
            self.assertEqual(work.returncode,0,work.stderr)
            self.assertTrue(output.is_file())


@unittest.skipUnless(CPP and GO, 'set PRENTO_CPP_EVENTS_BINARY and PRENTO_GO_BINARY')
class EventInteropTest(unittest.TestCase):
    def test_unwritable_event_location_fails_before_producer_runs(self):
        for binary in (CPP,GO):
            with self.subTest(binary=binary), tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp)
                bad=root/'not-a-directory';bad.write_text('x')
                output=root/'out.csv'
                work=subprocess.run([binary,'producer','--duration-ms','1','--output',str(output)],env=dict(os.environ,PRENTO_EVENTS_DIR=str(bad)),capture_output=True,timeout=5)
                self.assertNotEqual(work.returncode,0)
                self.assertFalse(output.exists())

    def test_all_language_combinations_emit_complete_stages(self):
        # Each role changes implementation independently; a sink/collector pair
        # remains matched, as in the existing cross-language runner.
        for producer, collector in ((CPP, CPP), (GO, GO), (CPP, GO), (GO, CPP)):
            with self.subTest(producer=producer, collector=collector), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                events = root / 'events'
                env = dict(os.environ, PRENTO_EVENTS_DIR=str(events))
                ports = set()
                while len(ports) < 3:
                    ports.add(free_port())
                sink_port, collector_port, metrics_port = ports
                procs = []
                try:
                    sink = subprocess.Popen([collector, 'sink', '--port', str(sink_port), '--bytes-per-sec', '10000000'], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
                    procs.append(sink); wait_port(sink_port, sink)
                    col = subprocess.Popen([collector, 'collector', '--port', str(collector_port), '--metrics-port', str(metrics_port), '--sink', f'127.0.0.1:{sink_port}', '--admission', 'credit'], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
                    procs.append(col); wait_port(metrics_port, col)
                    work = subprocess.run([producer, 'producer', '--target', f'127.0.0.1:{collector_port}', '--admission', 'credit', '--duration-ms', '200', '--rate', '10', '--producers', '1', '--start-delay-ms', '0', '--output', str(root/'out.csv')], env=env, capture_output=True, text=True, timeout=10)
                    self.assertEqual(work.returncode, 0, work.stderr)
                    self.assertEqual(json.loads(work.stdout.strip().splitlines()[-1])['completed'], 2)
                finally:
                    for p in reversed(procs):
                        if p.poll() is None: p.terminate()
                    for p in reversed(procs):
                        try: p.wait(timeout=5)
                        except subprocess.TimeoutExpired: p.kill();p.wait();self.fail('service did not stop')
                        self.assertEqual(p.returncode,0,p.stderr.read().decode(errors='replace'))
                        p.stderr.close()
                seen = {}
                namespaces = set()
                for role in ('producer','collector','sink'):
                    files = list(events.glob(role+'-*-events.jsonl'))
                    self.assertEqual(len(files), 1, files)
                    rows = [json.loads(line) for line in files[0].read_text().splitlines()]
                    trailer = rows.pop()
                    self.assertEqual(trailer['record_type'],'trailer')
                    self.assertTrue(trailer['complete'],trailer)
                    self.assertEqual(trailer['event_count'],len(rows))
                    self.assertEqual(trailer['clock'],'CLOCK_MONOTONIC')
                    namespaces.add(trailer['time_namespace'])
                    for row in rows:
                        self.assertEqual(row['role'],role)
                        key = (row['id'],row['stage'])
                        self.assertNotIn(key,seen)
                        seen[key] = row
                self.assertEqual(len(namespaces),1,namespaces)
                self.assertNotIn('unavailable',namespaces)
                for identity in (1,2):
                    stages = ('intended','created','enqueued','dequeued','sent','received','sink_completed','terminal')
                    for stage in stages: self.assertIn((identity,stage),seen)
                    intended = seen[(identity,'intended')]
                    self.assertGreaterEqual(seen[(identity,'created')]['monotonic_ns'] + intended.get('uncertainty_ns',0), intended['monotonic_ns'])
                    times = [seen[(identity,s)]['monotonic_ns'] for s in stages[1:]]
                    self.assertEqual(times,sorted(times),seen)
                    self.assertEqual(seen[(identity,'terminal')]['outcome'],'completed')


@unittest.skipUnless(EVENTS_FIXTURE, 'set PRENTO_CPP_EVENTS_FIXTURE')
class CPPRecorderFailureTest(unittest.TestCase):
    def test_scheduled_conversion_is_inside_clock_bracket(self):
        with tempfile.TemporaryDirectory() as tmp:
            result=subprocess.run([EVENTS_FIXTURE,tmp,'scheduled'],capture_output=True,text=True,timeout=5)
            self.assertEqual(result.returncode,0,result.stderr)
            before,after=map(int,result.stdout.split())
            rows=[json.loads(line) for line in next(Path(tmp).glob('producer-*-events.jsonl')).read_text().splitlines()]
            intended=rows[0]
            self.assertEqual(intended['stage'],'intended')
            self.assertGreaterEqual(intended['monotonic_ns'],before+1000000000)
            self.assertLessEqual(intended['monotonic_ns'],after+1000000000)
            self.assertGreater(intended['uncertainty_ns'],0)

    def test_capacity_overflow_emits_incomplete_trailer_and_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            result=subprocess.run([EVENTS_FIXTURE,tmp,'overflow'],capture_output=True,timeout=5)
            self.assertEqual(result.returncode,1)
            files=list(Path(tmp).glob('producer-*-events.jsonl'))
            self.assertEqual(len(files),1)
            rows=[json.loads(line) for line in files[0].read_text().splitlines()]
            self.assertEqual(rows[-1]['record_type'],'trailer')
            self.assertTrue(rows[-1]['overflow'])
            self.assertFalse(rows[-1]['complete'])
            self.assertEqual(rows[-1]['event_count'],1)

    def test_write_error_fails_process(self):
        with tempfile.TemporaryDirectory() as tmp:
            result=subprocess.run([EVENTS_FIXTURE,tmp,'write-error'],capture_output=True,timeout=5)
            self.assertEqual(result.returncode,1)


if __name__ == '__main__':
    unittest.main()
