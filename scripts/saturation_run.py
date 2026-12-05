#!/usr/bin/env python3
"""Execute a separate matched load sweep; retain evidence, not capacity claims."""
import argparse
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import random
import sys
import time
from types import SimpleNamespace

import bench
import compare_run
import interop
import report

RATES = (200, 400)
DURATION_MS = 30000
SEED = 42
BASE = dict(sink_rate=4194304.0, producers=16, queue_items=16, buffer_bytes=262144,
            bulk_bytes=32768, critical_bytes=256, critical_fraction=.05,
            timeout_ms=5000, drain_timeout=30.0)


def make_job(index, impl, admission, policy, rate, duration_ms, prefix=''):
    case = f'steady-seed-{SEED}-{admission}-{policy}-1'
    return dict(index=index, impl=impl, scenario='steady', admission=admission, policy=policy,
                rate=rate, seed=SEED, repeat=1, duration_ms=duration_ms, status='pending',
                started_utc=None, finished_utc=None, started_monotonic_ns=None, finished_monotonic_ns=None,
                error=None, run_path=f'{prefix}{impl}/{rate}/{case}/run.json')


def plan(duration_ms=DURATION_MS):
    cases = [(a, p, rate) for a, p in interop.MODES for rate in RATES]
    random.Random(42).shuffle(cases)
    jobs = []
    for admission, policy, rate in cases:
        for impl in ('cpp', 'go'):
            jobs.append(make_job(len(jobs), impl, admission, policy, rate, duration_ms))
    return jobs


def summarize(rows, duration_ms):
    if duration_ms <= 0 or not rows:
        raise ValueError('empty workload or invalid duration')
    stats = report.summarize(rows, duration_ms)
    ids = [int(row['id']) for row in rows]
    if any(identity <= 0 for identity in ids) or len(ids) != len(set(ids)):
        raise ValueError('invalid or duplicate outcome ID')
    origin = min(int(row['intended_ns']) for row in rows)
    duration_ns = duration_ms * 1000000
    end = origin + duration_ns
    for row in rows:
        intended, terminal = int(row['intended_ns']), int(row['end_ns'])
        if not origin <= intended < end or terminal < intended:
            raise ValueError('invalid outcome timing')
    completed = [row for row in rows if row['status'] == 'completed']
    offer = [row for row in completed if int(row['end_ns']) <= end]
    after = [row for row in completed if int(row['end_ns']) > end]
    start = origin + duration_ns // 2
    bins = []
    for i in range(3):
        lower = start + (end-start)*i//3
        upper = start + (end-start)*(i+1)//3
        span = (upper-lower)/1e9
        subset = [row for row in completed if lower < int(row['end_ns']) <= upper]
        total_bytes = sum(int(row['bytes']) for row in subset)
        bins.append(dict(start_s=(lower-origin)/1e9, end_s=(upper-origin)/1e9,
                         completed=len(subset), bytes=total_bytes, messages_per_second=len(subset)/span,
                         megabytes_per_second=total_bytes/span/1_000_000))
    steady_count = sum(b['completed'] for b in bins)
    steady_bytes = sum(b['bytes'] for b in bins)
    steady_seconds = (end-start)/1e9
    return dict(generated=stats['generated'], completed=stats['completed'], producer_drop=stats['producer_drop'],
                failed_unknown=stats['failed_unknown'], completion_during_offer=len(offer),
                completed_after_offer=len(after), completion_offer_messages_per_second=len(offer)/(duration_ns/1e9),
                completion_offer_megabytes_per_second=sum(int(row['bytes']) for row in offer)/(duration_ns/1e9)/1_000_000,
                steady_seconds=steady_seconds, steady_completed=steady_count, steady_bytes=steady_bytes,
                steady_messages_per_second=steady_count/steady_seconds,
                steady_megabytes_per_second=steady_bytes/steady_seconds/1_000_000, bins=bins)


def assess(low, high):
    """Predeclared descriptive criterion; a single sweep is not a capacity proof."""
    output = dict(status='inconclusive', relative_difference_limit=.10,
                  backlog_threshold=max(10, math.ceil(high['generated']*.01)),
                  known_backlog_or_drops=high['producer_drop']+high['completed_after_offer'])
    if low['failed_unknown'] or high['failed_unknown'] or len(low['bins']) != 3 or len(high['bins']) != 3:
        return output
    def within(a, b):
        return a > 0 and math.isfinite(a) and math.isfinite(b) and abs(b-a)/a <= .10
    pairs = [(low['steady_messages_per_second'], high['steady_messages_per_second']),
             (low['steady_megabytes_per_second'], high['steady_megabytes_per_second'])]
    for a, b in zip(low['bins'], high['bins']):
        pairs.extend([(a['messages_per_second'], b['messages_per_second']),
                      (a['megabytes_per_second'], b['megabytes_per_second'])])
    if output['known_backlog_or_drops'] >= output['backlog_threshold'] and all(within(a, b) for a, b in pairs):
        output['status'] = 'observed_plateau_with_backlog'
    return output


