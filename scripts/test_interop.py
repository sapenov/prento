import csv
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import interop


class InteropValidationTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.cpp, self.go = self.root / 'cpp-bin', self.root / 'go-bin'
        self.cpp.write_bytes(b'cpp fixture')
        self.go.write_bytes(b'go fixture')
        self.data = self.root / 'runs'
        self.paths = {'cpp': self.cpp, 'go': self.go}
        self.digests = {k: hashlib.sha256(p.read_bytes()).hexdigest() for k, p in self.paths.items()}
        for impl in interop.IMPLEMENTATIONS:
            folder = self.data / impl
            folder.mkdir(parents=True)
            names = interop.role_implementations(impl)
            roles = {role: {'implementation': kind, 'path': str(self.paths[kind]), 'sha256': self.digests[kind]}
                     for role, kind in names.items()}
            (folder / 'environment.json').write_text(json.dumps({'impl': impl, 'role_binaries': roles, 'argv': ['bench.py', '--output', str(folder)]}))
            for scenario in interop.SCENARIOS:
                for admission, policy in interop.MODES:
                    case = folder / f'{scenario}-42-{admission}-{policy}'
                    case.mkdir()
                    conf = {'impl': impl, 'role_binaries': roles, 'scenario': scenario, 'seed': 42,
                            'repeat': 1, 'admission': admission, 'policy': policy,
                            'duration_ms': 20, 'rate': 100, 'sink_rate': 1000000, 'producers': 2,
                            'queue_items': 16, 'buffer_bytes': 262144, 'bulk_bytes': 5,
                            'critical_bytes': 3, 'critical_fraction': .3, 'timeout_ms': 5000, 'output': str(folder),
                            'producer_summary': {'generated': 2, 'completed': 2, 'failed_unknown': 0, 'producer_drop': 0},
                            'measurements': {'collector_final_counters': {'prento_reserved_bytes': 0, 'prento_reserved_peak_bytes': 5, 'prento_buffer_limit_bytes': 262144, 'prento_admitted_total': 2, 'prento_admitted_bytes_total': 8, 'prento_completed_total': 2, 'prento_failed_total': 0, 'prento_waiting_announcements': 0, 'prento_ready_batches': 0}},
                            'commands': {r: [str(self.paths[k]), r] for r, k in names.items()}}
                    sink = [str(self.paths[names['sink']]), 'sink', '--port', '9001', '--bytes-per-sec', '1000000']
                    if scenario == 'slow':
                        sink += ['--slow-start-ms', '6.0', '--slow-ms', '6.0', '--slow-factor', '10']
                    if scenario == 'outage':
                        sink += ['--outage-start-ms', '6.0', '--outage-ms', '6.0']
                    collector = [str(self.paths[names['collector']]), 'collector', '--port', '9000', '--metrics-port', '9090', '--sink', '127.0.0.1:9001', '--admission', admission, '--policy', policy, '--buffer-bytes', '262144', '--max-batch-bytes', '5', '--timeout-ms', '5000']
                    producer = [str(self.paths[names['producer']]), 'producer', '--target', '127.0.0.1:9000', '--admission', admission, '--duration-ms', '20', '--rate', '100', '--producers', '2', '--bulk-bytes', '5', '--critical-bytes', '3', '--critical-fraction', '0.3', '--queue-items', '16', '--timeout-ms', '5000', '--seed', '42', '--output', str(case / 'outcomes.csv')]
                    if scenario == 'burst':
                        producer += ['--burst-factor', '3']
                    conf['commands'] = {'producer': producer, 'collector': collector, 'sink': sink}
                    (case / 'run.json').write_text(json.dumps(conf))
                    (case / 'collector.prom').write_text(''.join(f'{k} {v}\n' for k, v in conf['measurements']['collector_final_counters'].items()))
                    # Absolute clock origins deliberately differ; only relative intended offsets match.
                    origin = 1000 if impl.startswith('cpp') else 100000
                    with (case / 'outcomes.csv').open('w', newline='') as f:
                        writer = csv.writer(f)
                        writer.writerow(['id', 'producer', 'class', 'bytes', 'intended_ns', 'send_ns', 'end_ns', 'latency_ms', 'producer_wait_ms', 'status'])
                        writer.writerow([1, 0, 'critical', 3, origin, origin + 1000, origin + 2000, '.002', '.001', 'completed'])
                        writer.writerow([2, 1, 'bulk', 5, origin + 10000000, origin + 10001000, origin + 10002000, '.002', '.001', 'completed'])

    def validate(self):
        return interop.validate(self.data, self.cpp, self.go, seeds=[42], repeats=1)

    def case(self, impl='go-cpp', scenario='burst', admission='credit', policy='priority'):
        return self.data / impl / f'{scenario}-42-{admission}-{policy}'

    def update_config(self, case, fn):
        p = case / 'run.json'
        obj = json.loads(p.read_text())
        fn(obj)
        p.write_text(json.dumps(obj))

    def test_full_matrix_matches_with_different_clock_origins(self):
        result = self.validate()
        self.assertEqual(result['trials'], 64)
        self.assertEqual(result['messages'], 128)

    def test_missing_and_duplicate_trial_rejected(self):
        case = self.case()
        clone = case.parent / 'duplicate'
        shutil.copytree(case, clone)
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            self.validate()
        shutil.rmtree(clone)
        shutil.rmtree(case)
        with self.assertRaisesRegex(ValueError, 'missing'):
            self.validate()

    def test_workload_mismatch_rejected(self):
        path = self.case() / 'outcomes.csv'
        with path.open(newline='') as f:
            rows = list(csv.reader(f))
        rows[2][4] = str(int(rows[2][4]) + 1)
        with path.open('w', newline='') as f:
            csv.writer(f).writerows(rows)
        with self.assertRaisesRegex(ValueError, 'workload'):
            self.validate()

    def test_failed_or_empty_outcomes_rejected(self):
        path = self.case() / 'outcomes.csv'
        original = path.read_text()
        path.write_text(original.replace('completed', 'failed_unknown', 1))
        with self.assertRaisesRegex(ValueError, 'outcome|summary'):
            self.validate()
        path.write_text(original.splitlines()[0] + '\n')
        with self.assertRaisesRegex(ValueError, 'empty|summary'):
            self.validate()

    def test_duplicate_message_id_rejected(self):
        path = self.case() / 'outcomes.csv'
        with path.open(newline='') as f:
            rows = list(csv.reader(f))
        rows[2][0] = rows[1][0]
        with path.open('w', newline='') as f:
            csv.writer(f).writerows(rows)
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            self.validate()

    def test_wrong_role_identity_and_hash_rejected(self):
        case = self.case()
        self.update_config(case, lambda c: c['role_binaries']['collector'].__setitem__('sha256', '0' * 64))
        with self.assertRaisesRegex(ValueError, 'role|hash|identity'):
            self.validate()

    def test_valid_single_class_workload_is_not_rejected(self):
        path = self.case() / 'outcomes.csv'
        path.write_text(path.read_text().replace('critical,3,', 'bulk,5,'))
        conf = json.loads((path.parent / 'run.json').read_text())
        conf['critical_fraction'] = 0
        conf['measurements']['collector_final_counters']['prento_admitted_bytes_total'] = 10
        metrics = path.parent / 'collector.prom'
        metrics.write_text(metrics.read_text().replace('prento_admitted_bytes_total 8', 'prento_admitted_bytes_total 10'))
        with path.open(newline='') as f:
            rows = list(csv.DictReader(f))
        result, _ = interop.validate_workload(rows, conf, path.parent)
        self.assertEqual(result['classes']['critical']['generated'], 0)

    def test_class_sequence_must_match_seed_and_fraction(self):
        path = self.case() / 'outcomes.csv'
        with path.open(newline='') as f:
            rows = list(csv.reader(f))
        rows[1][2:4], rows[2][2:4] = ['bulk', '5'], ['critical', '3']
        with path.open('w', newline='') as f:
            csv.writer(f).writerows(rows)
        with self.assertRaisesRegex(ValueError, 'seed|class'):
            self.validate()

    def test_wrong_recorded_output_root_rejected(self):
        def alter(config):
            cmd = config['commands']['producer']
            index = cmd.index('--output') + 1
            cmd[index] = '/unrelated/' + self.case().name + '/outcomes.csv'
        self.update_config(self.case(), alter)
        with self.assertRaisesRegex(ValueError, 'output|command'):
            self.validate()

    def test_windows_drive_with_forward_slashes_is_portable(self):
        case = self.case()
        config = json.loads((case / 'run.json').read_text())
        config['output'] = 'C:/original/results/cpp'
        cmd = config['commands']['producer']
        cmd[cmd.index('--output') + 1] = config['output'] + '/' + case.name + '/outcomes.csv'
        interop.validate_commands(config, case)

    def test_extreme_fraction_cannot_contradict_class(self):
        case = self.case()
        conf = json.loads((case / 'run.json').read_text())
        conf['critical_fraction'] = 1
        with (case / 'outcomes.csv').open(newline='') as f:
            rows = list(csv.DictReader(f))
        with self.assertRaisesRegex(ValueError, 'class.*fraction'):
            interop.validate_workload(rows, conf, case)

    def test_zero_producers_is_rejected_as_invalid_configuration(self):
        case = self.case()
        conf = json.loads((case / 'run.json').read_text())
        conf['producers'] = 0
        with (case / 'outcomes.csv').open(newline='') as f:
            rows = list(csv.DictReader(f))
        with self.assertRaisesRegex(ValueError, 'configuration'):
            interop.validate_workload(rows, conf, case)

    def test_different_workload_configuration_rejected(self):
        self.update_config(self.case(), lambda c: c.__setitem__('rate', 200))
        with self.assertRaisesRegex(ValueError, 'config'):
            self.validate()

    def test_commands_must_match_recorded_configuration(self):
        def alter(config):
            cmd = config['commands']['producer']
            cmd[cmd.index('--rate') + 1] = '200'
        self.update_config(self.case(), alter)
        with self.assertRaisesRegex(ValueError, 'command|config'):
            self.validate()

    def test_raw_collector_metrics_must_match_metadata(self):
        path = self.case() / 'collector.prom'
        path.write_text(path.read_text().replace('prento_failed_total 0', 'prento_failed_total 1'))
        with self.assertRaisesRegex(ValueError, 'metrics|counters'):
            self.validate()

    def test_final_ready_queue_must_be_empty(self):
        case = self.case()
        self.update_config(case, lambda c: c['measurements']['collector_final_counters'].__setitem__('prento_ready_batches', 1))
        path = case / 'collector.prom'
        path.write_text(path.read_text().replace('prento_ready_batches 0', 'prento_ready_batches 1'))
        with self.assertRaisesRegex(ValueError, 'counters'):
            self.validate()

    def test_incomplete_trial_directory_is_not_ignored(self):
        (self.data / 'go' / 'incomplete').mkdir()
        with self.assertRaisesRegex(ValueError, 'incomplete'):
            self.validate()

    def test_recorded_paths_remain_valid_after_artifacts_move(self):
        for impl in interop.IMPLEMENTATIONS:
            folder = self.data / impl
            env_path = folder / 'environment.json'
            environment = json.loads(env_path.read_text())
            for role, item in environment['role_binaries'].items():
                item['path'] = '/original/bin/' + item['implementation']
            environment['argv'] = ['bench.py', '--output', '/original/results/' + impl]
            env_path.write_text(json.dumps(environment))
            for path in folder.glob('*/run.json'):
                config = json.loads(path.read_text())
                config['role_binaries'] = environment['role_binaries']
                config['output'] = '/original/results/' + impl
                for role, cmd in config['commands'].items():
                    cmd[0] = environment['role_binaries'][role]['path']
                    if role == 'producer':
                        cmd[cmd.index('--output') + 1] = config['output'] + '/' + path.parent.name + '/outcomes.csv'
                path.write_text(json.dumps(config))
        self.assertEqual(self.validate()['trials'], 64)

    def test_seeded_oracle_matches_cpp_known_vectors(self):
        generator = interop.mt19937_64(42)
        self.assertEqual([next(generator) for _ in range(5)], [13930160852258120406, 11788048577503494824,
                         13874630024467741450, 2513787319205155662, 16662371453428439381])

    def test_seeded_oracle_against_cpp_fixture_across_twists(self):
        helper = os.environ.get('PRENTO_CPP_MT_FIXTURE')
        if not helper:
            self.skipTest('set PRENTO_CPP_MT_FIXTURE to compiled C++ fixture')
        for seed in (0, 7, 42, 2026, 2**64-1):
            expected = [int(x) for x in subprocess.check_output([helper, str(seed), '625'], text=True).splitlines()]
            generator = interop.mt19937_64(seed)
            self.assertEqual([next(generator) for _ in range(625)], expected)


if __name__ == '__main__':
    unittest.main()
