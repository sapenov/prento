#!/usr/bin/env python3
"""Validate and report a recorded paired C++/Go comparison; never invent measurements."""
import argparse
import csv
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import random
import shlex
import statistics
import tempfile
from html import escape

import interop
import report

ROLES = ('producer', 'collector', 'sink')
IMPLS = ('cpp', 'go')
SCENARIOS = interop.SCENARIOS
MODES = interop.MODES
OUTPUT_FILES = ('REPORT.md', 'latency-cdf.svg', 'priority-effects.svg', 'pre-send.svg', 'resources.svg', 'cpu.svg', 'gc.svg', 'diagnostic-stages.svg', 'saturation-messages.svg', 'saturation-megabytes.svg')


def nearest(values, p):
    return sorted(values)[max(0, math.ceil(len(values) * p) - 1)] if values else None


def run_stats(values):
    """P99 is emitted only for a single run containing at least 1,000 samples."""
    return {'n': len(values), 'mean': statistics.mean(values) if values else None,
            'median': statistics.median(values) if values else None,
            'p90': nearest(values, .9), 'p99': nearest(values, .99) if len(values) >= 1000 else None}


def bootstrap_effect(pairs, samples=3000, seed=1729):
    """Fixed-seed bootstrap of paired run means, resampling repeats within seed."""
    groups = [pairs[k] for k in sorted(pairs)]
    if len(groups) < 2 or any(len(group) < 2 for group in groups):
        return None
    rng = random.Random(seed)
    effects = []
    for _ in range(samples):
        sampled = [[group[rng.randrange(len(group))] for _ in group] for group in groups]
        before = statistics.mean(statistics.mean(pair[0] for pair in group) for group in sampled)
        after = statistics.mean(statistics.mean(pair[1] for pair in group) for group in sampled)
        if before <= 0:
            return None
        effects.append(100 * (1 - after / before))
    return (nearest(effects, .025), nearest(effects, .975))


def bootstrap_value(groups, samples=3000, seed=1729):
    groups = [groups[k] for k in sorted(groups)]
    if len(groups) < 2 or any(len(group) < 2 for group in groups):
        return None
    rng = random.Random(seed)
    values = [statistics.mean(statistics.mean(group[rng.randrange(len(group))] for _ in group)
                              for group in groups) for _ in range(samples)]
    return nearest(values, .025), nearest(values, .975)


def bootstrap_unpaired(groups, samples=3000, seed=1729):
    """Independently resample each mode's repeats within each fixed workload seed."""
    ordered = [(sorted(groups[k][0]), sorted(groups[k][1])) for k in sorted(groups)]
    if len(ordered) < 2 or any(len(a) < 2 or len(b) < 2 for a,b in ordered):
        return None
    rng = random.Random(seed)
    effects = []
    for _ in range(samples):
        before = statistics.mean(statistics.mean(a[rng.randrange(len(a))] for _ in a) for a,_ in ordered)
        after = statistics.mean(statistics.mean(b[rng.randrange(len(b))] for _ in b) for _,b in ordered)
        if before <= 0: return None
        effects.append(100*(1-after/before))
    return nearest(effects,.025), nearest(effects,.975)


def bootstrap_multistratum(groups, samples=3000, seed=1729):
    """Resample each scenario/mode's repeats independently within each seed."""
    ordered = [[sorted(groups[seed][key]) for key in sorted(groups[seed])] for seed in sorted(groups)]
    if len(ordered) < 2 or any(not strata or any(len(values) < 2 for values in strata) for strata in ordered):
        return None
    rng = random.Random(seed)
    estimates = []
    for _ in range(samples):
        estimates.append(statistics.mean(statistics.mean(statistics.mean(values[rng.randrange(len(values))] for _ in values)
                                                         for values in strata) for strata in ordered))
    return nearest(estimates,.025), nearest(estimates,.975)


def absolute_summary(group, kind):
    run_values = []
    for run in group:
        values = [report.latency_parts(row)[2] for row in run['rows'] if row['class'] == kind and row['status'] == 'completed']
        run_values.append((run['job']['seed'], run_stats(values)))
    result = {'n': sum(stats['n'] for _, stats in run_values)}
    for metric in ('mean', 'median', 'p90', 'p99'):
        grouped = {}
        for seed, stats in run_values:
            if stats[metric] is not None:
                grouped.setdefault(seed, []).append(stats[metric])
        if sum(map(len, grouped.values())) != len(run_values):
            result[metric] = (None, None)
        else:
            value = statistics.mean(statistics.mean(v) for v in grouped.values())
            result[metric] = (value, bootstrap_value(grouped))
    return result


def safe_path(root, relative):
    if not isinstance(relative, str):
        raise ValueError('missing relative artifact path')
    path = (root / relative).resolve()
    try:
        path.relative_to(root)
    except ValueError as exc:
        raise ValueError('artifact path escapes comparison root') from exc
    return path


def _validate_temporal_order(jobs):
    previous_end = None
    for job in jobs:
        start, end = job.get('started_monotonic_ns'), job.get('finished_monotonic_ns')
        if (not isinstance(start, int) or not isinstance(end, int) or start < 0 or end < start
                or (previous_end is not None and start < previous_end)):
            raise ValueError('comparison jobs overlap or lack monotonic timing evidence')
        previous_end = end


def _validate_artifacts(root, job):
    run_path = safe_path(root, job['run_path'])
    artifacts = job.get('artifacts')
    expected = ('run.json', 'outcomes.csv', 'collector.prom')
    if not isinstance(artifacts, dict) or set(artifacts) != set(expected):
        raise ValueError('missing finalized trial artifact hashes')
    for name in expected:
        info = artifacts[name]
        if not isinstance(info, dict): raise ValueError('invalid trial artifact metadata')
        path = safe_path(root, info.get('path'))
        if path != run_path.parent / name or interop.file_hash(path) != info.get('sha256'):
            raise ValueError('trial artifact path or hash mismatch: ' + name)



def _read_run(root, job, manifest, environments, digests, tail=False):
    if manifest.get('instrumentation', {}).get('resource_method') == 'tiny_launcher_wait4_v1':
        _validate_artifacts(root, job)
    path = safe_path(root, job['run_path'])
    config = json.loads(path.read_text())
    impl = job['impl']
    for key in ('impl', 'scenario', 'admission', 'policy', 'seed', 'repeat'):
        if config.get(key) != job.get(key): raise ValueError('job/config mismatch: ' + key)
    if job.get('duration_ms', config.get('duration_ms')) != config.get('duration_ms'):
        raise ValueError('job/config mismatch: duration')
    for key in interop.COMMON:
        expected = job['duration_ms'] if tail and key == 'duration_ms' else manifest['config'].get(key)
        if config.get(key) != expected: raise ValueError('trial configuration mismatch: ' + key)
    if (not isinstance(config['producers'], int) or not 1 <= config['producers'] <= 256
            or not isinstance(config['duration_ms'], int) or not 1 <= config['duration_ms'] <= 3600000
            or not isinstance(config['rate'], (int, float)) or not math.isfinite(config['rate']) or not 0 < config['rate'] <= 1000000
            or not isinstance(config['critical_fraction'], (int, float)) or not math.isfinite(config['critical_fraction']) or not 0 <= config['critical_fraction'] <= 1
            or not isinstance(config['sink_rate'], (int, float)) or not math.isfinite(config['sink_rate']) or config['sink_rate'] <= 0
            or not isinstance(config['buffer_bytes'], int) or not 1 <= config['buffer_bytes'] <= 1073741824
            or not isinstance(config['queue_items'], int) or not 1 <= config['queue_items'] <= 100000
            or not isinstance(config['timeout_ms'], int) or not 1 <= config['timeout_ms'] <= 60000
            or any(not isinstance(config[k], int) or not 1 <= config[k] <= min(16777216, config['buffer_bytes']) for k in ('critical_bytes', 'bulk_bytes'))):
        raise ValueError('invalid trial configuration')
    roles = config.get('role_binaries')
    if roles != manifest['role_binaries'].get(impl) or roles != environments[impl].get('role_binaries'):
        raise ValueError('role provenance mismatch')
    for role in ROLES:
        role_info = roles[role]
        command = config.get('commands', {}).get(role, [])
        if (role_info.get('implementation') != impl or role_info.get('sha256') != digests[impl]
                or len(command) < 2 or command[0] != role_info.get('path') or command[1] != role):
            raise ValueError('role identity or command mismatch: ' + role)
    interop.validate_commands(config, path.parent)
    with (path.parent / 'outcomes.csv').open(newline='') as f:
        rows = list(csv.DictReader(f))
    if not rows: raise ValueError('empty outcome ledger')
    ids = [int(row['id']) for row in rows]
    if min(ids) < 1 or len(set(ids)) != len(ids): raise ValueError('duplicate or invalid message ID')
    stats = report.summarize(rows, config['duration_ms'])
    summary = config.get('producer_summary', {})
    if 'producer_summary' in job and job['producer_summary'] != summary:
        raise ValueError('job and trial producer summaries disagree')
    for key in ('generated', 'completed', 'failed_unknown', 'producer_drop'):
        if summary.get(key) != stats[key]: raise ValueError('producer summary mismatch: ' + key)
    ordered = sorted(rows, key=lambda row: int(row['id']))
    origin = int(ordered[0]['intended_ns'])
    offset = 0
    duration = int(config['duration_ms']) * 1000000
    generator = interop.mt19937_64(config['seed'])
    threshold = int(config['critical_fraction'] * 1000000)
    for i, row in enumerate(ordered, 1):
        kind = 'critical' if next(generator) % 1000000 < threshold else 'bulk'
        if (int(row['id']) != i or int(row['producer']) != (i - 1) % config['producers']
                or row['class'] != kind or int(row['bytes']) != config[kind + '_bytes']
                or int(row['intended_ns']) - origin != offset or offset >= duration):
            raise ValueError('seeded workload mismatch')
        multiplier = 3 if config['scenario'] == 'burst' and duration * .3 <= offset < duration * .5 else 1
        offset += int(1e9 / (config['rate'] * multiplier))
    if offset < duration: raise ValueError('incomplete offered schedule')
    metrics = {}
    for line in (path.parent / 'collector.prom').read_text().splitlines():
        parts = line.split()
        if len(parts) != 2 or parts[0] in metrics: raise ValueError('invalid collector metrics')
        metrics[parts[0]] = int(parts[1])
    if metrics != config.get('measurements', {}).get('collector_final_counters'):
        raise ValueError('collector metrics disagree with recorded counters')
    if (metrics.get('prento_buffer_limit_bytes') != config['buffer_bytes']
            or not 0 <= metrics.get('prento_reserved_peak_bytes', -1) <= config['buffer_bytes']):
        raise ValueError('collector budget mismatch')
    if stats['failed_unknown'] == 0:
        expected = {'prento_reserved_bytes': 0, 'prento_waiting_announcements': 0, 'prento_ready_batches': 0,
                    'prento_admitted_total': stats['completed'], 'prento_completed_total': stats['completed'],
                    'prento_failed_total': 0,
                    'prento_admitted_bytes_total': sum(int(row['bytes']) for row in rows if row['status'] == 'completed')}
        if any(metrics.get(k) != v for k, v in expected.items()):
            raise ValueError('collector counters contradict fully known producer outcomes')
    return {'job': job, 'config': config, 'rows': rows, 'stats': stats,
            'signature': report.signature(rows), 'path': path, 'gc': _read_gc(root, path.parent, config, job)}


def _read_gc(root, case, config, job):
    if config['impl'] != 'go':
        return {}
    files = config.get('measurements', {}).get('go_gc_files')
    if files is None:
        return {}
    if not isinstance(files, dict) or set(files) != set(ROLES):
        raise ValueError('invalid Go GC file manifest')
    recorded = job.get('gc_sidecars')
    if recorded is None:
        return {}
    if not isinstance(recorded, dict) or set(recorded) != set(ROLES):
        raise ValueError('invalid comparison GC provenance')
    result = {}
    for expected_role, relative in files.items():
        if relative is None:
            continue
        candidate = (case / relative).resolve()
        try:
            candidate.relative_to(case.resolve())
            candidate.relative_to(root)
        except ValueError as exc:
            raise ValueError('GC artifact path escapes run') from exc
        if not candidate.is_file():
            continue
        info = recorded.get(expected_role, {})
        if safe_path(root, info.get('path')) != candidate or info.get('sha256') != interop.file_hash(candidate):
            raise ValueError('Go GC sidecar provenance/hash mismatch')
        path = candidate
        data = json.loads(path.read_text())
        role = data.get('role')
        if data.get('schema_version') != 1 or role != expected_role or role in result:
            raise ValueError('invalid or duplicate Go GC sidecar')
        pause = data['memstats_pause_total_ns']
        if (any(not isinstance(pause.get(k), int) or pause[k] < 0 for k in ('start', 'end', 'delta'))
                or pause['end'] < pause['start'] or pause['delta'] != pause['end'] - pause['start']):
            raise ValueError('invalid Go GC pause total')
        hist = data['gc_pause_histogram']
        start, end, delta = (hist[k] for k in ('counts_start', 'counts_end', 'counts_delta'))
        if (hist.get('metric') != '/sched/pauses/total/gc:seconds' or len(start) != len(end) or len(start) != len(delta)
                or len(hist['buckets_seconds']) != len(start) + 1
                or any(not isinstance(a, int) or not isinstance(b, int) or not isinstance(c, int) or a < 0 or b < a or c != b-a for a, b, c in zip(start, end, delta))):
            raise ValueError('invalid Go GC pause histogram')
        result[role] = {'pause_ns': pause['delta'], 'pause_count': sum(delta)}
    return result