def environment_eligible(environment):
    """A declaration and finite snapshots support, but do not attest, fairness."""
    try:
        quota, period = environment['cgroup_cpu_max'].split()
        memory = environment['cgroup_memory_max']
        image = environment['runner_image']
        return (int(quota) > 0 and int(period) > 0 and int(memory) > 0
                and isinstance(image, str) and image.startswith('sha256:') and len(image) == 71
                and all(c in '0123456789abcdef' for c in image[7:]))
    except (KeyError, ValueError, TypeError, AttributeError):
        return False


def cgroup_snapshot():
    return dict(cpu_max=compare_run.read_limit('/sys/fs/cgroup/cpu.max'),
                memory_max=compare_run.read_limit('/sys/fs/cgroup/memory.max'))


def hash_case(case):
    artifacts = {}
    for path in sorted(Path(case).rglob('*')):
        if path.is_symlink(): raise ValueError('symlink in trial evidence')
        if path.is_file(): artifacts[str(path.relative_to(case))] = interop.file_hash(path)
    return artifacts


def validate_usage(case, files, measurements, launcher, commands, launches):
    case = Path(case).resolve()
    pids = set()
    for role in ('producer', 'collector', 'sink'):
        entry = files.get(role)
        expected_relative = f'resources/{role}.json'
        if not isinstance(entry, dict) or entry.get('path') != expected_relative:
            raise ValueError('missing or incorrect resource sidecar path')
        path = case / expected_relative
        if path.is_symlink() or not path.resolve().is_relative_to(case) or interop.file_hash(path) != entry.get('sha256'):
            raise ValueError('invalid resource sidecar hash or path')
        expected_launch = [launcher['path'], str(path), '--', *commands[role]]
        if launches.get(role) != expected_launch:
            raise ValueError('resource launch command mismatch')
        data = json.loads(path.read_text())
        pid = data.get('child_pid')
        if type(pid) is not int or pid < 1 or pid in pids:
            raise ValueError('resource child PID missing or duplicated')
        pids.add(pid)
        if (data['schema_version'] != 1 or data['exec_errno'] != 0 or data['exit_code'] != 0
                or data['term_signal'] != 0 or data['wait_status'] != 0
                or data['cpu_seconds'] != measurements[f'{role}_cpu_seconds']
                or data['peak_rss_kib'] != measurements[f'{role}_peak_rss_kib']):
            raise ValueError('resource sidecar disagrees with measured values')


def validate_offered(rows, config):
    """Verify the full steady C++ seeded offered schedule, including drops."""
    ordered = sorted(rows, key=lambda row: int(row['id']))
    if not ordered: raise ValueError('empty offered workload')
    origin = int(ordered[0]['intended_ns'])
    offset = 0
    limit = int(config['duration_ms'])*1000000
    step = int(1e9/float(config['rate']))
    rng = interop.mt19937_64(int(config['seed']))
    threshold = int(float(config['critical_fraction'])*1000000)
    for index,row in enumerate(ordered,1):
        kind = 'critical' if next(rng)%1000000 < threshold else 'bulk'
        if (int(row['id']) != index or int(row['producer']) != (index-1)%int(config['producers'])
                or int(row['intended_ns'])-origin != offset or offset >= limit or row['class'] != kind
                or int(row['bytes']) != config['critical_bytes' if kind == 'critical' else 'bulk_bytes']):
            raise ValueError('offered workload does not match seed and schedule')
        offset += step
    if offset < limit: raise ValueError('offered workload stopped before scheduled window ended')


