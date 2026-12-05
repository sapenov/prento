#!/usr/bin/env python3
"""Execute fresh, alternating C++/Go trials and retain raw evidence."""
import argparse
from contextlib import contextmanager
import csv
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import platform
import sys
import time
from types import SimpleNamespace

import bench
import interop

SCENARIOS = ('steady', 'burst', 'slow', 'outage')
BASE = dict(rate=100.0, sink_rate=4194304.0, producers=16, queue_items=16,
            buffer_bytes=262144, bulk_bytes=32768, critical_bytes=256,
            critical_fraction=.05, timeout_ms=5000, drain_timeout=30.0)


def tail_duration(scenario, seed, rate=100.0, fraction=.05, minimum=2000):
    """Conservatively select duration, then verify the deterministic schedule."""
    if scenario not in ('burst', 'slow') or not 0 < fraction <= 1 or not 0 < rate <= 1000000 or minimum < 1000:
        raise ValueError('invalid tail scenario, workload or target')
    threshold = int(fraction * 1000000)
    if threshold == 0:
        raise ValueError('tail critical threshold is zero')
    rng = interop.mt19937_64(seed)
    messages = critical = 0
    # Baseline rate bounds the number of messages in the allowed one-hour run.
    maximum = int(rate * 3600) + 1
    while critical < minimum and messages < maximum:
        critical += next(rng) % 1000000 < threshold
        messages += 1
    if critical < minimum:
        raise ValueError('tail target cannot be scheduled within one hour')
    duration = math.ceil(messages * 1000 / rate)
    if duration > 3600000:
        raise ValueError('tail duration exceeds producer maximum')
    offset = critical = 0
    rng = interop.mt19937_64(seed)
    while offset < duration * 1000000:
        critical += next(rng) % 1000000 < threshold
        multiplier = 3 if scenario == 'burst' and offset / 1e6 >= duration * .3 and offset / 1e6 < duration * .5 else 1
        offset += int(1e9 / (rate * multiplier))
    if critical < minimum:
        raise ValueError('tail schedule does not meet target')
    return duration, critical


def make_job(index, impl, scenario, admission, policy, seed, repeat, duration, prefix):
    case = f'{scenario}-seed-{seed}-{admission}-{policy}-{repeat}'
    return dict(index=index, impl=impl, scenario=scenario, admission=admission, policy=policy,
                seed=seed, repeat=repeat, duration_ms=duration, status='pending',
                started_utc=None, finished_utc=None, started_monotonic_ns=None, finished_monotonic_ns=None, error=None,
                run_path=f'{prefix}{impl}/{case}/run.json',
                metrics_path=f'{prefix}{impl}/{case}/gc')


def plan(profile, duration_ms):
    if profile not in ('quick', 'full') or duration_ms < 1:
        raise ValueError('invalid profile or duration')
    if profile == 'full' and duration_ms < 5000:
        raise ValueError('full profile requires at least 5000 ms original scenarios')
    seeds, repeats = ([42], 1) if profile == 'quick' else ([7, 42, 2026], 3)
    work = bench.implementation_work_items(SCENARIOS, seeds, repeats, 42, ('cpp', 'go'))
    jobs = [make_job(i, impl, scenario, admission, policy, seed, repeat, duration_ms, '')
            for i, (scenario, admission, policy, seed, repeat, impl) in enumerate(work)]
    tails = []
    if profile == 'full':
        for scenario in ('burst', 'slow'):
            duration, predicted = tail_duration(scenario, 42)
            for admission, policy in interop.MODES:
                for impl in ('cpp', 'go'):
                    job = make_job(len(tails), impl, scenario, admission, policy, 42, 1, duration, 'tail/')
                    job['predicted_critical'] = predicted
                    job['minimum_completed_critical'] = 1000
                    tails.append(job)
    return dict(seeds=seeds, repeats=repeats, jobs=jobs, tail_jobs=tails)