def _validate_measurements(run, manifest):
    instrumentation = manifest.get('instrumentation', {})
    config, job = run['config'], run['job']
    if instrumentation.get('exact_resources'):
        if config.get('exact_resources') is not True:
            raise ValueError('exact resource collection was not enabled')
        measures, recorded = config.get('measurements', {}), job.get('resources', {})
        for role in ROLES:
            for suffix in ('_cpu_seconds', '_peak_rss_kib'):
                key = role + suffix
                value = measures.get(key)
                if (not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0
                        or recorded.get(key) != value):
                    raise ValueError('missing or inconsistent wait4 resource measurement: ' + key)
        method = measures.get('resource_method')
        if method == 'tiny_launcher_wait4_v1':
            launcher, files = measures.get('resource_launcher'), measures.get('resource_files')
            if (not isinstance(launcher, dict) or launcher != instrumentation.get('resource_launcher')
                    or not isinstance(launcher.get('sha256'), str) or len(launcher['sha256']) != 64
                    or not isinstance(launcher.get('path'), str) or not isinstance(files, dict) or set(files) != set(ROLES)):
                raise ValueError('invalid resource launcher provenance')
            executable = Path(launcher['path'])
            if executable.is_file() and interop.file_hash(executable) != launcher['sha256']:
                raise ValueError('resource launcher hash mismatch')
            case = run['path'].parent.resolve()
            output_root = config.get('output', '')
            path_type = PureWindowsPath if '\\' in output_root or PureWindowsPath(output_root).drive else PurePosixPath
            recorded_case = path_type(output_root) / case.name
            children = set()
            for role in ROLES:
                entry = files[role]
                if not isinstance(entry, dict) or not isinstance(entry.get('path'), str):
                    raise ValueError('invalid resource sidecar metadata')
                path = (case / entry['path']).resolve()
                try:
                    path.relative_to(case)
                except ValueError as exc:
                    raise ValueError('resource artifact escapes run') from exc
                if interop.file_hash(path) != entry.get('sha256'):
                    raise ValueError('resource sidecar hash mismatch')
                expected_launch = [launcher['path'], str(recorded_case / entry['path']), '--'] + config['commands'][role]
                if config.get('launch_commands', {}).get(role) != expected_launch:
                    raise ValueError('resource launcher command mismatch: ' + role)
                data = json.loads(path.read_text())
                if (data.get('schema_version') != 1 or not isinstance(data.get('child_pid'), int) or data['child_pid'] < 1
                        or data.get('cpu_seconds') != measures[role + '_cpu_seconds']
                        or data.get('peak_rss_kib') != measures[role + '_peak_rss_kib']
                        or any(key not in data for key in ('exit_code', 'term_signal', 'exec_errno', 'wait_status'))
                        or data['exec_errno'] not in (0, None)
                        or data['exit_code'] != 0 or data['term_signal'] not in (0, None) or data['wait_status'] != 0):
                    raise ValueError('resource sidecar contradicts recorded measurement')
                if data['child_pid'] in children:
                    raise ValueError('resource sidecars reused a child PID')
                children.add(data['child_pid'])
        elif method is not None or instrumentation.get('resource_launcher'):
            raise ValueError('inconsistent or unknown wait4 resource method')
    if instrumentation.get('go_gc_sidecars') and job['impl'] == 'go' and set(run['gc']) != set(ROLES):
        raise ValueError('missing Go GC sidecars')


def analyze(directory, cpp_binary, go_binary):
    root = Path(directory).resolve()
    manifest = json.loads((root / 'comparison.json').read_text())
    if manifest.get('schema_version') != 1 or manifest.get('status') != 'execution_completed':
        raise ValueError('incomplete comparison manifest')
    if manifest.get('profile') not in ('quick', 'full'):
        raise ValueError('unknown comparison profile')
    seeds = manifest.get('seeds')
    repeats = manifest.get('repeats')
    expected_seeds, expected_repeats = ([42], 1) if manifest['profile'] == 'quick' else ([7, 42, 2026], 3)
    if sorted(seeds) != expected_seeds or repeats != expected_repeats:
        raise ValueError('comparison profile does not contain required seeds/repeats')
    digests = {'cpp': interop.file_hash(Path(cpp_binary)), 'go': interop.file_hash(Path(go_binary))}
    if digests['cpp'] == digests['go']: raise ValueError('identical implementation binary digests')
    environments = {impl: json.loads((root / impl / 'environment.json').read_text()) for impl in IMPLS}
    for impl in IMPLS:
        if environments[impl].get('impl') != impl: raise ValueError('environment implementation mismatch')
        for key in ('platform', 'cpu_count', 'cgroup_cpu_max', 'cgroup_memory_max', 'gomemlimit', 'gomaxprocs', 'gogc', 'runner_image'):
            if key in manifest.get('environment', {}) and environments[impl].get(key) != manifest['environment'][key]:
                raise ValueError('environment mismatch: ' + key)
    warmup = manifest.get('warmup', {})
    warmup_jobs = warmup.get('jobs', [])
    if not isinstance(warmup.get('duration_ms'), int) or warmup['duration_ms'] < 1 or len(warmup_jobs) != 2:
        raise ValueError('missing or invalid warmup')
    warmup_runs = []
    for i, job in enumerate(warmup_jobs):
        if (job.get('index') != i or job.get('status') != 'completed' or job.get('impl') != IMPLS[i]
                or job.get('duration_ms') != warmup['duration_ms'] or job.get('scenario') != 'steady'
                or job.get('admission') != 'push' or job.get('policy') != 'fifo' or job.get('seed') != 42 or job.get('repeat') != 1):
            raise ValueError('warmup order or configuration mismatch')
        run = _read_run(root, job, manifest, environments, digests, tail=True)
        _validate_measurements(run, manifest)
        if run['stats']['producer_drop'] or run['stats']['failed_unknown']:
            raise ValueError('warmup had incomplete outcomes')
        warmup_runs.append(run)
    if warmup_runs[0]['signature'] != warmup_runs[1]['signature']:
        raise ValueError('warmup workloads differ')
    expected = {(s, a, p, seed, repeat, impl) for s in SCENARIOS for a, p in MODES
                for seed in seeds for repeat in range(1, repeats + 1) for impl in IMPLS}
    jobs = manifest.get('jobs', [])
    seen = set()
    for job in jobs:
        key = (job['scenario'], job['admission'], job['policy'], job['seed'], job['repeat'], job['impl'])
        if key in seen: raise ValueError('duplicate trial')
        seen.add(key)
    if expected != seen: raise ValueError('missing or unexpected comparison trials')
    for i, job in enumerate(jobs):
        if job.get('index') != i or job.get('status') != 'completed' or job['impl'] != IMPLS[i % 2]:
            raise ValueError('comparison order or completed status invalid')
        if i % 2:
            previous = jobs[i-1]
            if any(previous[k] != job[k] for k in ('scenario', 'admission', 'policy', 'seed', 'repeat')):
                raise ValueError('comparison pairing/order mismatch')
    runs = [_read_run(root, job, manifest, environments, digests) for job in jobs]
    for run in runs: _validate_measurements(run, manifest)
    signatures = {}
    for run in runs:
        j = run['job']
        group = (j['scenario'], j['seed'], j['repeat'])
        if group in signatures and signatures[group] != run['signature']:
            raise ValueError('paired workload signature mismatch')
        signatures[group] = run['signature']
    tail = manifest.get('tail', {})
    tail_runs = []
    if manifest['profile'] == 'full':
        if tail.get('status') != 'execution_completed': raise ValueError('incomplete tail extension')
        tail_jobs = tail.get('jobs', [])
        expected_tail = {(s, a, p, 42, 1, impl) for s in ('burst', 'slow') for a, p in MODES for impl in IMPLS}
        seen_tail = set()
        for i, job in enumerate(tail_jobs):
            key = (job['scenario'], job['admission'], job['policy'], job['seed'], job['repeat'], job['impl'])
            if key in seen_tail: raise ValueError('duplicate tail trial')
            seen_tail.add(key)
            if job.get('index') != i or job.get('status') != 'completed' or job['impl'] != IMPLS[i % 2]:
                raise ValueError('tail order or completion invalid')
            if i % 2 and any(tail_jobs[i-1][k] != job[k] for k in ('scenario', 'admission', 'policy', 'seed', 'repeat', 'duration_ms')):
                raise ValueError('tail pairing/order mismatch')
        if seen_tail != expected_tail: raise ValueError('missing or unexpected tail trials')
        tail_signatures = {}
        durations = {}
        for job in tail_jobs:
            if job['scenario'] in durations and durations[job['scenario']] != job['duration_ms']:
                raise ValueError('tail durations differ within a scenario')
            durations[job['scenario']] = job['duration_ms']
            run = _read_run(root, job, manifest, environments, digests, tail=True)
            _validate_measurements(run, manifest)
            count = run['stats']['classes']['critical']['completed']
            if count < 1000 or job.get('minimum_completed_critical') != 1000 or job.get('completed_critical') != count:
                raise ValueError('tail does not have 1000 completed critical messages')
            group = (job['scenario'], job['seed'], job['repeat'], job['duration_ms'])
            if group in tail_signatures and tail_signatures[group] != run['signature']:
                raise ValueError('tail workload signature mismatch')
            tail_signatures[group] = run['signature']
            tail_runs.append(run)
    elif tail.get('status') != 'not_requested' or tail.get('jobs'):
        raise ValueError('unexpected quick-profile tail data')
    if manifest.get('instrumentation'):
        _validate_temporal_order(warmup_jobs + jobs + tail.get('jobs', []))
    resource_methods = set()
    if manifest.get('instrumentation', {}).get('exact_resources'):
        for run in warmup_runs + runs + tail_runs:
            measures = run['config']['measurements']
            launcher = measures.get('resource_launcher') or {}
            resource_methods.add((measures.get('resource_method', 'direct_python_wait4_legacy'), launcher.get('sha256')))
        if len(resource_methods) != 1:
            raise ValueError('inconsistent resource measurement methods')
    return {'root': root, 'manifest': manifest, 'runs': runs, 'tail_runs': tail_runs, 'digests': digests,
            'binary_sizes': {'cpp': Path(cpp_binary).stat().st_size, 'go': Path(go_binary).stat().st_size},
            'resource_method': next(iter(resource_methods)) if resource_methods else None}


def _effect_pairs(run_pairs, kind, paired=True):
    pairs, valid = {}, True
    counts = {'both': 0, 'reference_only': 0, 'candidate_only': 0, 'neither': 0}
    for seed, left, right in run_pairs:
        a, b = ({row['id']: row for row in run['rows'] if row['class'] == kind} for run in (left, right))
        for key in a:
            first, second = a[key]['status'] == 'completed', b[key]['status'] == 'completed'
            category = 'both' if first and second else 'reference_only' if first else 'candidate_only' if second else 'neither'
            counts[category] += 1
        matched = [(report.latency_parts(a[k])[2], report.latency_parts(b[k])[2]) for k in a if a[k]['status'] == b[k]['status'] == 'completed']
        if not matched or any(row['status'] != 'completed' for row in left['rows'] + right['rows']): valid = False
        if matched:
            pairs.setdefault(seed, []).append((statistics.mean(x for x, _ in matched), statistics.mean(y for _, y in matched)))
    if not pairs: return {'effect': None, 'ci': None, 'valid': False, 'counts': counts}
    first = statistics.mean(statistics.mean(p[0] for p in group) for group in pairs.values())
    second = statistics.mean(statistics.mean(p[1] for p in group) for group in pairs.values())
    return {'effect': 100 * (1 - second / first) if first else None, 'ci': bootstrap_effect(pairs) if valid and paired else None, 'valid': valid, 'counts': counts}