def collect_trial(case, job, expected_roles, launcher):
    case = Path(case)
    config = json.loads((case/'run.json').read_text())
    impl = job['impl']
    if (config.get('impl') != impl or config.get('role_binaries') != expected_roles
            or config.get('exact_resources') is not True or config.get('go_metrics') is not True
            or config.get('events') is not False):
        raise ValueError('trial role or resource configuration mismatch')
    for key in ('scenario','admission','policy','rate','seed','repeat','duration_ms'):
        if config.get(key) != job[key]: raise ValueError('trial workload metadata mismatch: '+key)
    for key,value in BASE.items():
        if config.get(key) != value: raise ValueError('trial common configuration mismatch: '+key)
    commands=config.get('commands',{})
    for role in ('producer','collector','sink'):
        if commands.get(role,[])[:2] != [expected_roles[role]['path'],role]:
            raise ValueError('trial command role identity mismatch')
    interop.validate_commands(config,case)
    measurements = config.get('measurements', {})
    if measurements.get('resource_method') != 'tiny_launcher_wait4_v1' or measurements.get('resource_launcher') != launcher:
        raise ValueError('trial resource launcher mismatch')
    compare_run.validate_resources(measurements)
    validate_usage(case, measurements.get('resource_files', {}), measurements, launcher,
                   commands, config.get('launch_commands', {}))
    if impl == 'go':
        sidecars = compare_run.validate_gc(case/'gc')
        expected = {role: str(Path(info['path']).relative_to(case.resolve())) for role, info in sidecars.items()}
        if measurements.get('go_gc_files') != expected: raise ValueError('missing or mismatched GC sidecars')
    with (case/'outcomes.csv').open(newline='') as stream:
        rows = list(csv.DictReader(stream))
    result = summarize(rows, job['duration_ms'])
    validate_offered(rows, config)
    summary = config.get('producer_summary', {})
    for key in ('generated','completed','producer_drop','failed_unknown'):
        if summary.get(key) != result[key]: raise ValueError('outcome ledger disagrees with producer summary')
    counters = measurements.get('collector_final_counters', {})
    metrics = {}
    for line in (case/'collector.prom').read_text().splitlines():
        key, value = line.split()
        if key in metrics: raise ValueError('duplicate collector metric')
        metrics[key] = int(value)
    if metrics != counters: raise ValueError('collector metrics disagree with metadata')
    if result['failed_unknown'] == 0:
        for key,value in (('prento_reserved_bytes',0),('prento_waiting_announcements',0),('prento_ready_batches',0),
                          ('prento_admitted_total',result['completed']),('prento_completed_total',result['completed']),
                          ('prento_failed_total',0)):
            if counters.get(key) != value: raise ValueError('collector counters disagree with completed outcomes: '+key)
    if not 0 <= counters.get('prento_reserved_peak_bytes',-1) <= BASE['buffer_bytes']:
        raise ValueError('collector peak reservation exceeds configured budget')
    return result, hash_case(case)