def verify_tail(path, minimum):
    with Path(path).open(newline='') as stream:
        rows = list(csv.DictReader(stream))
    seen = set()
    for row in rows:
        identity = int(row['id'])
        if identity <= 0 or identity in seen or row['class'] not in ('critical', 'bulk') or row['status'] not in ('completed', 'failed_unknown', 'producer_drop'):
            raise ValueError('invalid or duplicate tail outcome')
        seen.add(identity)
    count = sum(row['class'] == 'critical' and row['status'] == 'completed' for row in rows)
    if count < minimum:
        raise ValueError(f'tail has {count} completed critical messages; requires {minimum}')
    return count


def validate_gc(directory):
    """Require intact per-process GC sidecars; never treat missing data as zero."""
    files = list(Path(directory).glob('*-gc.json'))
    if len(files) != 3:
        raise ValueError('expected three Go GC sidecar files')
    found = {}
    for path in files:
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
            role, pid = data['role'], data['pid']
            if (data['schema_version'] != 1 or role not in ('producer', 'collector', 'sink')
                    or role in found or type(pid) is not int or pid < 1
                    or path.name != f'{role}-{pid}-gc.json' or not data['runtime_version']):
                raise ValueError('identity')
            started = datetime.fromisoformat(data['started_at_utc'].replace('Z', '+00:00'))
            ended = datetime.fromisoformat(data['ended_at_utc'].replace('Z', '+00:00'))
            if started.tzinfo is None or ended.tzinfo is None or ended < started:
                raise ValueError('timestamps')
            h = data['gc_pause_histogram']
            boundaries = [float(x) for x in h['buckets_seconds']]
            start, end, delta = h['counts_start'], h['counts_end'], h['counts_delta']
            if (h['metric'] != '/sched/pauses/total/gc:seconds' or not start
                    or len(boundaries) != len(start) + 1 or len(start) != len(end) or len(start) != len(delta)
                    or any(math.isnan(x) for x in boundaries)
                    or any(a >= b for a, b in zip(boundaries, boundaries[1:]))):
                raise ValueError('histogram')
            for a, b, d in zip(start, end, delta):
                if any(type(x) is not int or x < 0 for x in (a, b, d)) or b < a or d != b-a:
                    raise ValueError('histogram delta')
            s = data['memstats_pause_total_ns']
            if (any(type(s[k]) is not int or s[k] < 0 for k in ('start', 'end', 'delta'))
                    or s['end'] < s['start'] or s['delta'] != s['end'] - s['start']):
                raise ValueError('pause total')
            found[role] = {'path': str(path.resolve()), 'sha256': interop.file_hash(path)}
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            raise ValueError(f'invalid Go GC sidecar {path.name}: {error}') from error
    if set(found) != {'producer', 'collector', 'sink'}:
        raise ValueError('missing Go GC sidecar role')
    return found


def validate_resources(measurements):
    result = {}
    for role in ('producer', 'collector', 'sink'):
        for unit in ('cpu_seconds', 'peak_rss_kib'):
            key = f'{role}_{unit}'
            value = measurements.get(key)
            if (type(value) not in (int, float) or not math.isfinite(value) or value < 0
                    or (unit == 'peak_rss_kib' and value == 0)):
                raise ValueError(f'missing or invalid exact resource measurement: {key}')
            result[key] = value
    return result


def now_utc():
    return datetime.now(timezone.utc).isoformat()

def hash_artifacts(root, case):
    root, case = Path(root).resolve(), Path(case).resolve()
    try:
        case.relative_to(root)
    except ValueError as error:
        raise ValueError('trial directory escapes comparison output') from error
    result = {}
    for name in ('run.json', 'outcomes.csv', 'collector.prom'):
        path = case / name
        if not path.is_file():
            raise ValueError('missing finalized trial artifact: ' + name)
        result[name] = {'path': str(path.relative_to(root)), 'sha256': interop.file_hash(path)}
    return result


def read_limit(path):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return 'unavailable'


def cpu_model():
    try:
        for line in Path('/proc/cpuinfo').read_text().splitlines():
            if line.startswith('model name'):
                return line.split(':', 1)[1].strip()
    except OSError:
        pass
    return 'unavailable'