def _effect(runs, impl, scenario, before, after, kind):
    selected = [r for r in runs if r['job']['impl'] == impl and r['job']['scenario'] == scenario]
    indexed = {(r['job']['seed'], r['job']['repeat'], r['job']['admission'] + '/' + r['job']['policy']): r for r in selected}
    run_pairs = [(seed, indexed[(seed, repeat, before)], indexed[(seed, repeat, after)])
                 for seed, repeat in sorted({(r['job']['seed'], r['job']['repeat']) for r in selected})]
    result = _effect_pairs(run_pairs, kind, paired=False)
    if result['valid']:
        groups = {}
        for seed,left,right in run_pairs:
            arrays = []
            for run in (left,right):
                values = [report.latency_parts(row)[2] for row in run['rows'] if row['class'] == kind and row['status'] == 'completed']
                arrays.append(statistics.mean(values))
            group = groups.setdefault(seed, ([],[]))
            group[0].append(arrays[0]); group[1].append(arrays[1])
        result['ci'] = bootstrap_unpaired(groups)
    return result


def _language_effect(runs, scenario, admission, policy, kind):
    selected = [r for r in runs if r['job']['scenario'] == scenario and r['job']['admission'] == admission and r['job']['policy'] == policy]
    indexed = {(r['job']['seed'], r['job']['repeat'], r['job']['impl']): r for r in selected}
    run_pairs = [(seed, indexed[(seed, repeat, 'cpp')], indexed[(seed, repeat, 'go')])
                 for seed, repeat in sorted({(r['job']['seed'], r['job']['repeat']) for r in selected})]
    return _effect_pairs(run_pairs, kind)


def _verdict(effect):
    ci = effect['ci']
    if not effect['valid'] or ci is None: return 'inconclusive'
    if ci[0] > 0: return 'held'
    if ci[1] < 0: return "didn't hold"
    return 'inconclusive'


def _credit_direction(effect):
    """Describe one policy in one scenario, without a global consistency claim."""
    verdict = _verdict(effect)
    return {'held': 'favors credit', "didn't hold": 'favors push',
            'inconclusive': 'inconclusive'}[verdict]


def _presend_share(runs, impl, scenario):
    """Historical metric: ratio of equal-seed run means for priority push."""
    groups = {}
    complete = True
    messages = 0
    for run in runs:
        job = run['job']
        if (job['impl'] != impl or job['scenario'] != scenario or
                job['admission'] != 'push' or job['policy'] != 'priority'):
            continue
        if any(row['status'] != 'completed' for row in run['rows']): complete = False
        values = [report.latency_parts(row) for row in run['rows'] if row['class'] == 'critical' and row['status'] == 'completed']
        if not values: return None, None, 0, 0
        messages += len(values)
        groups.setdefault(job['seed'], []).append((statistics.mean(value[0] for value in values),
                                                   statistics.mean(value[2] for value in values)))
    if not groups: return None, None, 0, 0
    before = statistics.mean(statistics.mean(pair[0] for pair in group) for group in groups.values())
    total = statistics.mean(statistics.mean(pair[1] for pair in group) for group in groups.values())
    if total <= 0: return None, None, messages, sum(map(len, groups.values()))
    # Bootstrap paired pre-send and total run means jointly within fixed seeds.
    reversed_groups = {seed: [(total, before) for before, total in pairs] for seed, pairs in groups.items()}
    interval = bootstrap_effect(reversed_groups) if complete else None
    ci = None if interval is None else (100 - interval[1], 100 - interval[0])
    return 100 * before / total, ci, messages, sum(map(len, groups.values()))


def stage_components(events):
    """Return producer-local ns components; omit intervals whose sign is uncertain."""
    stages = ('intended', 'created', 'enqueued', 'dequeued', 'sent')
    if any(stage not in events for stage in stages):
        return None
    times = [events[stage]['monotonic_ns'] for stage in stages]
    uncertainty = events['intended'].get('uncertainty_ns', 0)
    if times[1] < times[0]:
        if times[0] - times[1] <= uncertainty: return None
        raise ValueError('created before intended time beyond clock uncertainty')
    if uncertainty > 0 and times[1] - times[0] <= uncertainty:
        return None
    if times[1:] != sorted(times[1:]):
        raise ValueError('producer event stages are out of order')
    return tuple(times[i+1] - times[i] for i in range(4))


def diagnostic_stage_summary(records):
    """Summarize resolved producer stages over the same completed trace messages."""
    components, totals, uncertain, max_uncertainty = [], [], 0, 0
    for events in records:
        max_uncertainty = max(max_uncertainty, events['intended'].get('uncertainty_ns', 0))
        component = stage_components(events)
        if component is None:
            uncertain += 1
            continue
        total = events['terminal']['monotonic_ns'] - events['intended']['monotonic_ns']
        if total <= 0 or sum(component) > total:
            raise ValueError('invalid diagnostic terminal latency')
        components.append(component)
        totals.append(total)
    means = [statistics.mean(c[i] for c in components)/1e6 for i in range(4)] if components else None
    shares = [100*sum(c[i] for c in components)/sum(totals) for i in range(4)] if components else None
    return {'n':len(components), 'uncertain':uncertain, 'uncertainty_ns':max_uncertainty,
            'means':means, 'shares':shares}


def validate_diagnostic_export(root, candidate):
    """Regenerate the validated trace export and require exact byte identity."""
    import export_events
    candidate = Path(candidate).resolve(strict=True)
    if not candidate.is_file(): raise ValueError('diagnostic export is not a file')
    with tempfile.TemporaryDirectory() as temp:
        expected = Path(temp)/'events.csv'
        rows = export_events.export(root, expected)
        digest = interop.file_hash(expected)
        if interop.file_hash(candidate) != digest:
            raise ValueError('diagnostic export differs from validated trace export')
    return {'path':candidate, 'sha256':digest, 'rows':rows}


def saturation_summary(rows, duration_ms):
    """Recompute observed completion rates from the offer window and its last three bins."""
    if not rows or duration_ms <= 0:
        raise ValueError('empty or invalid saturation workload')
    origin = min(int(row['intended_ns']) for row in rows)
    duration = duration_ms * 1000000
    end = origin + duration
    if any(not origin <= int(row['intended_ns']) < end or int(row['end_ns']) < int(row['intended_ns']) for row in rows):
        raise ValueError('invalid saturation outcome timing')
    completed = [row for row in rows if row['status'] == 'completed']
    offer = [row for row in completed if int(row['end_ns']) <= end]
    after = [row for row in completed if int(row['end_ns']) > end]
    start = origin + duration // 2
    bins = []
    for i in range(3):
        lower = start + (end-start)*i//3
        upper = start + (end-start)*(i+1)//3
        seconds = (upper-lower)/1e9
        subset = [row for row in completed if lower < int(row['end_ns']) <= upper]
        size = sum(int(row['bytes']) for row in subset)
        bins.append({'start_s':(lower-origin)/1e9, 'end_s':(upper-origin)/1e9,
                     'completed':len(subset), 'bytes':size, 'messages_per_second':len(subset)/seconds,
                     'megabytes_per_second':size/seconds/1000000})
    count = sum(b['completed'] for b in bins)
    size = sum(b['bytes'] for b in bins)
    seconds = (end-start)/1e9
    return {'generated':len(rows), 'completed':len(completed),
            'producer_drop':sum(row['status']=='producer_drop' for row in rows),
            'failed_unknown':sum(row['status']=='failed_unknown' for row in rows),
            'completion_during_offer':len(offer), 'completed_after_offer':len(after),
            'completion_offer_messages_per_second':len(offer)/(duration/1e9),
            'completion_offer_megabytes_per_second':sum(int(row['bytes']) for row in offer)/(duration/1e9)/1000000,
            'steady_seconds':seconds, 'steady_completed':count, 'steady_bytes':size,
            'steady_messages_per_second':count/seconds, 'steady_megabytes_per_second':size/seconds/1000000, 'bins':bins}


def saturation_assess(low, high):
    """Apply the predeclared 10%/three-bin/known-backlog criterion; unknowns prevent a claim."""
    if low['failed_unknown'] or high['failed_unknown'] or len(low['bins']) != 3 or len(high['bins']) != 3:
        return 'inconclusive'
    pairs = [(low['steady_messages_per_second'],high['steady_messages_per_second']),
             (low['steady_megabytes_per_second'],high['steady_megabytes_per_second'])]
    for a,b in zip(low['bins'],high['bins']):
        pairs += [(a['messages_per_second'],b['messages_per_second']),
                  (a['megabytes_per_second'],b['megabytes_per_second'])]
    plateau = all(a > 0 and math.isfinite(a) and math.isfinite(b) and abs(b-a)/a <= .10 for a,b in pairs)
    backlog = high['producer_drop'] + high['completed_after_offer']
    return 'observed_plateau_with_backlog' if plateau and backlog >= max(10, math.ceil(high['generated']*.01)) else 'inconclusive'


def _validate_inventory(inventory, source_hashes, cpp_source_hashes=None):
    if not isinstance(inventory, dict) or set(inventory) != set(IMPLS):
        raise ValueError('invalid source inventory')
    for impl in IMPLS:
        data = inventory[impl]
        seen = set()
        sums = {'physical':0, 'nonblank':0, 'code_bearing':0}
        for item in data['files']:
            name = item['path']
            allowed = name.startswith(('src/','include/')) if impl == 'cpp' else name.startswith(('go/cmd/','go/internal/'))
            hashes = cpp_source_hashes if impl == 'cpp' and cpp_source_hashes is not None else source_hashes
            if not allowed or name in seen or name.endswith('_test.go') or '..' in PurePosixPath(name).parts or item['sha256'] != hashes.get(name):
                raise ValueError('invalid source inventory file or hash')
            seen.add(name)
            values = [item[k] for k in ('physical','nonblank','code_bearing')]
            if any(type(v) is not int or v < 0 for v in values) or not values[0] >= values[1] >= values[2]:
                raise ValueError('invalid source inventory counts')
            for key in sums: sums[key] += item[key]
        if not seen or sums != data['totals']:
            raise ValueError('source inventory totals disagree')


