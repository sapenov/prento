import csv
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest import mock

import compare_report as comparison
import export_events
import interop


class ComparisonReportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.binaries = {}
        self.roles = {}
        for impl in ('cpp', 'go'):
            binary = self.root / (impl + '-binary')
            binary.write_bytes((impl + '-fixture').encode())
            self.binaries[impl] = binary
            info = {'implementation': impl, 'path': str(binary), 'sha256': hashlib.sha256(binary.read_bytes()).hexdigest()}
            self.roles[impl] = {role: dict(info) for role in ('producer', 'collector', 'sink')}
            folder = self.root / impl
            folder.mkdir()
            (folder / 'environment.json').write_text(json.dumps({'impl': impl, 'role_binaries': self.roles[impl], 'argv': ['bench.py', '--output', str(folder)]}))
        self.config = {'duration_ms': 20, 'rate': 100, 'sink_rate': 1000000, 'producers': 2, 'queue_items': 16,
                       'buffer_bytes': 262144, 'bulk_bytes': 5, 'critical_bytes': 3, 'critical_fraction': .3, 'timeout_ms': 5000}
        jobs = []
        for scenario in interop.SCENARIOS:
            for admission, policy in interop.MODES:
                for impl in ('cpp', 'go'):
                    case = self.root / impl / f'{scenario}-seed-42-{admission}-{policy}-1'
                    case.mkdir()
                    roles = self.roles[impl]
                    sink = [str(self.binaries[impl]), 'sink', '--port', '9001', '--bytes-per-sec', '1000000']
                    if scenario == 'slow': sink += ['--slow-start-ms', '6.0', '--slow-ms', '6.0', '--slow-factor', '10']
                    if scenario == 'outage': sink += ['--outage-start-ms', '6.0', '--outage-ms', '6.0']
                    collector = [str(self.binaries[impl]), 'collector', '--port', '9000', '--metrics-port', '9090', '--sink', '127.0.0.1:9001', '--admission', admission, '--policy', policy, '--buffer-bytes', '262144', '--max-batch-bytes', '5', '--timeout-ms', '5000']
                    producer = [str(self.binaries[impl]), 'producer', '--target', '127.0.0.1:9000', '--admission', admission, '--duration-ms', '20', '--rate', '100', '--producers', '2', '--bulk-bytes', '5', '--critical-bytes', '3', '--critical-fraction', '.3', '--queue-items', '16', '--timeout-ms', '5000', '--seed', '42', '--output', str(case / 'outcomes.csv')]
                    if scenario == 'burst': producer += ['--burst-factor', '3']
                    counters = {'prento_reserved_bytes': 0, 'prento_reserved_peak_bytes': 5, 'prento_buffer_limit_bytes': 262144,
                                'prento_admitted_total': 2, 'prento_admitted_bytes_total': 8, 'prento_completed_total': 2,
                                'prento_failed_total': 0, 'prento_waiting_announcements': 0, 'prento_ready_batches': 0}
                    config = {**self.config, 'impl': impl, 'role_binaries': roles, 'output': str(self.root / impl),
                              'scenario': scenario, 'seed': 42, 'repeat': 1, 'admission': admission, 'policy': policy,
                              'commands': {'producer': producer, 'collector': collector, 'sink': sink},
                              'producer_summary': {'generated': 2, 'completed': 2, 'producer_drop': 0, 'failed_unknown': 0},
                              'measurements': {'collector_final_counters': counters}}
                    (case / 'run.json').write_text(json.dumps(config))
                    (case / 'collector.prom').write_text(''.join(f'{k} {v}\n' for k, v in counters.items()))
                    with (case / 'outcomes.csv').open('w', newline='') as f:
                        w = csv.writer(f)
                        w.writerow(['id', 'producer', 'class', 'bytes', 'intended_ns', 'send_ns', 'end_ns', 'latency_ms', 'producer_wait_ms', 'status'])
                        origin = 1000 if impl == 'cpp' else 100000
                        w.writerow([1, 0, 'critical', 3, origin, origin + 1000, origin + 2000, '.002', '.001', 'completed'])
                        w.writerow([2, 1, 'bulk', 5, origin + 10000000, origin + 10001000, origin + 10002000, '.002', '.001', 'completed'])
                    jobs.append({'index': len(jobs), 'impl': impl, 'scenario': scenario, 'admission': admission, 'policy': policy,
                                 'seed': 42, 'repeat': 1, 'status': 'completed', 'run_path': str((case / 'run.json').relative_to(self.root)),
                                 'metrics_path': 'metrics/' + impl + '/' + case.name})
        warmup_jobs = []
        for index, impl in enumerate(('cpp', 'go')):
            original = next(j for j in jobs if j['impl'] == impl and j['scenario'] == 'steady' and j['admission'] == 'push' and j['policy'] == 'fifo')
            original_path = self.root / original['run_path']
            target = self.root / 'warmup' / impl / original_path.parent.name
            target.parent.mkdir(parents=True)
            shutil.copytree(original_path.parent, target)
            cfg = json.loads((target / 'run.json').read_text())
            cfg['output'] = str(target.parent)
            cmd = cfg['commands']['producer']
            cmd[cmd.index('--output') + 1] = str(target / 'outcomes.csv')
            (target / 'run.json').write_text(json.dumps(cfg))
            warmup_jobs.append({**original, 'index': index, 'duration_ms': 20,
                                'run_path': str((target / 'run.json').relative_to(self.root))})
        self.manifest = {'schema_version': 1, 'status': 'execution_completed', 'profile': 'quick', 'seeds': [42], 'repeats': 1,
                         'config': self.config, 'role_binaries': self.roles, 'jobs': jobs,
                         'warmup': {'duration_ms': 20, 'jobs': warmup_jobs}, 'tail': {'status': 'not_requested', 'jobs': []}}
        self.save()

    def save(self):
        (self.root / 'comparison.json').write_text(json.dumps(self.manifest))

    def analyze(self):
        return comparison.analyze(self.root, self.binaries['cpp'], self.binaries['go'])

    def test_complete_matrix_is_valid_and_quick_cannot_support_ci(self):
        result = self.analyze()
        self.assertEqual(len(result['runs']), 32)
        self.assertIsNone(comparison.bootstrap_effect({42: [(1.0, .9)]}))

    def test_incomplete_and_duplicate_cases_rejected(self):
        self.manifest['jobs'].pop()
        self.save()
        with self.assertRaisesRegex(ValueError, 'missing|incomplete'):
            self.analyze()
        self.manifest['jobs'].append(dict(self.manifest['jobs'][0]))
        self.save()
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            self.analyze()

    def test_missing_artifact_and_wrong_order_are_rejected(self):
        path = self.root / self.manifest['jobs'][0]['run_path']
        path.unlink()
        with self.assertRaises((OSError, ValueError)):
            self.analyze()
        self.manifest['jobs'][0]['impl'] = 'go'
        self.save()
        with self.assertRaisesRegex(ValueError, 'order|duplicate'):
            self.analyze()

    def test_missing_warmup_is_rejected(self):
        self.manifest['warmup']['jobs'].pop()
        self.save()
        with self.assertRaisesRegex(ValueError, 'warmup'):
            self.analyze()

    def test_seeded_bootstrap_is_reproducible_and_paired(self):
        data = {7: [(10, 8), (20, 16), (30, 24)], 42: [(15, 12), (25, 20), (35, 28)]}
        first = comparison.bootstrap_effect(data)
        self.assertEqual(first, comparison.bootstrap_effect(data))
        self.assertAlmostEqual(first[0], 20)
        self.assertAlmostEqual(first[1], 20)

    def test_mode_bootstrap_is_unpaired_and_repeat_permutation_invariant(self):
        data = {7: ([10, 20, 30], [8, 18, 28]), 42: ([15, 25, 35], [13, 23, 33])}
        permuted = {7: ([30, 10, 20], [18, 28, 8]), 42: ([25, 35, 15], [33, 13, 23])}
        first = comparison.bootstrap_unpaired(data)
        self.assertEqual(first, comparison.bootstrap_unpaired(permuted))
        self.assertLess(first[0], first[1])

    def test_pre_send_bootstrap_is_independent_across_modes(self):
        data = {7: {'a':[10,20,30], 'b':[30,40,50]}, 42: {'a':[20,30,40], 'b':[40,50,60]}}
        permuted = {7: {'a':[30,10,20], 'b':[40,50,30]}, 42: {'a':[30,40,20], 'b':[60,40,50]}}
        result = comparison.bootstrap_multistratum(data)
        self.assertEqual(result, comparison.bootstrap_multistratum(permuted))
        self.assertLess(result[0], result[1])

    def test_presend_historical_scope_and_ratio_of_run_means(self):
        runs = []
        for seed, before, total in ((7, 1, 2), (42, 9, 10)):
            for repeat in (1, 2):
                job = {'impl':'cpp', 'scenario':'burst', 'admission':'push', 'policy':'priority',
                       'seed':seed, 'repeat':repeat}
                row = {'class':'critical', 'status':'completed', 'intended_ns':0,
                       'send_ns':before * 1000000, 'end_ns':total * 1000000}
                runs.append({'job':job, 'rows':[row]})
        # A different mode and scenario must not affect the historical comparison.
        for scenario, policy in (('burst','fifo'), ('slow','priority')):
            runs.append({'job':{**runs[0]['job'], 'scenario':scenario, 'policy':policy},
                         'rows':[{'class':'critical', 'status':'completed', 'intended_ns':0,
                                  'send_ns':1000000, 'end_ns':100000000}]})
        share, ci, count, run_count = comparison._presend_share(runs, 'cpp', 'burst')
        self.assertAlmostEqual(share, 100 * 5 / 6)
        self.assertEqual((count, run_count), (4, 4))
        self.assertAlmostEqual(ci[0], share)
        self.assertAlmostEqual(ci[1], share)
        runs[0]['rows'].append({'class':'bulk', 'status':'producer_drop'})
        self.assertIsNone(comparison._presend_share(runs, 'cpp', 'burst')[1])

    def test_full_summary_has_no_quick_warning(self):
        result = self.analyze()
        result['manifest']['profile'] = 'full'
        output = comparison.render_report(result, self.root / 'full-report')
        self.assertNotIn('A quick matrix does not support', output)
        self.assertIn('burst: priority push critical pre-send share (historical 98.7%)', output)
        self.assertIn('slow: priority push critical pre-send share (historical 98.1%)', output)
        self.assertIn('historical across-scenario claim of no consistent gain remains inconclusive', output)
        self.assertIn('burst: credit vs push, critical', output)
        self.assertNotIn('burst: no consistent credit gain', output)

    def test_credit_directions_are_local_and_require_complete_intervals(self):
        self.assertEqual(comparison._credit_direction({'valid':True, 'ci':(1, 2)}), 'favors credit')
        self.assertEqual(comparison._credit_direction({'valid':True, 'ci':(-2, -1)}), 'favors push')
        self.assertEqual(comparison._credit_direction({'valid':True, 'ci':(-1, 1)}), 'inconclusive')
        self.assertEqual(comparison._credit_direction({'valid':False, 'ci':(1, 2)}), 'inconclusive')
        self.assertEqual(comparison._credit_direction({'valid':True, 'ci':None}), 'inconclusive')

    def test_lost_or_unknown_outcome_prevents_a_positive_verdict(self):
        job = next(j for j in self.manifest['jobs'] if j['impl'] == 'cpp' and j['scenario'] == 'burst' and j['admission'] == 'push' and j['policy'] == 'fifo')
        case = (self.root / job['run_path']).parent
        config_path = case / 'run.json'
        config = json.loads(config_path.read_text())
        config['producer_summary']['completed'] = 1
        config['producer_summary']['failed_unknown'] = 1
        config_path.write_text(json.dumps(config))
        path = case / 'outcomes.csv'
        with path.open(newline='') as f:
            rows = list(csv.reader(f))
        rows[1][9] = 'failed_unknown'
        with path.open('w', newline='') as f:
            csv.writer(f).writerows(rows)
        result = self.analyze()
        effect = comparison._effect(result['runs'], 'cpp', 'burst', 'push/fifo', 'push/priority', 'critical')
        self.assertFalse(effect['valid'])
        self.assertEqual(comparison._verdict(effect), 'inconclusive')

    def test_directional_verdict_requires_a_confidence_interval_on_one_side_of_zero(self):
        for interval, expected in (((1.0, 5.0), 'held'), ((-5.0, -1.0), "didn't hold"),
                                   ((-1.0, 1.0), 'inconclusive'), ((0.0, 1.0), 'inconclusive'),
                                   ((-1.0, 0.0), 'inconclusive'), (None, 'inconclusive')):
            with self.subTest(interval=interval):
                self.assertEqual(comparison._verdict({'valid':True, 'ci':interval}), expected)
        self.assertEqual(comparison._verdict({'valid':False, 'ci':(1.0, 5.0)}), 'inconclusive')

    def test_completed_producers_must_match_collector_counters(self):
        case = (self.root / self.manifest['jobs'][0]['run_path']).parent
        config_path = case / 'run.json'
        config = json.loads(config_path.read_text())
        config['measurements']['collector_final_counters']['prento_completed_total'] = 0
        config_path.write_text(json.dumps(config))
        path = case / 'collector.prom'
        path.write_text(path.read_text().replace('prento_completed_total 2', 'prento_completed_total 0'))
        with self.assertRaisesRegex(ValueError, 'collector counters contradict'):
            self.analyze()

    def test_p99_requires_1000_samples_per_run(self):
        self.assertIsNone(comparison.run_stats(list(range(999)))['p99'])
        self.assertEqual(comparison.run_stats(list(range(1000)))['p99'], 989)

    def test_diagnostic_stage_components_preserve_uncertainty(self):
        events = {'intended': {'monotonic_ns': 100, 'uncertainty_ns': 2},
                  'created': {'monotonic_ns': 110}, 'enqueued': {'monotonic_ns': 115},
                  'dequeued': {'monotonic_ns': 135}, 'sent': {'monotonic_ns': 150}}
        self.assertEqual(comparison.stage_components(events), (10, 5, 20, 15))
        events['created']['monotonic_ns'] = 101
        self.assertIsNone(comparison.stage_components(events))
        events['created']['monotonic_ns'] = 99
        self.assertIsNone(comparison.stage_components(events))
        events['created']['monotonic_ns'] = 90
        with self.assertRaisesRegex(ValueError, 'uncertainty'):
            comparison.stage_components(events)

    def test_diagnostic_stage_shares_use_the_same_resolved_messages_and_total_latency(self):
        def events(created, enqueue, dequeue, sent, terminal):
            return {'intended':{'monotonic_ns':100, 'uncertainty_ns':2},
                    'created':{'monotonic_ns':created}, 'enqueued':{'monotonic_ns':enqueue},
                    'dequeued':{'monotonic_ns':dequeue}, 'sent':{'monotonic_ns':sent},
                    'terminal':{'monotonic_ns':terminal}}
        observed=[events(110,120,130,140,200), events(120,130,140,150,300),
                  events(101,110,120,130,200)]
        summary=comparison.diagnostic_stage_summary(observed)
        self.assertEqual(summary['n'],2)
        self.assertEqual(summary['uncertain'],1)
        self.assertEqual(summary['means'],[.000015,.00001,.00001,.00001])
        for actual,expected in zip(summary['shares'],[10,20/3,20/3,20/3]):
            self.assertAlmostEqual(actual,expected)
        self.assertIsNone(comparison.diagnostic_stage_summary([])['shares'])

    def test_different_diagnostic_cpp_requires_explicit_verified_binary(self):
        diag_binary = self.root / 'diagnostic-cpp'
        diag_binary.write_bytes(b'diagnostic-cpp')
        diag_hash = hashlib.sha256(diag_binary.read_bytes()).hexdigest()
        manifest = {'role_binaries': {'cpp': {r:{'implementation':'cpp','sha256':diag_hash} for r in ('producer','collector','sink')},
                                      'go': self.roles['go']}}
        baseline = {'digests': {impl:self.roles[impl]['producer']['sha256'] for impl in ('cpp','go')}}
        with self.assertRaisesRegex(ValueError, 'diagnostic.*identity'):
            comparison.diagnostic_identities(manifest,baseline)
        digests, differs = comparison.diagnostic_identities(manifest,baseline,diag_binary)
        self.assertTrue(differs)
        self.assertEqual(digests['cpp'],diag_hash)

    def test_saturation_windows_and_inconclusive_unknowns(self):
        rows = [
            {'id': '1', 'bytes': '1000000', 'intended_ns': '0', 'end_ns': str(20*10**9), 'status': 'completed'},
            {'id': '2', 'bytes': '500000', 'intended_ns': '1', 'end_ns': str(25*10**9), 'status': 'completed'},
            {'id': '3', 'bytes': '1', 'intended_ns': '2', 'end_ns': str(35*10**9), 'status': 'completed'},
            {'id': '4', 'bytes': '1', 'intended_ns': '3', 'end_ns': '4', 'status': 'producer_drop'},
        ]
        stats = comparison.saturation_summary(rows, 30000)
        self.assertEqual([b['completed'] for b in stats['bins']], [1, 1, 0])
        self.assertEqual(stats['completed_after_offer'], 1)
        self.assertAlmostEqual(stats['steady_megabytes_per_second'], 1.5 / 15)
        low = {'generated': 1000, 'producer_drop': 0, 'completed_after_offer': 0, 'failed_unknown': 0,
               'steady_messages_per_second': 100, 'steady_megabytes_per_second': 1,
               'bins': [{'messages_per_second': 100, 'megabytes_per_second': 1} for _ in range(3)]}
        high = {**low, 'producer_drop': 10}
        self.assertEqual(comparison.saturation_assess(low, high), 'observed_plateau_with_backlog')
        high['failed_unknown'] = 1
        self.assertEqual(comparison.saturation_assess(low, high), 'inconclusive')

    def test_monotonic_job_times_must_not_overlap(self):
        good = [{'started_monotonic_ns': 10, 'finished_monotonic_ns': 20},
                {'started_monotonic_ns': 20, 'finished_monotonic_ns': 30}]
        comparison._validate_temporal_order(good)
        good[1]['started_monotonic_ns'] = 19
        with self.assertRaisesRegex(ValueError, 'overlap'):
            comparison._validate_temporal_order(good)

    def test_raw_artifact_hash_detects_modified_ledger(self):
        job = dict(self.manifest['jobs'][0])
        case = (self.root / job['run_path']).parent
        job['artifacts'] = {}
        for name in ('run.json', 'outcomes.csv', 'collector.prom'):
            path = case / name
            job['artifacts'][name] = {'path': str(path.relative_to(self.root)), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
        comparison._validate_artifacts(self.root.resolve(), job)
        with (case / 'outcomes.csv').open('a') as f:
            f.write('tampered\n')
        with self.assertRaisesRegex(ValueError, 'artifact.*hash'):
            comparison._validate_artifacts(self.root.resolve(), job)

    def test_engineering_inventory_requires_matching_totals_and_source_hash(self):
        digest = 'a' * 64
        inventory = {'cpp': {'files': [{'path':'src/a.cpp', 'sha256':digest, 'physical':3, 'nonblank':2, 'code_bearing':1}],
                             'totals': {'physical':3, 'nonblank':2, 'code_bearing':1}},
                     'go': {'files': [{'path':'go/cmd/a.go', 'sha256':digest, 'physical':5, 'nonblank':4, 'code_bearing':3}],
                            'totals': {'physical':5, 'nonblank':4, 'code_bearing':3}}}
        comparison._validate_inventory(inventory, {'src/a.cpp':digest, 'go/cmd/a.go':digest})
        comparison._validate_inventory(inventory, {'src/a.cpp':'b'*64, 'go/cmd/a.go':digest}, {'src/a.cpp':digest})
        inventory['cpp']['totals']['physical'] = 4
        with self.assertRaisesRegex(ValueError, 'inventory'):
            comparison._validate_inventory(inventory, {'src/a.cpp':digest, 'go/cmd/a.go':digest})

    def test_report_outputs_do_not_overwrite_existing_evidence(self):
        path = self.root / 'existing.svg'
        path.write_text('original')
        with self.assertRaises(FileExistsError):
            comparison._write_new(path, 'replacement')
        self.assertEqual(path.read_text(), 'original')

    def test_report_never_claims_quick_ci_or_missing_data(self):
        result = self.analyze()
        report = comparison.render_report(result, self.root / 'report')
        self.assertIn('inconclusive', report.lower())
        self.assertIn('unavailable', report.lower())
        self.assertIn('not collected', report.lower())
        self.assertNotIn('95% CI: 0.00', report)
        self.assertIn('direction inconclusive; magnitude inconclusive', report)
        self.assertIn('benchmark did not inject corruption', report)

    def test_report_labels_diagnostic_shares_and_message_export(self):
        result=self.analyze()
        case={'impl':'go','scenario':'burst','mode':'push/fifo','seed':42,'repeat':1,'class':'critical',
              'n':2,'uncertain':1,'uncertainty_ns':2,'means':[.1,.2,.3,.4],
              'shares':[10,20,30,20],'overhead_pct':1,'paired_n':2,'outcome_changes':0,
              'off_path':self.root/'off/run.json','on_path':self.root/'on/run.json'}
        result['diagnostics']={'root':self.root/'diagnostic', 'cases':[case], 'cpp_differs':False,
            'cpp_digest':result['digests']['cpp'], 'image_declared_match':False,
            'manifest':{'config':{'duration_ms':20,'rate':100,'critical_fraction':.05,'queue_items':16,
                                  'buffer_bytes':262144,'sink_rate':4194304},
                        'scenarios':['burst'],'seeds':[42],'repeats':1}}
        output=comparison.render_report(result,self.root/'with-diagnostics')
        self.assertIn('sum of scheduled-to-producer-terminal latency',output)
        self.assertIn('| 2 | 10.00% | 20.00% | 30.00% | 20.00% | 80.00% |',output)
        self.assertIn('python3 scripts/export_events.py --input ',output)
        self.assertIn('The export contains diagnostic messages only',output)
        self.assertIn('completed is sink service completion',output)

    def test_diagnostic_export_link_requires_the_regenerated_validated_content(self):
        candidate=self.root/'provided.csv'
        candidate.write_bytes(b'header\r\nrow\r\n')
        def regenerate(root, output):
            Path(output).write_bytes(b'header\r\nrow\r\n')
            return 1
        with mock.patch.object(export_events,'export',side_effect=regenerate):
            verified=comparison.validate_diagnostic_export(self.root/'diagnostic',candidate)
            self.assertEqual(verified['path'],candidate.resolve())
            self.assertEqual(verified['rows'],1)
            candidate.write_bytes(b'header\r\ntampered\r\n')
            with self.assertRaisesRegex(ValueError,'diagnostic export'):
                comparison.validate_diagnostic_export(self.root/'diagnostic',candidate)

    def test_report_links_the_explicit_verified_diagnostic_export(self):
        result=self.analyze()
        result['diagnostics']={'root':self.root/'diagnostic','cases':[], 'cpp_differs':False,
            'cpp_digest':result['digests']['cpp'], 'image_declared_match':False,
            'export':{'path':self.root/'provided.csv','rows':1,'sha256':'a'*64},
            'manifest':{'config':{'duration_ms':20,'rate':100,'critical_fraction':.05,'queue_items':16,
                                  'buffer_bytes':262144,'sink_rate':4194304},
                        'scenarios':['burst'],'seeds':[42],'repeats':1}}
        output=comparison.render_report(result,self.root/'report-export')
        self.assertIn('[Validated diagnostic per-message CSV](<../provided.csv>)',output)
        self.assertIn('1 message rows',output)

    def test_tail_report_labels_completion_conditioning_and_offered_duration(self):
        result=self.analyze()
        original=next(run for run in result['runs'] if run['job']['impl']=='cpp'
                      and run['job']['scenario']=='burst' and run['job']['admission']=='push'
                      and run['job']['policy']=='fifo')
        job={**original['job'], 'seed':42, 'repeat':1, 'duration_ms':397830}
        rows=[dict(row) for row in original['rows']]
        next(row for row in rows if row['class']=='bulk')['status']='producer_drop'
        result['tail_runs']=[{**original, 'job':job, 'rows':rows}]
        output=comparison.render_report(result,self.root/'with-tail')
        self.assertIn('Tail latency statistics use completed messages only',output)
        self.assertIn('Seed | Repeat | Offered duration ms | Class | Generated | Completed n | Drops | Unknown',output)
        self.assertIn('| cpp | burst | push/fifo | 42 | 1 | 397830 | bulk | 1 | 0 | 1 | 0 |',output)

    def test_go_gc_sidecars_use_recorded_files_and_hashes(self):
        job = next(j for j in self.manifest['jobs'] if j['impl'] == 'go')
        case = (self.root / job['run_path']).parent
        config_path = case / 'run.json'
        config = json.loads(config_path.read_text())
        folder = case / 'gc'
        folder.mkdir()
        config['measurements']['go_gc_files'] = {}
        job['gc_sidecars'] = {}
        for role in ('producer', 'collector', 'sink'):
            data = {'schema_version': 1, 'role': role,
                    'memstats_pause_total_ns': {'start': 10, 'end': 100010, 'delta': 100000},
                    'gc_pause_histogram': {'metric': '/sched/pauses/total/gc:seconds',
                                           'buckets_seconds': ['-Inf', 0, '+Inf'],
                                           'counts_start': [0, 0], 'counts_end': [0, 1], 'counts_delta': [0, 1]}}
            path = folder / (role + '-123-gc.json')
            path.write_text(json.dumps(data))
            config['measurements']['go_gc_files'][role] = str(path.relative_to(case))
            job['gc_sidecars'][role] = {'path': str(path.relative_to(self.root)), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
        config_path.write_text(json.dumps(config))
        self.save()
        result = self.analyze()
        run = next(r for r in result['runs'] if r['job']['run_path'] == job['run_path'])
        self.assertEqual(run['gc']['producer'], {'pause_ns': 100000, 'pause_count': 1})
        (folder / 'producer-123-gc.json').write_text('{}')
        with self.assertRaisesRegex(ValueError, 'hash'):
            self.analyze()

    def test_launcher_resource_sidecars_are_verified(self):
        job = self.manifest['jobs'][0]
        case = (self.root / job['run_path']).parent
        config_path = case / 'run.json'
        config = json.loads(config_path.read_text())
        launcher = self.root / 'launcher'
        launcher.write_bytes(b'launcher')
        launcher_info = {'path': str(launcher), 'sha256': hashlib.sha256(launcher.read_bytes()).hexdigest()}
        measurements = config['measurements']
        measurements.update({'resource_method': 'tiny_launcher_wait4_v1', 'resource_launcher': launcher_info, 'resource_files': {}})
        config['exact_resources'] = True
        config['launch_commands'] = {}
        job['resources'] = {}
        for index, role in enumerate(('producer', 'collector', 'sink')):
            measurements[role + '_cpu_seconds'] = job['resources'][role + '_cpu_seconds'] = .5
            measurements[role + '_peak_rss_kib'] = job['resources'][role + '_peak_rss_kib'] = 1000
            path = case / 'resources' / (role + '.json')
            path.parent.mkdir(exist_ok=True)
            path.write_text(json.dumps({'schema_version': 1, 'child_pid': 123+index, 'cpu_seconds': .5,
                                        'peak_rss_kib': 1000, 'exit_code': 0, 'term_signal': 0, 'exec_errno': 0, 'wait_status': 0}))
            measurements['resource_files'][role] = {'path': str(path.relative_to(case)), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
            config['launch_commands'][role] = [str(launcher), str(path), '--'] + config['commands'][role]
        config_path.write_text(json.dumps(config))
        run = {'config': config, 'job': job, 'path': config_path, 'gc': {}}
        manifest = {'instrumentation': {'exact_resources': True, 'resource_launcher': launcher_info}}
        comparison._validate_measurements(run, manifest)
        path = case / measurements['resource_files']['producer']['path']
        path.write_text('{}')
        with self.assertRaisesRegex(ValueError, 'resource.*hash'):
            comparison._validate_measurements(run, manifest)

        data = {'schema_version': 1, 'child_pid': 123, 'cpu_seconds': .5, 'peak_rss_kib': 1000,
                'exit_code': 0, 'term_signal': 9, 'exec_errno': 0, 'wait_status': 9}
        path.write_text(json.dumps(data))
        measurements['resource_files']['producer']['sha256'] = hashlib.sha256(path.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError, 'resource sidecar'):
            comparison._validate_measurements(run, manifest)


if __name__ == '__main__':
    unittest.main()