@contextmanager
def trial_environment(values):
    previous = {key: os.environ.get(key) for key in values}
    try:
        for key, value in values.items():
            if value is None: os.environ.pop(key, None)
            else: os.environ[key] = value
        yield
    finally:
        for key, value in previous.items():
            if value is None: os.environ.pop(key, None)
            else: os.environ[key] = value


def run_comparison(destination, profile, duration_ms, cpp_binary, go_binary, warmup_ms=1000, usage_binary=None):
    schedule = plan(profile, duration_ms)
    if profile == 'full':
        tails = schedule['tail_jobs']
        expected = {(scenario, admission, policy, impl) for scenario in ('burst', 'slow')
                    for admission, policy in interop.MODES for impl in ('cpp', 'go')}
        actual = {(job['scenario'], job['admission'], job['policy'], job['impl']) for job in tails}
        if (len(tails) != len(expected) or actual != expected
                or any(job['seed'] != 42 or job['repeat'] != 1 or job['minimum_completed_critical'] < 1000
                       or job['predicted_critical'] < 2000 for job in tails)):
            raise ValueError('full comparison requires the complete tail plan')
    if warmup_ms < 1:
        raise ValueError('warmup must have positive duration')
    roles = {impl: bench.role_binaries(impl, cpp_binary, go_binary) for impl in ('cpp', 'go')}
    if roles['cpp']['producer']['sha256'] == roles['go']['producer']['sha256']:
        raise ValueError('comparison requires distinct C++ and Go binaries')
    launcher = Path(usage_binary or (bench.ROOT / 'build/prento-usage')).resolve(strict=True)
    if not launcher.is_file():
        raise ValueError('resource launcher is not a file')
    launcher_info = {'path': str(launcher), 'sha256': interop.file_hash(launcher)}
    dest = Path(destination).resolve()
    dest.mkdir(parents=True, exist_ok=False)
    memory_max = read_limit('/sys/fs/cgroup/memory.max')
    gomemlimit = os.environ.get('GOMEMLIMIT')
    if not gomemlimit and memory_max.isdigit():
        gomemlimit = str(int(memory_max) * 9 // 10)
    environment = dict(platform=platform.platform(), python=sys.version, cpu_model=cpu_model(), cpu_count=os.cpu_count(),
                       cgroup_cpu_max=read_limit('/sys/fs/cgroup/cpu.max'), cgroup_memory_max=memory_max,
                       gomemlimit=gomemlimit, argv=list(sys.argv),
                       gomaxprocs=os.environ.get('GOMAXPROCS'), gogc=os.environ.get('GOGC'),
                       runner_image=os.environ.get('PRENTO_RUNNER_IMAGE'),
                       runner_image_source='caller-declared PRENTO_RUNNER_IMAGE')
    warmup = [make_job(i, impl, 'steady', 'push', 'fifo', 42, 1, warmup_ms, 'warmup/')
              for i, impl in enumerate(('cpp', 'go'))]
    manifest = dict(schema_version=1, status='running', validation='pending', profile=profile,
                    started_utc=now_utc(), finished_utc=None, seeds=schedule['seeds'], repeats=schedule['repeats'],
                    config=dict(BASE, duration_ms=duration_ms), environment=environment, role_binaries=roles,
                    instrumentation={'exact_resources': True, 'go_gc_sidecars': True,
                                     'resource_method': 'tiny_launcher_wait4_v1', 'resource_launcher': launcher_info,
                                     'note': 'Go-only runtime sampling adds overhead; histogram and MemStats samples are sequential.'},
                    warmup=dict(duration_ms=warmup_ms, jobs=warmup), jobs=schedule['jobs'],
                    tail=dict(status='pending' if schedule['tail_jobs'] else 'not_requested', jobs=schedule['tail_jobs']))

    def persist():
        tmp = dest / '.comparison.json.tmp'
        tmp.write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
        os.replace(tmp, dest / 'comparison.json')

    for prefix in ('', 'warmup/', 'tail/' if schedule['tail_jobs'] else None):
        if prefix is None: continue
        for impl in ('cpp', 'go'):
            folder = dest / prefix / impl
            folder.mkdir(parents=True)
            (folder / 'environment.json').write_text(json.dumps(dict(environment, impl=impl, role_binaries=roles[impl],
                                                                      binary_sha256=roles[impl]['producer']['sha256']), indent=2) + '\n')
    persist()

    def execute(job):
        job['status'] = 'running'
        job['started_utc'] = now_utc()
        job['started_monotonic_ns'] = time.monotonic_ns()
        persist()
        try:
            run_path = dest / job['run_path']
            folder = run_path.parent.parent
            metrics = dest / job['metrics_path']
            cfg = SimpleNamespace(**BASE, duration_ms=job['duration_ms'], impl=job['impl'],
                                  role_binaries=roles[job['impl']], binary_sha256=roles[job['impl']]['producer']['sha256'],
                                  output=str(folder), seeds=','.join(map(str, schedule['seeds'])),
                                  seed=42, repeats=schedule['repeats'], skip_report=True, exact_resources=True, go_metrics=True,
                                  usage_binary=str(launcher))
            with trial_environment({'GOMEMLIMIT': gomemlimit, 'PRENTO_PROFILE_DIR': None}):
                bench.run(cfg, job['scenario'], job['admission'], job['policy'], job['seed'], job['repeat'], folder)
            job['artifacts'] = hash_artifacts(dest, run_path.parent)
            config = json.loads(run_path.read_text())
            measured = config.get('measurements', {})
            if measured.get('resource_method') != 'tiny_launcher_wait4_v1' or measured.get('resource_launcher') != launcher_info:
                raise ValueError('resource launcher identity or method mismatch')
            job['producer_summary'] = config['producer_summary']
            job['resources'] = validate_resources(config.get('measurements', {}))
            if job['impl'] == 'go':
                sidecars = validate_gc(metrics)
                job['gc_sidecars'] = {role: dict(info, path=str(Path(info['path']).relative_to(dest)))
                                      for role, info in sidecars.items()}
                expected_files = {role: str(Path(info['path']).relative_to(run_path.parent))
                                  for role, info in sidecars.items()}
                if config.get('measurements', {}).get('go_gc_files') != expected_files:
                    raise ValueError('recorded Go GC sidecar paths disagree with files')
            if 'minimum_completed_critical' in job:
                job['completed_critical'] = verify_tail(run_path.parent / 'outcomes.csv', job['minimum_completed_critical'])
            job['status'] = 'completed'
        except Exception as error:
            job['status'] = 'failed'
            job['error'] = f'{type(error).__name__}: {error}'
            raise
        finally:
            job['finished_utc'] = now_utc()
            job['finished_monotonic_ns'] = time.monotonic_ns()
            persist()

    try:
        for job in warmup: execute(job)
        for job in manifest['jobs']: execute(job)
        for job in manifest['tail']['jobs']: execute(job)
        if manifest['tail']['jobs']:
            manifest['tail']['status'] = 'execution_completed'
        manifest['status'] = 'execution_completed'
    except Exception as error:
        manifest['status'] = 'failed'
        if any(job['status'] == 'failed' for job in manifest['tail']['jobs']):
            manifest['tail']['status'] = 'failed'
        manifest['error'] = f'{type(error).__name__}: {error}'
        raise
    finally:
        manifest['finished_utc'] = now_utc()
        persist()
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile', choices=('quick', 'full'), default='quick')
    parser.add_argument('--duration-ms', type=int, default=5000)
    parser.add_argument('--warmup-ms', type=int, default=1000)
    parser.add_argument('--cpp-binary', required=True)
    parser.add_argument('--go-binary', required=True)
    parser.add_argument('--usage-binary', default=str(bench.ROOT / 'build/prento-usage'))
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    result = run_comparison(args.output, args.profile, args.duration_ms, args.cpp_binary, args.go_binary, args.warmup_ms, args.usage_binary)
    print(f"executed {len(result['jobs'])} matched original trials; validation remains pending")


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, KeyError, RuntimeError) as error:
        raise SystemExit(str(error))