def analyze_engineering(directory, baseline):
    """Validate separate build/test/startup evidence against raw logs and binaries."""
    import engineering
    root = Path(directory).resolve()
    manifest = json.loads((root/'engineering.json').read_text())
    if (manifest.get('schema_version') != 1 or manifest.get('status') not in ('completed','completed_with_errors')
            or manifest.get('source_stable') is not True or manifest.get('cpp_source_stable') is not True):
        raise ValueError('engineering measurement is incomplete or source changed')
    for key in ('platform','cpu_model','cpu_count','cgroup_cpu_max','cgroup_memory_max'):
        if manifest['environment'].get(key) != baseline['manifest'].get('environment',{}).get(key):
            raise ValueError('engineering environment differs from comparison: ' + key)
    _validate_inventory(manifest['inventory'], manifest['source_files_sha256'], manifest['cpp_source_files_sha256'])
    for impl in IMPLS:
        frozen = manifest['frozen_binaries'][impl]
        if frozen.get('sha256') != baseline['digests'][impl] or frozen.get('size_bytes') != baseline['binary_sizes'][impl]:
            raise ValueError('engineering frozen binary differs from comparison')
    commands = manifest['commands']
    logs = {}
    for name, cmd in commands.items():
        passed = cmd.get('exit_code') == 0 and cmd.get('error') is None
        if (cmd.get('name') != name or not isinstance(cmd.get('wall_seconds'),(int,float)) or not math.isfinite(cmd['wall_seconds'])
                or cmd['wall_seconds'] < 0 or cmd.get('passed') != passed or (not passed and name not in ('git_head','git_status'))):
            raise ValueError('engineering command incomplete or failed: ' + name)
        logs[name] = {}
        for channel in ('stdout','stderr'):
            info = cmd[channel]
            path = safe_path(root, info['path'])
            raw = path.read_bytes()
            if len(raw) != info['bytes'] or hashlib.sha256(raw).hexdigest() != info['sha256']:
                raise ValueError('engineering command log hash mismatch: ' + name)
            logs[name][channel] = raw.decode('utf-8',errors='replace')
    provenance = manifest.get('source_provenance', {})
    head_command = commands.get('git_head')
    if head_command and head_command['passed']:
        head = logs['git_head']['stdout'].strip().lower()
        if provenance.get('git_head') != head:
            raise ValueError('engineering Git HEAD provenance mismatch')
        declared = provenance.get('declared_commit')
        if declared is not None and provenance.get('declared_matches_git') != (declared == head):
            raise ValueError('engineering declared source commit mismatch')
        if declared is not None and declared != head:
            raise ValueError('engineering declared source commit differs from verified HEAD')
    elif provenance.get('git_head') is not None:
        raise ValueError('engineering Git HEAD is unsupported by the command log')
    status_command = commands.get('git_status')
    if status_command and status_command['passed']:
        if provenance.get('git_dirty') != bool(logs['git_status']['stdout'].strip()):
            raise ValueError('engineering Git status provenance mismatch')
    elif provenance.get('git_dirty') is not None:
        raise ValueError('engineering Git status is unsupported by the command log')
    for impl in IMPLS:
        build = manifest['builds'][impl]
        if not build.get('passed') or not build.get('commands') or any(name not in commands for name in build['commands']):
            raise ValueError('engineering build evidence missing')
        if not math.isclose(build['wall_seconds'],sum(commands[n]['wall_seconds'] for n in build['commands']),rel_tol=1e-12,abs_tol=1e-12):
            raise ValueError('engineering build duration mismatch')
        artifact = build.get('built_binary')
        path = safe_path(root,artifact['path'])
        if path.stat().st_size != artifact['size_bytes'] or interop.file_hash(path) != artifact['sha256']:
            raise ValueError('engineering rebuilt binary hash mismatch')
        if build['matches_frozen'] != (artifact['sha256'] == baseline['digests'][impl]):
            raise ValueError('engineering rebuilt binary identity mismatch')
        startup = manifest['startup'][impl]
        if startup['n'] != len(startup['samples']) or startup['n'] < 1:
            raise ValueError('engineering startup sample count mismatch')
        for sample in startup['samples']:
            cmd = commands[sample['command']]
            if (not sample['passed'] or sample['wall_seconds'] != cmd['wall_seconds']
                    or cmd['argv'] != [manifest['frozen_binaries'][impl]['path'],'--help']):
                raise ValueError('engineering startup sample mismatch')
    tests = manifest['tests']
    go = tests['go']; go_cmd = commands[go['command']]
    if (go['passed'] is not True or go['wall_seconds'] != go_cmd['wall_seconds']
            or go['counts'] != engineering.go_test_summary(logs[go['command']]['stdout'])):
        raise ValueError('engineering Go test counts mismatch')
    core = tests['cpp_core']; core_cmd = commands[core['command']]
    if (core['passed'] is not True or core['wall_seconds'] != core_cmd['wall_seconds']
            or core['checks'] != engineering.cpp_core_summary(logs[core['command']]['stdout'],core_cmd['exit_code'])):
        raise ValueError('engineering C++ core test counts mismatch')
    for test in [tests['cpp_python']] + tests['go_python_process']:
        cmd = commands[test['command']]
        if test['wall_seconds'] != cmd['wall_seconds'] or test['counts'] != engineering.python_test_summary(logs[test['command']]['stderr'],cmd['exit_code']):
            raise ValueError('engineering Python test counts mismatch')
    for impl,image in manifest.get('images',{}).items():
        if image is None: continue
        evidence = image['evidence']; raw = safe_path(root,evidence['path']).read_bytes()
        if hashlib.sha256(raw).hexdigest() != evidence['sha256']:
            raise ValueError('engineering image inspect hash mismatch')
        if 'reported_image_binary_sha256' in image:
            expected = engineering.parse_selected_images(raw,manifest['frozen_binaries'])[impl]
        else:
            expected = engineering.parse_image_inspect(raw)
        if any(image.get(k) != v for k,v in expected.items()):
            raise ValueError('engineering image metadata mismatch')
    return {'root':root,'manifest':manifest}


def _same_values(actual, expected):
    if isinstance(expected, dict):
        return isinstance(actual, dict) and set(actual) == set(expected) and all(_same_values(actual[k], v) for k, v in expected.items())
    if isinstance(expected, list):
        return isinstance(actual, list) and len(actual) == len(expected) and all(_same_values(a,b) for a,b in zip(actual,expected))
    if isinstance(expected, (int,float)) and not isinstance(expected, bool):
        return isinstance(actual, (int,float)) and not isinstance(actual, bool) and math.isfinite(actual) and math.isclose(actual, expected, rel_tol=1e-12, abs_tol=1e-12)
    return actual == expected


def analyze_saturation(directory, baseline):
    """Recompute a separate saturation sweep from hashed raw ledgers."""
    root = Path(directory).resolve()
    manifest = json.loads((root / 'saturation.json').read_text())
    if manifest.get('schema_version') != 1 or manifest.get('status') != 'execution_completed' or manifest.get('kind') not in ('saturation_sweep','saturation_smoke'):
        raise ValueError('incomplete saturation sweep')
    cfg = manifest['config']
    if (cfg.get('rates') != [200,400] or cfg.get('scenario') != 'steady' or cfg.get('seed') != 42 or cfg.get('repeats') != 1
            or not isinstance(cfg.get('duration_ms'), int) or cfg['duration_ms'] < 1
            or (manifest['kind'] == 'saturation_sweep' and cfg['duration_ms'] != 30000)):
        raise ValueError('unexpected saturation workload')
    criterion = manifest['criterion']
    if (criterion.get('relative_difference_limit') != .10 or criterion.get('backlog_fraction') != .01
            or criterion.get('backlog_minimum') != 10 or criterion.get('window') != 'final_half_of_offer_in_three_equal_bins'):
        raise ValueError('unexpected saturation criterion')
    for key in interop.COMMON:
        if key not in ('duration_ms','rate') and cfg.get(key) != baseline['manifest']['config'].get(key):
            raise ValueError('saturation workload differs from comparison: ' + key)
    for key in ('platform','cpu_model','cpu_count','cgroup_cpu_max','cgroup_memory_max','gomemlimit','gomaxprocs','gogc'):
        if manifest['environment'].get(key) != baseline['manifest'].get('environment', {}).get(key):
            raise ValueError('saturation environment differs from comparison: ' + key)
    if manifest['environment'].get('runner_image') and baseline['manifest'].get('environment', {}).get('runner_image') and manifest['environment']['runner_image'] != baseline['manifest']['environment']['runner_image']:
        raise ValueError('saturation runner image differs from comparison')
    for impl in IMPLS:
        if any(manifest['role_binaries'][impl][role].get('sha256') != baseline['digests'][impl] for role in ROLES):
            raise ValueError('saturation binary identity differs from comparison')
    environments = {impl:{'role_binaries':manifest['role_binaries'][impl]} for impl in IMPLS}
    jobs, warmup = manifest['jobs'], manifest.get('warmup', {}).get('jobs', [])
    if len(warmup) != 2 or [j.get('impl') for j in warmup] != list(IMPLS) or any(j.get('status') != 'completed' for j in warmup):
        raise ValueError('saturation warmup incomplete')
    for index, job in enumerate(warmup):
        if (job.get('index') != index or job.get('scenario') != 'steady' or job.get('admission') != 'push'
                or job.get('policy') != 'fifo' or job.get('rate') != 100 or job.get('seed') != 42
                or job.get('repeat') != 1 or job.get('duration_ms') != cfg.get('warmup_ms')):
            raise ValueError('saturation warmup configuration mismatch')
    _validate_temporal_order(warmup + jobs)
    expected = {(impl,a,p,rate) for impl in IMPLS for a,p in MODES for rate in (200,400)}
    observed = set()
    for i, job in enumerate(jobs):
        key = (job['impl'],job['admission'],job['policy'],job['rate'])
        if key in observed: raise ValueError('duplicate saturation trial')
        observed.add(key)
        if (job.get('index') != i or job.get('status') != 'completed' or job.get('impl') != IMPLS[i%2]
                or job.get('scenario') != 'steady' or job.get('seed') != 42 or job.get('repeat') != 1 or job.get('duration_ms') != cfg['duration_ms']):
            raise ValueError('saturation job order or metadata invalid')
        if i%2 and any(jobs[i-1][k] != job[k] for k in ('scenario','admission','policy','rate','seed','repeat','duration_ms')):
            raise ValueError('saturation pairing mismatch')
    if observed != expected: raise ValueError('missing or unexpected saturation trials')
    launcher = manifest['resource_launcher']

    def read(job):
        case = safe_path(root, job['run_path']).parent
        files = job.get('artifacts')
        if not isinstance(files,dict) or not {'run.json','outcomes.csv','collector.prom'}.issubset(files):
            raise ValueError('missing saturation artifact hashes')
        for name,digest in files.items():
            path = (case / name).resolve()
            try: path.relative_to(case)
            except ValueError as exc: raise ValueError('saturation artifact escapes trial') from exc
            if interop.file_hash(path) != digest: raise ValueError('saturation artifact hash mismatch: ' + name)
        config = json.loads((case/'run.json').read_text())
        if config.get('events') is not False or (case / 'events').exists():
            raise ValueError('saturation trial must have tracing disabled')
        adjusted = dict(job)
        if job['impl'] == 'go':
            gc = config.get('measurements',{}).get('go_gc_files',{})
            adjusted['gc_sidecars'] = {role:{'path':str((case / relative).relative_to(root)), 'sha256':files[relative]}
                                      for role,relative in gc.items() if relative is not None}
        adjusted['resources'] = {role+'_'+suffix:config['measurements'][role+'_'+suffix] for role in ROLES for suffix in ('cpu_seconds','peak_rss_kib')}
        read_manifest = {'config':{**cfg,'rate':job['rate'],'duration_ms':job['duration_ms']},
                         'role_binaries':manifest['role_binaries'], 'instrumentation':{}}
        run = _read_run(root, adjusted, read_manifest, environments, baseline['digests'])
        _validate_measurements(run, {'instrumentation':{'exact_resources':True,'go_gc_sidecars':True,'resource_launcher':launcher}})
        measured = saturation_summary(run['rows'],job['duration_ms'])
        if not _same_values(job.get('result'), measured): raise ValueError('saturation summary contradicts outcomes')
        return run, measured

    warm_runs = [read(job)[0] for job in warmup]
    if warm_runs[0]['signature'] != warm_runs[1]['signature'] or warm_runs[0]['config']['duration_ms'] != warm_runs[1]['config']['duration_ms']:
        raise ValueError('saturation warmup workloads differ')
    if any(r['stats']['producer_drop'] or r['stats']['failed_unknown'] for r in warm_runs):
        raise ValueError('saturation warmup has incomplete outcomes')
    data = {}
    for job in jobs:
        run, summary = read(job)
        key = (job['impl'],job['admission'],job['policy'],job['rate'])
        data[key] = {'run':run,'summary':summary}
    for admission,policy in MODES:
        for rate in (200,400):
            if data[('cpp',admission,policy,rate)]['run']['signature'] != data[('go',admission,policy,rate)]['run']['signature']:
                raise ValueError('saturation paired workload mismatch')
    for rate in (200,400):
        reference = data[('cpp',MODES[0][0],MODES[0][1],rate)]['run']['signature']
        if any(data[(impl,a,p,rate)]['run']['signature'] != reference for impl in IMPLS for a,p in MODES):
            raise ValueError('saturation workload differs across modes')
    env = manifest['environment']
    try:
        quota,period = env['cgroup_cpu_max'].split()
        image = env['runner_image']
        eligible = (int(quota)>0 and int(period)>0 and int(env['cgroup_memory_max'])>0
                    and isinstance(image,str) and image.startswith('sha256:') and len(image)==71
                    and all(c in '0123456789abcdef' for c in image[7:]))
    except (KeyError,ValueError,TypeError,AttributeError): eligible = False
    initial = {'cpu_max':env.get('cgroup_cpu_max'), 'memory_max':env.get('cgroup_memory_max')}
    eligible = eligible and all(job.get('cgroup_before') == initial and job.get('cgroup_after') == initial for job in warmup + jobs)
    expected_assessments = {}
    for impl in IMPLS:
        for admission,policy in MODES:
            low, high = (data[(impl,admission,policy,rate)]['summary'] for rate in (200,400))
            status = saturation_assess(low,high) if eligible and manifest['kind']=='saturation_sweep' else 'inconclusive'
            expected_assessments[(impl,admission,policy)] = {'status':status, 'relative_difference_limit':.10,
                'backlog_threshold':max(10,math.ceil(high['generated']*.01)),
                'known_backlog_or_drops':high['producer_drop']+high['completed_after_offer'], 'environment_eligible':eligible}
    found = {}
    for assessment in manifest.get('assessments',[]):
        key = (assessment['impl'],assessment['admission'],assessment['policy'])
        if key in found: raise ValueError('duplicate saturation assessment')
        found[key] = {k:v for k,v in assessment.items() if k not in ('impl','admission','policy')}
    if not _same_values(found,expected_assessments): raise ValueError('saturation assessment does not match raw evidence')
    return {'root':root, 'manifest':manifest, 'data':data, 'assessments':expected_assessments, 'environment_eligible':eligible}