def run_sweep(destination, cpp_binary, go_binary, usage_binary, warmup_ms=1000, smoke_duration_ms=None):
    if warmup_ms < 1 or (smoke_duration_ms is not None and not 1 <= smoke_duration_ms < DURATION_MS):
        raise ValueError('invalid warmup or smoke duration')
    duration_ms = DURATION_MS if smoke_duration_ms is None else smoke_duration_ms
    roles = {impl: bench.role_binaries(impl, cpp_binary, go_binary) for impl in ('cpp','go')}
    if roles['cpp']['producer']['sha256'] == roles['go']['producer']['sha256']:
        raise ValueError('sweep requires distinct binaries')
    launcher_path = Path(usage_binary).resolve(strict=True)
    if not launcher_path.is_file() or not os.access(launcher_path, os.X_OK): raise ValueError('usage launcher is not executable')
    launcher = dict(path=str(launcher_path), sha256=interop.file_hash(launcher_path))
    dest = Path(destination).resolve()
    dest.mkdir(parents=True, exist_ok=False)
    memory = compare_run.read_limit('/sys/fs/cgroup/memory.max')
    gomemlimit = os.environ.get('GOMEMLIMIT') or (str(int(memory)*9//10) if memory.isdigit() else None)
    environment = dict(platform=platform.platform(), python=sys.version, cpu_model=compare_run.cpu_model(),
                       cpu_count=os.cpu_count(), cgroup_cpu_max=compare_run.read_limit('/sys/fs/cgroup/cpu.max'),
                       cgroup_memory_max=memory, gomemlimit=gomemlimit, gomaxprocs=os.environ.get('GOMAXPROCS'),
                       gogc=os.environ.get('GOGC'), runner_image=os.environ.get('PRENTO_RUNNER_IMAGE'),
                       runner_image_source='caller-declared PRENTO_RUNNER_IMAGE', argv=list(sys.argv))
    warmup = [make_job(i, impl, 'push', 'fifo', 100, warmup_ms, 'warmup/') for i, impl in enumerate(('cpp','go'))]
    manifest = dict(schema_version=1, kind='saturation_sweep' if smoke_duration_ms is None else 'saturation_smoke',
                    status='running', validation='pending', started_utc=compare_run.now_utc(), finished_utc=None,
                    config=dict(BASE, scenario='steady', duration_ms=duration_ms, rates=list(RATES), seed=SEED,
                                repeats=1, warmup_ms=warmup_ms),
                    criterion=dict(relative_difference_limit=.10, backlog_fraction=.01, backlog_minimum=10,
                                   window='final_half_of_offer_in_three_equal_bins',
                                   note='Descriptive one-run criterion; not a universal capacity or bottleneck claim.'),
                    environment=environment, role_binaries=roles, resource_launcher=launcher,
                    instrumentation={'go_gc_sidecars':True,'resource_method':'tiny_launcher_wait4_v1',
                                     'note':'Go-only runtime sampling adds overhead; histogram and MemStats samples are sequential.'},
                    warmup=dict(jobs=warmup), jobs=plan(duration_ms), assessments=[])

    def persist():
        tmp=dest/'.saturation.json.tmp'
        tmp.write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
        os.replace(tmp,dest/'saturation.json')

    persist()
    def execute(job):
        job['status']='running';job['started_utc']=compare_run.now_utc();job['started_monotonic_ns']=time.monotonic_ns()
        job['cgroup_before']=cgroup_snapshot();persist()
        run_path=dest/job['run_path']
        try:
            if interop.file_hash(launcher_path) != launcher['sha256']: raise ValueError('resource launcher changed')
            folder=run_path.parent.parent;folder.mkdir(parents=True,exist_ok=True)
            cfg=SimpleNamespace(**BASE, rate=job['rate'], duration_ms=job['duration_ms'], impl=job['impl'],
                                role_binaries=roles[job['impl']], binary_sha256=roles[job['impl']]['producer']['sha256'],
                                usage_binary=str(launcher_path), output=str(folder), seeds=str(SEED), seed=SEED,
                                repeats=1, skip_report=True, exact_resources=True, go_metrics=True, events=False)
            with compare_run.trial_environment({'GOMEMLIMIT':gomemlimit,'PRENTO_PROFILE_DIR':None}):
                bench.run(cfg,job['scenario'],job['admission'],job['policy'],job['seed'],job['repeat'],folder)
            if interop.file_hash(launcher_path) != launcher['sha256']: raise ValueError('resource launcher changed during trial')
            job['result'],job['artifacts']=collect_trial(run_path.parent,job,roles[job['impl']],launcher)
            job['status']='completed'
        except Exception as error:
            job['status']='failed';job['error']=f'{type(error).__name__}: {error}'
            if run_path.parent.is_dir():
                try: job['partial_artifacts']=hash_case(run_path.parent)
                except (OSError,ValueError) as artifact_error: job['partial_artifacts_error']=str(artifact_error)
            raise
        finally:
            job['cgroup_after']=cgroup_snapshot()
            job['finished_utc']=compare_run.now_utc();job['finished_monotonic_ns']=time.monotonic_ns();persist()

    try:
        for job in warmup:execute(job)
        for job in manifest['jobs']:execute(job)
        initial = dict(cpu_max=environment['cgroup_cpu_max'], memory_max=environment['cgroup_memory_max'])
        limits_match = all(job['cgroup_before'] == initial and job['cgroup_after'] == initial
                           for job in warmup + manifest['jobs'])
        eligible = environment_eligible(environment) and limits_match
        for impl in ('cpp','go'):
            for admission,policy in interop.MODES:
                matching = {job['rate']:job['result'] for job in manifest['jobs']
                            if job['impl']==impl and job['admission']==admission and job['policy']==policy}
                conclusion = assess(matching[200],matching[400])
                conclusion['environment_eligible'] = eligible
                if smoke_duration_ms is not None or not eligible: conclusion['status']='inconclusive'
                manifest['assessments'].append(dict(impl=impl,admission=admission,policy=policy,**conclusion))
        manifest['status']='execution_completed'
    except Exception as error:
        manifest['status']='failed';manifest['error']=f'{type(error).__name__}: {error}';raise
    finally:
        manifest['finished_utc']=compare_run.now_utc();persist()
    return manifest


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cpp-binary',required=True);parser.add_argument('--go-binary',required=True)
    parser.add_argument('--usage-binary',required=True);parser.add_argument('--output',required=True)
    parser.add_argument('--warmup-ms',type=int,default=1000)
    parser.add_argument('--smoke-duration-ms',type=int,help='Short diagnostic only; never declares saturation')
    args=parser.parse_args()
    result=run_sweep(args.output,args.cpp_binary,args.go_binary,args.usage_binary,args.warmup_ms,args.smoke_duration_ms)
    print(f"executed {len(result['jobs'])} trials; independent validation remains pending")


if __name__=='__main__':
    try:main()
    except (ValueError,OSError,KeyError,RuntimeError) as error:raise SystemExit(str(error))