def _diagnostic_raw_hashes(root, job):
    case = safe_path(root, job['run_path']).parent
    names = ('run.json', 'outcomes.csv', 'collector.prom', 'producer.log', 'collector.log', 'sink.log')
    files = job.get('raw_files')
    if not isinstance(files, dict) or set(files) != set(names):
        raise ValueError('missing diagnostic raw file hashes')
    for name in names:
        info = files[name]
        path = safe_path(root, info['path'])
        if path != case / name or interop.file_hash(path) != info.get('sha256'):
            raise ValueError('diagnostic raw file hash mismatch: ' + name)


def diagnostic_identities(manifest, baseline, cpp_binary=None):
    digests = dict(baseline['digests'])
    if cpp_binary is not None:
        digests['cpp'] = interop.file_hash(Path(cpp_binary))
    for impl in IMPLS:
        for role in ROLES:
            info = manifest['role_binaries'][impl][role]
            if info.get('implementation') != impl or info.get('sha256') != digests[impl]:
                raise ValueError('diagnostic binary identity differs from the explicitly verified binary')
    return digests, digests['cpp'] != baseline['digests']['cpp']


def analyze_diagnostics(directory, baseline, diagnostic_cpp_binary=None):
    """Validate separate tracing-off/on jobs and derive producer-local stage durations."""
    import event_diagnostics
    root = Path(directory).resolve()
    manifest = json.loads((root / 'event-diagnostics.json').read_text())
    if manifest.get('schema_version') != 1 or manifest.get('status') != 'execution_completed':
        raise ValueError('incomplete diagnostic manifest')
    scenarios, modes, seeds, repeats = manifest['scenarios'], manifest['modes'], manifest['seeds'], manifest['repeats']
    if (not scenarios or len(set(scenarios)) != len(scenarios) or any(s not in SCENARIOS for s in scenarios)
            or not modes or len(set(modes)) != len(modes) or any(m not in [a+'/'+p for a,p in MODES] for m in modes)
            or not seeds or len(set(seeds)) != len(seeds) or any(type(s) is not int or not 0 <= s < 2**64 for s in seeds)
            or not isinstance(repeats, int) or repeats < 1):
        raise ValueError('invalid diagnostic matrix')
    for key in ('platform', 'cpu_model', 'cpu_count', 'cgroup_cpu_max', 'cgroup_memory_max', 'gomemlimit', 'gomaxprocs', 'gogc'):
        if manifest['environment'].get(key) != baseline['manifest'].get('environment', {}).get(key):
            raise ValueError('diagnostic environment differs from comparison: ' + key)
    diagnostic_image = manifest['environment'].get('runner_image')
    baseline_image = baseline['manifest'].get('environment', {}).get('runner_image')
    if diagnostic_image and baseline_image and diagnostic_image != baseline_image:
        raise ValueError('diagnostic runner image differs from comparison')
    for key in interop.COMMON:
        if key != 'duration_ms' and manifest['config'].get(key) != baseline['manifest']['config'].get(key):
            raise ValueError('diagnostic workload differs from comparison: ' + key)
    diagnostic_digests, cpp_differs = diagnostic_identities(manifest, baseline, diagnostic_cpp_binary)
    for impl in IMPLS:
        for role in ROLES:
            info = manifest['role_binaries'][impl][role]
            snapshot = root / 'bin' / Path(info['path']).name
            if interop.file_hash(snapshot) != info['sha256']:
                raise ValueError('diagnostic binary snapshot hash mismatch')
    launcher = manifest['instrumentation']['resource_launcher']
    if interop.file_hash(root / 'bin' / Path(launcher['path']).name) != launcher['sha256']:
        raise ValueError('diagnostic launcher snapshot hash mismatch')
    environments = {impl: {'role_binaries': manifest['role_binaries'][impl]} for impl in IMPLS}
    jobs = manifest['jobs']
    expected = {(impl, s, mode, seed, repeat, event) for impl in IMPLS for s in scenarios for mode in modes
                for seed in seeds for repeat in range(1,repeats+1) for event in ('off','on')}
    observed = set()
    for i, job in enumerate(jobs):
        key = (job['impl'], job['scenario'], job['admission']+'/'+job['policy'], job['seed'], job['repeat'], job['events'])
        if key in observed: raise ValueError('duplicate diagnostic trial')
        observed.add(key)
        if job.get('index') != i or job.get('status') != 'completed' or job['events'] != ('off' if i % 2 == 0 else 'on'):
            raise ValueError('diagnostic completion or order invalid')
        if i % 2 and any(jobs[i-1][k] != job[k] for k in ('impl','scenario','admission','policy','seed','repeat')):
            raise ValueError('diagnostic pairing mismatch')
    if observed != expected: raise ValueError('missing or unexpected diagnostic trials')
    warmup = manifest.get('warmup', [])
    if len(warmup) != 2 or [j.get('impl') for j in warmup] != list(IMPLS) or any(j.get('status') != 'completed' or j.get('events') != 'off' for j in warmup):
        raise ValueError('diagnostic warmup incomplete')
    _validate_temporal_order(warmup + jobs)

    def read(job, warm=False):
        _diagnostic_raw_hashes(root, job)
        case = safe_path(root, job['run_path']).parent
        cfg = json.loads((case / 'run.json').read_text())
        adjusted = dict(job)
        if warm: adjusted['duration_ms'] = cfg['duration_ms']
        if 'gc_files' in job: adjusted['gc_sidecars'] = job['gc_files']
        # Artifacts have the diagnostic raw_files schema, validated above.
        read_manifest = dict(manifest)
        read_manifest['instrumentation'] = {}
        run = _read_run(root, adjusted, read_manifest, environments, diagnostic_digests, tail=warm)
        _validate_measurements(run, manifest)
        if cfg.get('events') != (job['events'] == 'on'):
            raise ValueError('diagnostic trace mode mismatch')
        return run

    warm_runs = [read(job, warm=True) for job in warmup]
    if (warm_runs[0]['signature'] != warm_runs[1]['signature']
            or warm_runs[0]['config']['duration_ms'] != warm_runs[1]['config']['duration_ms']
            or any(run['stats']['producer_drop'] or run['stats']['failed_unknown'] for run in warm_runs)):
        raise ValueError('diagnostic warmup workloads differ')
    cases = []
    for off_job, on_job in zip(jobs[::2], jobs[1::2]):
        off, on = read(off_job), read(on_job)
        if off['signature'] != on['signature']:
            raise ValueError('diagnostic off/on workload mismatch')
        if off_job.get('event_files') or off['config'].get('measurements', {}).get('event_files') or (off['path'].parent / 'events').exists():
            raise ValueError('tracing-off diagnostic recorded event files')
        info = on_job.get('event_files')
        if not isinstance(info, dict) or set(info) != set(ROLES): raise ValueError('missing diagnostic event files')
        case = on['path'].parent
        verified = event_diagnostics.validate_events(case / 'events', on['rows'])
        recorded = on['config'].get('measurements', {}).get('event_files', {})
        producer_path = None
        for role in ROLES:
            event_path = safe_path(root, info[role]['path'])
            if (event_path != Path(verified[role]['path']) or info[role]['sha256'] != verified[role]['sha256']
                    or recorded.get(role, {}).get('sha256') != info[role]['sha256']
                    or (case / recorded.get(role, {}).get('path', '')).resolve() != event_path):
                raise ValueError('diagnostic event file provenance mismatch')
            trailer = json.loads(event_path.read_text(encoding='utf-8').splitlines()[-1])
            resource_ref = on['config']['measurements']['resource_files'][role]['path']
            resource = json.loads((case / resource_ref).read_text())
            if trailer['pid'] != resource['child_pid']:
                raise ValueError('diagnostic event PID differs from resource child')
            if role == 'producer': producer_path = event_path
        records = {}
        for line in producer_path.read_text(encoding='utf-8').splitlines():
            record = json.loads(line)
            if record['record_type'] == 'event': records.setdefault(record['id'], {})[record['stage']] = record
        pair = report.compare_pair(off['rows'], on['rows'])
        off_status = {int(r['id']):r['status'] for r in off['rows']}
        on_status = {int(r['id']):r['status'] for r in on['rows']}
        changes = sum(off_status[k] != on_status[k] for k in off_status)
        if on_job.get('outcome_changes') != changes: raise ValueError('diagnostic outcome transition mismatch')
        for kind in ('critical','bulk'):
            stage_summary = diagnostic_stage_summary([records[int(row['id'])] for row in on['rows']
                                                      if row['class']==kind and row['status']=='completed'])
            stats = pair['classes'][kind]
            reduction = stats['mean_reduction_pct']
            cases.append({'impl':on_job['impl'], 'scenario':on_job['scenario'], 'mode':on_job['admission']+'/'+on_job['policy'],
                          'seed':on_job['seed'], 'repeat':on_job['repeat'], 'class':kind, **stage_summary,
                          'paired_n':stats['both_completed'], 'overhead_pct': -reduction if reduction is not None else None,
                          'outcome_changes':changes, 'off_path':off['path'], 'on_path':on['path']})
    return {'root': root, 'manifest':manifest, 'cases':cases, 'cpp_differs':cpp_differs,
            'cpp_digest':diagnostic_digests['cpp'],
            'image_declared_match': bool(diagnostic_image and baseline_image and diagnostic_image == baseline_image)}


def _fmt(value):
    return 'unavailable' if value is None else f'{value:.2f}'


def _pct(value):
    return 'unavailable' if value is None else f'{value:.2f}%'


def _paired_counts(effect):
    c = effect['counts']
    return f"{c['both']} / {c['reference_only']} / {c['candidate_only']} / {c['neither']}"


def _fmt_ci(value_ci):
    value, ci = value_ci
    if value is None: return 'unavailable'
    return f'{value:.2f} (CI unavailable)' if ci is None else f'{value:.2f} [{ci[0]:.2f}, {ci[1]:.2f}]'


def _write_new(path, text):
    with path.open('x', encoding='utf-8') as stream:
        stream.write(text)


def _svg(path, title, lines):
    height = 70 + 23 * len(lines)
    body = [f'<svg xmlns="http://www.w3.org/2000/svg" width="1100" height="{height}" role="img">',
            f'<title>{escape(title)}</title>', '<rect width="100%" height="100%" fill="white"/>',
            f'<text x="12" y="26" font-family="sans-serif" font-size="18">{escape(title)}</text>']
    if not lines:
        body.append('<text x="12" y="55" font-family="sans-serif" font-size="12">No measured values available.</text>')
    for i, (label, width, detail) in enumerate(lines):
        y = 45 + i * 23
        body += [f'<text x="12" y="{y+12}" font-family="sans-serif" font-size="11">{escape(label)}</text>',
                 f'<rect x="350" y="{y}" width="{max(0, min(600, width)):.2f}" height="14" fill="#2563eb"/>',
                 f'<text x="960" y="{y+12}" font-family="sans-serif" font-size="11">{escape(detail)}</text>']
    body.append('</svg>')
    _write_new(path, '\n'.join(body) + '\n')


def render_report(result, destination):
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    runs = result['runs']
    manifest = result['manifest']
    completed = sum(r['stats']['completed'] for r in runs)
    generated = sum(r['stats']['generated'] for r in runs)
    dropped = sum(r['stats']['producer_drop'] for r in runs)
    unknown = sum(r['stats']['failed_unknown'] for r in runs)
    def display_effect(effect):
        return {**effect, 'effect':None, 'ci':None, 'valid':False} if manifest['profile'] == 'quick' else effect
    priority = {(impl, scenario): display_effect(_effect(runs, impl, scenario, 'push/fifo', 'push/priority', 'critical'))
                for impl in IMPLS for scenario in ('burst', 'slow')}
    lines = ['# C++ and Go comparison', '', '## 60-second summary', '',
             f"Fresh matched {manifest['profile']} matrix: {len(runs)} measured trials, seeds {manifest['seeds']}, {manifest['repeats']} repeat(s) each. "
             f'{completed}/{generated} messages completed; {dropped} producer drops and {unknown} unknown outcomes.', '',
             ('Priority and language effects are not interpreted for this functional smoke run.' if manifest['profile'] == 'quick' else
              'Priority vs FIFO under push: ' + '; '.join(f"{impl} {scenario}: {_pct(priority[(impl, scenario)]['effect'])} reduction (direction {_verdict(priority[(impl, scenario)])}; published magnitude inconclusive)" for impl in IMPLS for scenario in ('burst', 'slow')) + '.'), '',
             'Credit, bulk-cost and pre-send findings are assessed below; a nonsignificant difference alone cannot establish equivalence. Tail results and resource measurements are reported separately.', '',
             'C++ and Go trials ran sequentially in matched order; other host activity and drift are not ruled out. Go-only GC snapshots add measurement overhead that was not separately quantified; C++ has no matching GC collection. Timings are observational on this host; ACK means simulated sink completion, not durability.', '',
             f"Binary SHA-256: C++ `{result['digests']['cpp']}`; Go `{result['digests']['go']}`.", '',
             f"Binary sizes: C++ {result['binary_sizes']['cpp']} bytes; Go {result['binary_sizes']['go']} bytes. Sizes are for the verified executables.", '',
             '## Execution environment', '',
             'The runner image is caller-declared, not independently attested. CPU and memory limits below are the recorded shared cgroup values.', '',
             '| Field | Recorded value |', '|---|---|']
    if manifest['profile'] == 'quick':
        lines.insert(4, 'This quick run is a functional smoke check only. Its timings are not drift-controlled performance evidence, and no language-performance finding is claimed. A quick matrix does not support confidence intervals or replication conclusions.')
        lines.insert(5, '')
    for key in ('platform', 'cpu_model', 'cpu_count', 'python', 'cgroup_cpu_max', 'cgroup_memory_max', 'gomemlimit', 'gomaxprocs', 'gogc', 'runner_image'):
        value = manifest.get('environment', {}).get(key)
        lines.append(f"| {key} | {escape(str(value)) if value is not None else 'unavailable'} |")
    method = result.get('resource_method')
    if method:
        lines.append(f"| resource_method | {escape(str(method[0]))} |")
        lines.append(f"| resource_launcher_sha256 | {escape(str(method[1])) if method[1] else 'unavailable'} |")
    lines += ['',
             '## Completion and latency', '',
             'Latency summaries use completed messages only; numbers are equal-seed averages of per-run statistics with conditional 95% bootstrap intervals in brackets. P99 is reported only if each included run has at least 1,000 completed messages. '
             'Run-level outcomes and raw ledgers remain linked in the evidence table.', '',
             '| Implementation | Scenario | Mode | Class | Completed / generated | Drops | Unknown | Mean ms [95% CI] | Median ms [95% CI] | P90 ms [95% CI] | P99 ms [95% CI] |',
             '|---|---|---|---|---:|---:|---:|---:|---:|---:|---|']
    cdf_data = []
    resource_data, cpu_data, gc_data = [], [], []
    for impl in IMPLS:
        for scenario in SCENARIOS:
            for a, p in MODES:
                group = [r for r in runs if r['job']['impl'] == impl and r['job']['scenario'] == scenario and r['job']['admission'] == a and r['job']['policy'] == p]
                for kind in ('critical', 'bulk'):
                    values = [report.latency_parts(row)[2] for run in group for row in run['rows'] if row['class'] == kind and row['status'] == 'completed']
                    total = sum(1 for run in group for row in run['rows'] if row['class'] == kind)
                    drops = sum(1 for run in group for row in run['rows'] if row['class'] == kind and row['status'] == 'producer_drop')
                    unknown = sum(1 for run in group for row in run['rows'] if row['class'] == kind and row['status'] == 'failed_unknown')
                    st = absolute_summary(group, kind)
                    lines.append(f"| {impl} | {scenario} | {a}/{p} | {kind} | {len(values)} / {total} | {drops} | {unknown} | {_fmt_ci(st['mean'])} | {_fmt_ci(st['median'])} | {_fmt_ci(st['p90'])} | {_fmt_ci(st['p99'])} |")
                    if values: cdf_data.append((impl, scenario, a+'/'+p, kind, sorted(values)))
    lines += ['', '## Paired language latency comparison', '',
              'Each matched case compares C++ with Go on the same workload. Positive reduction favors Go. Paired completed messages are used for descriptive effects; intervals are suppressed when any outcome is incomplete.', '',
              '| Scenario | Mode | Class | Go vs C++ reduction | 95% CI | Both / C++ only / Go only / neither completed |', '|---|---|---|---:|---|---|']
    for scenario in SCENARIOS:
        for a, p in MODES:
            for kind in ('critical', 'bulk'):
                effect = display_effect(_language_effect(runs, scenario, a, p, kind))
                ci = 'unavailable' if effect['ci'] is None else f"[{effect['ci'][0]:.2f}, {effect['ci'][1]:.2f}]%"
                lines.append(f"| {scenario} | {a}/{p} | {kind} | {_pct(effect['effect'])} | {ci} | {_paired_counts(effect)} |")
    repo_root = Path(__file__).resolve().parent.parent
    checksum_tests = [repo_root/'tests/test_network.py', repo_root/'go/internal/collector/server_test.go',
                      repo_root/'go/internal/sink/sink_test.go']
    checksum_links = [os.path.relpath(path, destination).replace('\\','/') for path in checksum_tests]
    lines += ['', 'The benchmark did not inject corruption, so it does not measure checksum detection. '
              f'The [shared network test](<{checksum_links[0]}>) exercises rejection of a corrupt payload; '
              f'the Go [collector](<{checksum_links[1]}>) and [sink](<{checksum_links[2]}>) tests also cover corrupt frames. '
              'Test-source coverage alone does not establish that these checks passed in this measurement.', '']
    lines += ['',
              '## Replication verdicts', '',
              'For burst and slow priority effects, the directional verdict held means the 95% interval is entirely above zero; didn’t hold means entirely below zero; otherwise inconclusive. Historical reference reductions were 10.40% (burst) and 13.31% (slow); those published magnitudes are not declared replicated without a predefined equivalence margin. '
              'Any losses or unknown outcomes make a verdict inconclusive. Mode-effect bootstrap resamples each mode’s repeats independently within each fixed seed because mode runs were shuffled, while the adjacent C++/Go comparison resamples matched run pairs. Intervals are conditional on the tested seeds and are weak with only three seeds. '
              'One seed or one repeat cannot support an interval. Credit directions describe each policy within a single scenario; a positive reduction favors credit over push. The historical across-scenario claim of no consistent gain remains inconclusive: no across-scenario decision criterion or equivalence margin was predefined. Pre-send share uses priority push separately for burst and slow, matching the historical scope (98.7% and 98.1%, respectively). It is the ratio of equal-seed averages of per-run mean pre-send and total critical latency; the paired components of each run are resampled jointly within seed. The stacked chart instead pools critical-message latency. No equivalence margin was specified for the historical magnitudes, so their replication remains inconclusive.', '',
              'Pair counts are both completed / reference only / candidate only / neither, for the stated class, matched by seed, repeat label and logical ID; repeat labels do not establish timing pairing across modes.', '',
              '| Implementation | Finding | Effect (positive favors candidate) | 95% CI | Pair counts | Verdict |', '|---|---|---:|---|---|---|']
    effects = []
    for impl in IMPLS:
        for scenario in ('burst', 'slow'):
            e = priority[(impl, scenario)]
            ci = 'unavailable' if e['ci'] is None else f"[{e['ci'][0]:.2f}, {e['ci'][1]:.2f}]%"
            lines.append(f"| {impl} | {scenario}: priority vs FIFO, critical | {_pct(e['effect'])} | {ci} | {_paired_counts(e)} | direction {_verdict(e)}; magnitude inconclusive |")
            effects.append((f'{impl} {scenario}', e))
        for scenario in SCENARIOS:
            pair = [display_effect(_effect(runs, impl, scenario, 'push/'+policy, 'credit/'+policy, 'critical')) for policy in ('fifo', 'priority')]
            descriptions = '; '.join(f"{policy}: {_pct(e['effect'])} " + ('CI unavailable' if e['ci'] is None else f"CI [{e['ci'][0]:.2f}, {e['ci'][1]:.2f}]%") for policy, e in zip(('fifo', 'priority'), pair))
            pair_counts = '; '.join(f'{policy}: {_paired_counts(e)}' for policy, e in zip(('fifo', 'priority'), pair))
            directions = '; '.join(f'{policy}: {_credit_direction(e)}' for policy, e in zip(('fifo', 'priority'), pair))
            lines.append(f'| {impl} | {scenario}: credit vs push, critical | {descriptions} | see effect | {pair_counts} | {directions} |')
        bulk = display_effect(_effect(runs, impl, 'burst', 'push/fifo', 'push/priority', 'bulk'))
        ci = 'unavailable' if bulk['ci'] is None else f"[{bulk['ci'][0]:.2f}, {bulk['ci'][1]:.2f}]%"
        lines.append(f"| {impl} | burst: bulk cost about 1% | {_pct(bulk['effect'])} reduction | {ci} | {_paired_counts(bulk)} | inconclusive |")
        for scenario, reference in (('burst', '98.7%'), ('slow', '98.1%')):
            share, share_ci, n, run_count = _presend_share(runs, impl, scenario)
            if manifest['profile'] == 'quick': share, share_ci = None, None
            ci = 'unavailable' if share_ci is None else f'[{share_ci[0]:.2f}, {share_ci[1]:.2f}]%'
            lines.append(f'| {impl} | {scenario}: priority push critical pre-send share (historical {reference}) | {_pct(share)} | {ci} | {n} completed critical messages / {run_count} runs | magnitude inconclusive |')
    lines += ['', '## Resources', '',
              'CPU is the sum of process-lifetime Linux wait4 user+system CPU for all three roles, normalized by completed messages; each RSS column is the mean of that role’s process peak, not a simultaneous combined peak. Resource columns are descriptive by implementation; paired CPU effects and confidence intervals were not calculated. wait4 includes the pre-exec launcher footprint, so peaks are not application-only; a Python parent can impose a particularly large RSS floor. Values are unavailable unless wait4 collection succeeded in every run. Go GC totals use runtime.MemStats pause deltas from per-role sidecars; histogram event counts use runtime/metrics and are not substituted for elapsed pause time.', '',
              '| Implementation | Scenario | Mode | CPU s / 1,000 completed | Producer peak KiB | Collector peak KiB | Sink peak KiB | Go GC pause ms, producer / collector / sink | Go GC pause events, producer / collector / sink |',
              '|---|---|---|---:|---:|---:|---:|---|---|']
    resource_data = []
    for impl in IMPLS:
        for scenario in SCENARIOS:
            for a, p in MODES:
                group = [r for r in runs if r['job']['impl'] == impl and r['job']['scenario'] == scenario and r['job']['admission'] == a and r['job']['policy'] == p]
                exact = bool(manifest.get('instrumentation', {}).get('exact_resources')) and all(r['config'].get('exact_resources') is True for r in group)
                cpu = []
                for run in group:
                    measurements = run['config'].get('measurements', {})
                    values = [measurements.get(role + '_cpu_seconds') for role in ROLES]
                    if exact and run['stats']['completed'] and all(isinstance(v, (int, float)) and v >= 0 for v in values):
                        cpu.append(sum(values) * 1000 / run['stats']['completed'])
                cpu_text = _fmt(statistics.mean(cpu)) if len(cpu) == len(group) else 'unavailable'
                if len(cpu) == len(group): cpu_data.append((f'{impl} {scenario} {a}/{p}', statistics.mean(cpu)))
                rss_text = []
                for role in ROLES:
                    values = [r['config'].get('measurements', {}).get(role + '_peak_rss_kib') for r in group]
                    value = statistics.mean(values) if exact and all(isinstance(v, (int, float)) and v > 0 for v in values) else None
                    rss_text.append(_fmt(value))
                    if value is not None: resource_data.append((f'{impl} {scenario} {a}/{p} {role}', value))
                gc_text, gc_counts = [], []
                for role in ROLES:
                    values = [r['gc'][role]['pause_ns'] / 1e6 for r in group if role in r['gc']]
                    counts = [r['gc'][role]['pause_count'] for r in group if role in r['gc']]
                    gc_text.append(f'{statistics.mean(values):.3f} (n={len(values)})' if len(values) == len(group) and impl == 'go' else 'unavailable')
                    gc_counts.append(f'{statistics.mean(counts):.1f} (n={len(counts)})' if len(counts) == len(group) and impl == 'go' else 'unavailable')
                    if len(values) == len(group) and impl == 'go': gc_data.append((f'{impl} {scenario} {a}/{p} {role}', statistics.mean(values)))
                lines.append(f"| {impl} | {scenario} | {a}/{p} | {cpu_text} | {rss_text[0]} | {rss_text[1]} | {rss_text[2]} | {' / '.join(gc_text)} | {' / '.join(gc_counts)} |")
    saturation = result.get('saturation')
    lines += ['', '## Separate saturation sweep', '']
    if saturation:
        sm = saturation['manifest']
        if sm['kind'] == 'saturation_smoke':
            lines += ['This dataset is a short functional smoke run. It cannot establish a throughput plateau or a capacity finding.', '']
        lines += ['This separate steady-load sweep compares 200 and 400 offered messages/s. The predeclared descriptive plateau criterion requires each of three equal bins in the final half, and the entire final half, to differ by at most 10% in both messages/s and decimal MB/s; the higher-rate run must also have known drops or post-offer completions of at least max(10, 1% generated). Unknown outcomes, unstable or unbounded cgroups, or a missing caller-declared image digest force an inconclusive result. One observation per rate does not establish a universal capacity or bottleneck.', '',
                  'The runner image digest is caller-declared rather than independently attested. Matching workload, role hashes, per-case artifacts, resource data, and recorded cgroup snapshots were independently validated.', '',
                  '| Implementation | Mode | Offered msg/s | Generated | Completed | Drops | Unknown | Completed after offer | Offer-window msg/s | Offer-window MB/s | Final-half msg/s | Final-half MB/s | Evidence |',
                  '|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|']
        sat_messages, sat_bytes = [], []
        for impl in IMPLS:
            for admission,policy in MODES:
                for rate in (200,400):
                    record = saturation['data'][(impl,admission,policy,rate)]
                    s = record['summary']; evidence=os.path.relpath(record['run']['path'],destination).replace('\\','/')
                    label=f'{impl} {admission}/{policy} offered {rate}'
                    sat_messages.append((label,s['steady_messages_per_second']))
                    sat_bytes.append((label,s['steady_megabytes_per_second']))
                    lines.append(f"| {impl} | {admission}/{policy} | {rate} | {s['generated']} | {s['completed']} | {s['producer_drop']} | {s['failed_unknown']} | {s['completed_after_offer']} | {s['completion_offer_messages_per_second']:.2f} | {s['completion_offer_megabytes_per_second']:.2f} | {s['steady_messages_per_second']:.2f} | {s['steady_megabytes_per_second']:.2f} | [run metadata](<{evidence}>) |")
        lines += ['', '| Implementation | Mode | Predeclared plateau assessment | Known backlog or drops / threshold |', '|---|---|---|---:|']
        for impl in IMPLS:
            for admission,policy in MODES:
                a = saturation['assessments'][(impl,admission,policy)]
                lines.append(f"| {impl} | {admission}/{policy} | {a['status']} | {a['known_backlog_or_drops']} / {a['backlog_threshold']} |")
        lines += ['', '![Saturation sweep messages per second](saturation-messages.svg)', '', '![Saturation sweep MB per second](saturation-megabytes.svg)', '']
        for name,title,data in (('saturation-messages.svg','Final-half completions per second',sat_messages),('saturation-megabytes.svg','Final-half decimal MB per second',sat_bytes)):
            maximum=max((v for _,v in data),default=0)
            _svg(destination/name,title,[(label,600*v/maximum if maximum else 0,f'{v:.2f}') for label,v in data])
    else:
        lines.append('Not collected: saturation throughput and plateau assessment are unavailable.')
    lines += ['', '## Tail extension', '']
    if result['tail_runs']:
        lines += ['Each row is an individual extended tail run. Tail latency statistics use completed messages only; drops and unknown outcomes are excluded and shown separately. P99 requires at least 1,000 completed messages in that class. Confidence intervals are unavailable for these single runs.', '',
                  '| Implementation | Scenario | Mode | Seed | Repeat | Offered duration ms | Class | Generated | Completed n | Drops | Unknown | Mean ms | Median ms | P90 ms | P99 ms | Evidence |', '|---|---|---|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---|']
        for run in result['tail_runs']:
            j=run['job']; path=os.path.relpath(run['path'], destination).replace('\\', '/')
            for kind in ('critical', 'bulk'):
                rows=[row for row in run['rows'] if row['class']==kind]
                vals=[report.latency_parts(row)[2] for row in rows if row['status']=='completed']
                st=run_stats(vals)
                drops=sum(row['status']=='producer_drop' for row in rows)
                unknown=sum(row['status']=='failed_unknown' for row in rows)
                lines.append(f"| {j['impl']} | {j['scenario']} | {j['admission']}/{j['policy']} | {j['seed']} | {j['repeat']} | {j['duration_ms']} | {kind} | {len(rows)} | {st['n']} | {drops} | {unknown} | {_fmt(st['mean'])} | {_fmt(st['median'])} | {_fmt(st['p90'])} | {_fmt(st['p99'])} | [run metadata](<{path}>) |")
    else:
        lines.append('Not collected in this profile; no tail extension result is claimed.')
    diagnostic = result.get('diagnostics')
    lines += ['', '## Separate event diagnostics', '']
    if diagnostic:
        diagnostic_config = diagnostic['manifest']['config']
        image_note = 'The caller-declared runner image matches the baseline declaration; the declaration is not independently attested.' if diagnostic['image_declared_match'] else 'A matching runner image could not be verified from the declarations.'
        binary_note = (f"Diagnostic C++ uses separately verified SHA-256 `{diagnostic['cpp_digest']}`, which differs from the original baseline binary. Events-off and events-on both use that diagnostic build; their difference does not measure the diagnostic build's disabled-check overhead relative to the original." if diagnostic['cpp_differs'] else 'Diagnostic and baseline C++ binary hashes match.')
        lines += ['These are separate tracing-off/on trials, not baseline comparison samples. The event files use CLOCK_MONOTONIC in a validated common time namespace. Stage means are producer-local and use completed messages with an ordered, sign-resolved chain; intended-clock conversion uncertainty is recorded. Missing or uncertainty-crossing chains are excluded and counted. Tracing adds clock calls, buffering and locks.', '',
                  f"Diagnostic workload: {diagnostic_config['duration_ms']} ms, {diagnostic_config['rate']} messages/s, critical fraction {diagnostic_config['critical_fraction']}, queue {diagnostic_config['queue_items']}, buffer {diagnostic_config['buffer_bytes']} bytes, sink {diagnostic_config['sink_rate']} bytes/s; scenarios {diagnostic['manifest']['scenarios']}, seeds {diagnostic['manifest']['seeds']}, repeats {diagnostic['manifest']['repeats']}. {image_note} {binary_note}", '',
                  'Overhead is the matched trace-on versus trace-off change in mean latency, for messages completed in both runs; a positive value means tracing was slower. These are individual paired observations, not confidence intervals. Outcome changes are reported for the whole trial.', '',
                  '| Implementation | Scenario | Mode | Seed | Repeat | Class | Stage n | Uncertain n | Max intended uncertainty ns | Lateness ms | Creation→enqueue ms | Queue ms | Preparation/connect ms | Trace overhead | Paired n | Outcome changes | Evidence |',
                  '|---|---|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|']
        for case in diagnostic['cases']:
            means=case['means'] or [None]*4
            off=os.path.relpath(case['off_path'], destination).replace('\\','/')
            on=os.path.relpath(case['on_path'], destination).replace('\\','/')
            lines.append(f"| {case['impl']} | {case['scenario']} | {case['mode']} | {case['seed']} | {case['repeat']} | {case['class']} | {case['n']} | {case['uncertain']} | {case['uncertainty_ns']} | {_fmt(means[0])} | {_fmt(means[1])} | {_fmt(means[2])} | {_fmt(means[3])} | {_pct(case['overhead_pct'])} | {case['paired_n']} | {case['outcome_changes']} | [off](<{off}>) / [on](<{on}>) |")
        lines += ['', 'Diagnostic stage shares below use the same completed, sign-resolved messages as the duration table. '
                  'Each percentage is the sum of that stage duration divided by the sum of scheduled-to-producer-terminal latency for those messages; '
                  'they are descriptive diagnostics, not components of baseline confidence intervals.', '',
                  '| Implementation | Scenario | Mode | Seed | Repeat | Class | n | Lateness | Creation→enqueue | Queue | Preparation/connect | Total pre-send |',
                  '|---|---|---|---:|---:|---|---:|---:|---:|---:|---:|---:|']
        for case in diagnostic['cases']:
            shares=case['shares'] or [None]*4
            total=sum(shares) if case['shares'] is not None else None
            lines.append(f"| {case['impl']} | {case['scenario']} | {case['mode']} | {case['seed']} | {case['repeat']} | {case['class']} | {case['n']} | {_pct(shares[0])} | {_pct(shares[1])} | {_pct(shares[2])} | {_pct(shares[3])} | {_pct(total)} |")
        event_manifest=os.path.relpath(diagnostic['root']/'event-diagnostics.json', destination).replace('\\','/')
        event_input=os.path.relpath(diagnostic['root'], repo_root).replace('\\','/')
        command='python3 scripts/export_events.py --input '+shlex.quote(event_input)+' --output diagnostic-messages.csv'
        lines += ['', f'[Diagnostic manifest and trace references](<{event_manifest}>). From the repository root, export the validated event-on messages with:', '',
                  f'```sh\n{command}\n```', '',
                  'The exported scheduled timestamp is the intended offer time; completed is sink service completion, and terminal is the producer-observed outcome. '
                  'The export contains diagnostic messages only, not the uninstrumented baseline or tail trials. Missing events remain blank.', '']
        if diagnostic.get('export'):
            evidence=diagnostic['export']
            export_path=os.path.relpath(evidence['path'],destination).replace('\\','/')
            lines += [f"[Validated diagnostic per-message CSV](<{export_path}>) — {evidence['rows']} message rows; SHA-256 `{evidence['sha256']}`. The file matched a freshly regenerated export of the validated traces.", '']
        lines += ['', '![Diagnostic producer stage breakdown](diagnostic-stages.svg)', '']
        _diagnostic_chart(destination / 'diagnostic-stages.svg', diagnostic['cases'])
    else:
        lines.append('Not collected: individual pre-send stages are unavailable.')
    engineering_data = result.get('engineering')
    lines += ['', '## Engineering measurements', '']
    if engineering_data:
        eng = engineering_data['manifest']
        evidence = os.path.relpath(engineering_data['root']/'engineering.json',destination).replace('\\','/')
        if eng.get('errors'):
            lines += ['Some optional provenance commands failed; consult the engineering manifest. Missing Git information is not inferred.', '']
        current_source = eng.get('source_provenance', {})
        cpp_source = eng.get('cpp_source_provenance', {})
        if not current_source.get('git_head'):
            lines += ['Git HEAD was unavailable during the engineering run. A caller-declared source revision, if present, is unverified.', '']
        if cpp_source.get('declared_commit'):
            lines += [f"The original C++ source commit `{escape(str(cpp_source['declared_commit']))}` is caller-declared and was not verified against Git during this measurement.", '']
        lines += ['Separate build and test measurements; C++ inventory/build use the supplied original source snapshot, while Go inventory/build use the current Go source. Source inventories exclude tests and generated files. Code-bearing lines are a lexical approximation, not AST statements. Build timing includes CMake configure for C++ and a fresh Go build cache; these are different workflows. Fresh `--help` process timings do not control OS cache state and are not cold-start measurements.', '',
                  f'[Engineering manifest and hashed command logs](<{evidence}>)', '',
                  '| Implementation | Source files | Physical lines | Nonblank lines | Approx. code-bearing lines | Fresh build s | Rebuilt hash matches measured binary | Startup median ms (n) | Image bytes | Image binary matches measured binary |',
                  '|---|---:|---:|---:|---:|---:|---|---:|---:|---|']
        for impl in IMPLS:
            inv=eng['inventory'][impl]; build=eng['builds'][impl]; startup=eng['startup'][impl]
            image=eng.get('images',{}).get(impl)
            image_size=str(image['size_bytes']) if image else 'unavailable'
            image_match=str(image.get('matches_frozen_binary','unverified')).lower() if image else 'unavailable'
            median=statistics.median(s['wall_seconds'] for s in startup['samples'])*1000
            lines.append(f"| {impl} | {len(inv['files'])} | {inv['totals']['physical']} | {inv['totals']['nonblank']} | {inv['totals']['code_bearing']} | {build['wall_seconds']:.2f} | {str(build['matches_frozen']).lower()} | {median:.2f} ({startup['n']}) | {image_size} | {image_match} |")
        tests=eng['tests']; go=tests['go']; core=tests['cpp_core']; py=tests['cpp_python']
        lines += ['', 'Image inspection and extracted-binary identities are caller-supplied evidence; a nonmatching image is not the frozen benchmark binary. The repository’s C++ runtime Dockerfile uses an Ubuntu base; its Go Dockerfile uses a scratch base with a statically built executable. These packaging choices affect image sizes, and image inspection alone does not establish which Dockerfiles were used. Build hashes may differ because compiler, linker, path or embedded version metadata differs; no identity is inferred from source alone.', '',
                  '| Test workload | Count | Wall seconds |', '|---|---:|---:|',
                  f"| C++ core assertions reported by binary | {core['checks']} | {core['wall_seconds']:.2f} |",
                  f"| C++ shared Python unittest methods run (skipped {py['counts']['skipped']}) | {py['counts']['methods_run']} | {py['wall_seconds']:.2f} |",
                  f"| Go top-level tests passed / failed / skipped | {go['counts']['top_level_tests']['passed']} / {go['counts']['top_level_tests']['failed']} / {go['counts']['top_level_tests']['skipped']} | {go['wall_seconds']:.2f} |"]
        for category in ('subtests','fuzz_targets','fuzz_seed_cases'):
            counts = go['counts'][category]
            lines.append(f"| Go {category} passed / failed / skipped (included in above Go run time) | {counts['passed']} / {counts['failed']} / {counts['skipped']} | included above |")
        for item in tests['go_python_process']:
            lines.append(f"| Go real-process Python suite {escape(item['command'])} (skipped {item['counts']['skipped']}) | {item['counts']['methods_run']} | {item['wall_seconds']:.2f} |")
        lines += ['', 'Counts describe different test units and are not a direct measure of test quality or equivalent coverage. Go tests ran after the fresh Go build, so the build cache was partly warm.', '']
    else:
        lines.append('Not collected: source line counts, build/test timing and counts, image size and startup timing are unavailable.')
    lines += ['', '## Evidence and limits', '',
              'The uninstrumented baseline records intended/send/end timestamps only. Its individual creation, enqueue, scheduling, receive and sink-completion stages were not collected. Separate diagnostic events must not be substituted into baseline confidence intervals; different process timestamp epochs are not assumed interchangeable.', '',
              ('Saturation throughput was not established by a rate ramp and is unavailable. ' if not saturation else 'The separate sweep has only one run per offered rate and cannot establish a universal capacity. ') + 'Combined simultaneous peak resident memory is unavailable; per-process wait4 peaks are not additive. Cold-cache startup is not measured.', '',
              f"Tail extension: {manifest.get('tail', {}).get('status', 'not recorded')}; the original scenarios have not been lengthened by this report.", '',
              '| Implementation | Scenario | Mode | Seed | Repeat | Completed | Drops | Unknown | Evidence |', '|---|---|---|---:|---:|---:|---:|---:|---|']
    for run in runs:
        j, s = run['job'], run['stats']; path = os.path.relpath(run['path'], destination).replace('\\', '/')
        lines.append(f"| {j['impl']} | {j['scenario']} | {j['admission']}/{j['policy']} | {j['seed']} | {j['repeat']} | {s['completed']} | {s['producer_drop']} | {s['failed_unknown']} | [run metadata](<{path}>) |")
    lines += ['', '![Latency CDFs](latency-cdf.svg)', '', '![Priority effect confidence intervals](priority-effects.svg)', '',
              '![Pre-send share](pre-send.svg)', '', '![Per-role peak RSS](resources.svg)', '',
              '![CPU per 1,000 completions](cpu.svg)', '', '![Go GC pauses](gc.svg)', '']
    _make_charts(destination, cdf_data, effects, runs, resource_data, cpu_data, gc_data)
    return '\n'.join(lines)


def _diagnostic_chart(path, cases):
    rows = [c for c in cases if c['means'] is not None]
    maximum = max((sum(c['means']) for c in rows), default=0)
    height = 105 + 24 * len(rows)
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="{height}" role="img"><title>Diagnostic producer pre-send stages</title><rect width="100%" height="100%" fill="white"/><text x="12" y="23" font-size="16">Separate diagnostic trials: producer pre-send stages</text><text x="12" y="43" font-size="11">Lateness (blue), creation to enqueue (teal), queue (orange), preparation and connection (purple). Each row is a mean.</text>']
    if not rows:
        svg.append('<text x="12" y="70" font-size="12">No complete stage chains were measured.</text>')
    for index, case in enumerate(rows):
        y = 57 + 24 * index
        label = f"{case['impl']} {case['scenario']} {case['mode']} {case['class']} (n={case['n']})"
        svg.append(f'<text x="12" y="{y+12}" font-size="10">{escape(label)}</text>')
        x = 420
        for value, color in zip(case['means'], ('#2563eb', '#0d9488', '#ea580c', '#9333ea')):
            width = 600 * value / maximum if maximum else 0
            svg.append(f'<rect x="{x:.2f}" y="{y}" width="{width:.2f}" height="14" fill="{color}"/>')
            x += width
        svg.append(f'<text x="1030" y="{y+12}" font-size="10">{sum(case["means"]):.3f} ms</text>')
    svg.append('</svg>')
    _write_new(path, '\n'.join(svg))


def _make_charts(destination, cdfs, effects, runs, resources, cpus, gc):
    # CDFs use empirical step paths; values are pooled descriptively, not independent samples.
    panels = []
    maxima = {(scenario, kind): max((max(v) for _, s, _, k, v in cdfs if s == scenario and k == kind), default=1) or 1 for scenario in SCENARIOS for kind in ('critical', 'bulk')}
    for impl, scenario, mode, kind, values in cdfs:
        max_x = maxima[(scenario, kind)]
        segments = ['350,210']
        for i, value in enumerate(values):
            x = 350 + 600 * value / max_x
            segments += [f'{x:.2f},{210 - 140*i/len(values):.2f}', f'{x:.2f},{210 - 140*(i+1)/len(values):.2f}']
        points = ' '.join(segments + ['950,70'])
        panels.append((impl, scenario, mode, kind, max_x, points))
    height = max(280, 245 * len(panels))
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="1100" height="{height}" role="img"><title>Latency CDFs, common x-axis within scenario and class</title><rect width="100%" height="100%" fill="white"/>']
    for i, (impl, scenario, mode, kind, max_x, points) in enumerate(panels):
        offset = i * 245
        svg.append(f'<g transform="translate(0 {offset})"><text x="12" y="80" font-size="12">{escape(impl+" "+scenario+" "+mode+" "+kind)}</text><text x="350" y="235" font-size="11">0 to {max_x:.2f} ms (common within scenario and class); y = 0 to 1</text><line x1="350" y1="210" x2="950" y2="210" stroke="#555"/><line x1="350" y1="70" x2="350" y2="210" stroke="#555"/><polyline fill="none" stroke="#2563eb" points="{points}"/></g>')
    svg.append('</svg>'); _write_new(destination / 'latency-cdf.svg', '\n'.join(svg))
    extent = max([abs(v) for _, e in effects for v in ([e['effect']] if e['effect'] is not None else []) + (list(e['ci']) if e['ci'] else [])] + [1])
    height = 90 + len(effects) * 35
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="1100" height="{height}" role="img"><title>Priority effect and 95% confidence interval</title><rect width="100%" height="100%" fill="white"/><text x="12" y="24" font-size="16">Priority reduction %, positive favors priority</text><line x1="650" y1="40" x2="650" y2="{height-15}" stroke="#555"/><text x="640" y="38" font-size="10">0%</text>']
    for i, (label, effect) in enumerate(effects):
        y = 50 + i * 35
        svg.append(f'<text x="12" y="{y+12}" font-size="11">{escape(label)}</text>')
        if effect['effect'] is not None:
            x = 650 + 280 * effect['effect'] / extent
            svg.append(f'<rect x="{min(650,x):.2f}" y="{y}" width="{abs(x-650):.2f}" height="14" fill="#2563eb"/>')
        if effect['ci'] is None:
            svg.append(f'<text x="950" y="{y+12}" font-size="10">CI unavailable</text>')
        else:
            lo, hi = (650 + 280 * v / extent for v in effect['ci'])
            svg.append(f'<line x1="{lo:.2f}" y1="{y+7}" x2="{hi:.2f}" y2="{y+7}" stroke="#111" stroke-width="2"/><line x1="{lo:.2f}" y1="{y+2}" x2="{lo:.2f}" y2="{y+12}" stroke="#111"/><line x1="{hi:.2f}" y1="{y+2}" x2="{hi:.2f}" y2="{y+12}" stroke="#111"/>')
    svg.append('</svg>'); _write_new(destination / 'priority-effects.svg', '\n'.join(svg))
    pre = []
    for impl in IMPLS:
        for scenario in SCENARIOS:
            for a, p in MODES:
                vals = [report.latency_parts(row) for run in runs if run['job']['impl'] == impl and run['job']['scenario'] == scenario and run['job']['admission'] == a and run['job']['policy'] == p for row in run['rows'] if row['class'] == 'critical' and row['status'] == 'completed']
                pre_ms = sum(v[0] for v in vals); total = sum(v[2] for v in vals)
                if total: pre.append((f'{impl} {scenario} {a}/{p}', pre_ms/total))
    height=80+len(pre)*23
    svg=[f'<svg xmlns="http://www.w3.org/2000/svg" width="1100" height="{height}" role="img"><title>Critical latency: pre-send and post-send</title><rect width="100%" height="100%" fill="white"/><text x="12" y="23" font-size="16">Critical latency share: pre-send (blue), post-send (orange)</text><text x="12" y="40" font-size="11">Individual pre-send stages were not collected</text>']
    for i,(label,share) in enumerate(pre):
        y=52+i*23; x=350+600*share
        svg.append(f'<text x="12" y="{y+12}" font-size="11">{escape(label)}</text><rect x="350" y="{y}" width="{600*share:.2f}" height="14" fill="#2563eb"/><rect x="{x:.2f}" y="{y}" width="{600*(1-share):.2f}" height="14" fill="#ea580c"/><text x="960" y="{y+12}" font-size="10">{100*share:.1f}% pre</text>')
    svg.append('</svg>'); _write_new(destination / 'pre-send.svg', '\n'.join(svg))
    maximum = max((v for _, v in resources), default=0)
    _svg(destination / 'resources.svg', 'Per-role process peak RSS KiB (missing data unavailable)', [(label, 600*v/maximum, f'{v:.0f}') for label, v in resources] if maximum else [])
    maximum = max((v for _, v in cpus), default=0)
    _svg(destination / 'cpu.svg', 'Process CPU seconds per 1,000 completed messages', [(label, 600*v/maximum, f'{v:.2f}') for label, v in cpus] if maximum else [])
    maximum = max((v for _, v in gc), default=0)
    _svg(destination / 'gc.svg', 'Go GC pause milliseconds per role', [(label, 600*v/maximum if maximum else 0, f'{v:.3f}') for label, v in gc])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', required=True)
    parser.add_argument('--cpp-binary', required=True)
    parser.add_argument('--go-binary', required=True)
    parser.add_argument('--diagnostics', help='separate completed tracing-off/on dataset')
    parser.add_argument('--diagnostic-cpp-binary', help='explicitly verify a diagnostic C++ binary distinct from baseline')
    parser.add_argument('--diagnostic-export', help='verify and link an existing per-message diagnostic CSV')
    parser.add_argument('--saturation', help='separate completed matched saturation sweep')
    parser.add_argument('--engineering', help='separate completed engineering measurement dataset')
    parser.add_argument('--output', required=True, help='report directory; generated filenames must not already exist')
    args = parser.parse_args()
    if args.diagnostic_export and not args.diagnostics:
        raise ValueError('--diagnostic-export requires --diagnostics')
    destination = Path(args.output)
    if any((destination / name).exists() for name in OUTPUT_FILES):
        raise ValueError('a report output file already exists; choose a fresh directory')
    result = analyze(args.input, args.cpp_binary, args.go_binary)
    if args.diagnostics:
        result['diagnostics'] = analyze_diagnostics(args.diagnostics, result, args.diagnostic_cpp_binary)
        if args.diagnostic_export:
            result['diagnostics']['export'] = validate_diagnostic_export(args.diagnostics,args.diagnostic_export)
    elif args.diagnostic_cpp_binary:
        raise ValueError('--diagnostic-cpp-binary requires --diagnostics')
    if args.saturation:
        result['saturation'] = analyze_saturation(args.saturation, result)
    if args.engineering:
        result['engineering'] = analyze_engineering(args.engineering, result)
    text = render_report(result, destination)
    _write_new(destination / 'REPORT.md', text)
    print('wrote', destination / 'REPORT.md')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError) as error:
        raise SystemExit(str(error))
