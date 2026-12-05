#!/usr/bin/env python3
"""Run or validate the full four-stack Prento interoperability matrix."""
import argparse
import csv
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import subprocess
import sys

import report

ROOT = Path(__file__).resolve().parents[1]
IMPLEMENTATIONS = ('cpp', 'go', 'cpp-go', 'go-cpp')
SCENARIOS = ('steady', 'burst', 'slow', 'outage')
MODES = tuple((a, p) for a in ('push', 'credit') for p in ('fifo', 'priority'))
COMMON = ('duration_ms', 'rate', 'sink_rate', 'producers', 'queue_items', 'buffer_bytes',
          'bulk_bytes', 'critical_bytes', 'critical_fraction', 'timeout_ms')


def mt19937_64(seed):
    """C++ std::mt19937_64 engine; validated against the independent C++ fixture."""
    mask = (1 << 64) - 1
    state = [seed]
    for i in range(1, 312):
        previous = state[-1]
        state.append((6364136223846793005 * (previous ^ (previous >> 62)) + i) & mask)
    while True:
        for i in range(312):
            x = (state[i] & 0xffffffff80000000) | (state[(i + 1) % 312] & 0x7fffffff)
            state[i] = state[(i + 156) % 312] ^ (x >> 1) ^ (0xb5026f5aa96619e9 if x & 1 else 0)
        for value in state:
            value ^= (value >> 29) & 0x5555555555555555
            value ^= (value << 17) & 0x71d67fffeda60000
            value ^= (value << 37) & 0xfff7eee000000000
            value ^= value >> 43
            yield value & mask


def role_implementations(impl):
    if impl == 'cpp':
        return {'producer': 'cpp', 'collector': 'cpp', 'sink': 'cpp'}
    if impl == 'go':
        return {'producer': 'go', 'collector': 'go', 'sink': 'go'}
    if impl in ('cpp-go', 'go-cpp'):
        producer, collector = impl.split('-')
        return {'producer': producer, 'collector': collector, 'sink': 'cpp'}
    raise ValueError('invalid implementation: ' + str(impl))


def file_hash(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def validate_roles(config, impl, binaries, digests, environment):
    if config.get('impl') != impl or environment.get('impl') != impl:
        raise ValueError('implementation metadata mismatch')
    argv = environment.get('argv', [])
    if argv.count('--output') != 1 or argv.index('--output') + 1 >= len(argv) or argv[argv.index('--output') + 1] != config.get('output'):
        raise ValueError('recorded output root differs from environment command')
    roles = config.get('role_binaries')
    if not isinstance(roles, dict) or set(roles) != {'producer', 'collector', 'sink'} or roles != environment.get('role_binaries'):
        raise ValueError('missing or inconsistent role identity metadata')
    commands = config.get('commands', {})
    for role, kind in role_implementations(impl).items():
        info = roles[role]
        if (not isinstance(info, dict) or info.get('implementation') != kind
                or info.get('sha256') != digests[kind]
                or not isinstance(info.get('path'), str)
                or not (PurePosixPath(info['path']).is_absolute() or PureWindowsPath(info['path']).is_absolute())):
            raise ValueError('role identity or hash mismatch: ' + role)
        command = commands.get(role)
        if (not isinstance(command, list) or len(command) < 2
                or command[0] != info['path'] or command[1] != role):
            raise ValueError('role command identity mismatch: ' + role)


def validate_commands(config, case):
    flags = {}
    for role, command in config['commands'].items():
        args = command[2:]
        if len(args) % 2 or any(not args[i].startswith('--') for i in range(0, len(args), 2)):
            raise ValueError('invalid recorded command arguments: ' + role)
        pairs = [(args[i][2:], args[i + 1]) for i in range(0, len(args), 2)]
        flags[role] = dict(pairs)
        if len(flags[role]) != len(pairs):
            raise ValueError('duplicate recorded command option: ' + role)
    sink, collector, producer = (flags[r] for r in ('sink', 'collector', 'producer'))
    sink_port, collector_port, metrics_port = (int(sink['port']), int(collector['port']), int(collector['metrics-port']))
    if any(port < 1 or port > 65535 for port in (sink_port, collector_port, metrics_port)) or len({sink_port, collector_port, metrics_port}) != 3:
        raise ValueError('invalid recorded command ports')
    expected = {
        'sink': {'port': str(sink_port), 'bytes-per-sec': str(config['sink_rate'])},
        'collector': {'port': str(collector_port), 'metrics-port': str(metrics_port),
                      'sink': f'127.0.0.1:{sink_port}', 'admission': config['admission'], 'policy': config['policy'],
                      'buffer-bytes': str(config['buffer_bytes']),
                      'max-batch-bytes': str(max(config['bulk_bytes'], config['critical_bytes'])),
                      'timeout-ms': str(config['timeout_ms'])},
        'producer': {'target': f'127.0.0.1:{collector_port}', 'admission': config['admission'],
                     'duration-ms': str(config['duration_ms']), 'rate': str(config['rate']),
                     'producers': str(config['producers']), 'bulk-bytes': str(config['bulk_bytes']),
                     'critical-bytes': str(config['critical_bytes']), 'critical-fraction': str(config['critical_fraction']),
                     'queue-items': str(config['queue_items']), 'timeout-ms': str(config['timeout_ms']),
                     'seed': str(config['seed']), 'output': str(case / 'outcomes.csv')},
    }
    if config['scenario'] == 'burst':
        expected['producer']['burst-factor'] = '3'
    if config['scenario'] == 'slow':
        expected['sink'].update({'slow-start-ms': str(config['duration_ms'] * .3),
                                 'slow-ms': str(config['duration_ms'] * .3), 'slow-factor': '10'})
    if config['scenario'] == 'outage':
        expected['sink'].update({'outage-start-ms': str(config['duration_ms'] * .3),
                                 'outage-ms': str(config['duration_ms'] * .3)})
    numeric = {'bytes-per-sec', 'rate', 'critical-fraction', 'slow-start-ms', 'slow-ms', 'slow-factor', 'outage-start-ms', 'outage-ms'}
    for role in expected:
        if set(flags[role]) != set(expected[role]):
            raise ValueError('command options disagree with configuration: ' + role)
        for key, value in expected[role].items():
            actual = flags[role][key]
            if key == 'output':
                path_type = PureWindowsPath if ('\\' in config['output'] or PureWindowsPath(config['output']).drive) else PurePosixPath
                root = path_type(config['output'])
                matches = root.is_absolute() and path_type(actual) == root / case.name / 'outcomes.csv'
            elif key in numeric:
                matches = float(actual) == float(value)
            else:
                matches = actual == value
            if not matches:
                raise ValueError('command disagrees with configuration: ' + role + ' --' + key)


def validate_workload(rows, config, case):
    if not rows:
        raise ValueError('empty outcomes ledger')
    seen = set()
    for row in rows:
        identity = int(row['id'])
        if identity <= 0 or identity in seen:
            raise ValueError('duplicate or invalid message ID')
        seen.add(identity)
    result = report.summarize(rows, config['duration_ms'])
    fraction = float(config['critical_fraction'])
    if (fraction == 0 and any(row['class'] == 'critical' for row in rows)) or (fraction == 1 and any(row['class'] != 'critical' for row in rows)):
        raise ValueError('workload class contradicts critical fraction')
    if any(row['status'] != 'completed' for row in rows):
        raise ValueError('non-completed outcome in ledger')
    expected = {'generated': len(rows), 'completed': len(rows), 'producer_drop': 0, 'failed_unknown': 0}
    summary = config.get('producer_summary')
    if not isinstance(summary, dict) or any(summary.get(k) != v for k, v in expected.items()):
        raise ValueError('producer summary does not match completed ledger')
    counters = config.get('measurements', {}).get('collector_final_counters', {})
    metrics = {}
    for line in (case / 'collector.prom').read_text().splitlines():
        parts = line.split()
        if len(parts) != 2 or parts[0] in metrics:
            raise ValueError('invalid or duplicate collector metrics')
        metrics[parts[0]] = int(parts[1])
    if metrics != counters:
        raise ValueError('raw collector metrics disagree with recorded counters')
    for key, value in (('prento_reserved_bytes', 0), ('prento_admitted_total', len(rows)),
                       ('prento_completed_total', len(rows)), ('prento_failed_total', 0),
                       ('prento_waiting_announcements', 0), ('prento_ready_batches', 0),
                       ('prento_admitted_bytes_total', sum(int(row['bytes']) for row in rows)),
                       ('prento_buffer_limit_bytes', config['buffer_bytes'])):
        if counters.get(key) != value:
            raise ValueError('collector counters disagree with completed outcomes: ' + key)
    if not 0 <= counters.get('prento_reserved_peak_bytes', -1) <= config['buffer_bytes']:
        raise ValueError('collector peak reservation exceeds buffer budget')
    ordered = sorted(rows, key=lambda row: int(row['id']))
    origin = int(ordered[0]['intended_ns'])
    duration = int(config['duration_ms']) * 1000000
    rate = float(config['rate'])
    if (not 0 < duration <= 3600000 * 1000000 or not math.isfinite(rate) or not 0 < rate <= 1000000
            or not 1 <= int(config['producers']) <= 256 or not 1 <= int(config['queue_items']) <= 100000
            or not 1 <= int(config['timeout_ms']) <= 60000 or not 1 <= int(config['buffer_bytes']) <= 1073741824
            or not 1 <= int(config['critical_bytes']) <= 16777216 or not 1 <= int(config['bulk_bytes']) <= 16777216
            or max(config['critical_bytes'], config['bulk_bytes']) > config['buffer_bytes']
            or not math.isfinite(float(config['sink_rate'])) or float(config['sink_rate']) <= 0
            or not math.isfinite(float(config['critical_fraction'])) or not 0 <= float(config['critical_fraction']) <= 1):
        raise ValueError('invalid workload configuration')
    offset = 0
    generator = mt19937_64(config['seed'])
    threshold = int(float(config['critical_fraction']) * 1000000)
    for index, row in enumerate(ordered, 1):
        if (int(row['id']) != index or int(row['producer']) != (index - 1) % int(config['producers'])
                or int(row['intended_ns']) - origin != offset or offset >= duration):
            raise ValueError('workload IDs, producer assignment or intended schedule mismatch')
        kind = row['class']
        expected_class = 'critical' if next(generator) % 1000000 < threshold else 'bulk'
        if kind != expected_class:
            raise ValueError('workload class does not match seed and critical fraction')
        if int(row['bytes']) != int(config['critical_bytes' if kind == 'critical' else 'bulk_bytes']):
            raise ValueError('workload class size mismatch')
        multiplier = 3 if config['scenario'] == 'burst' and offset / 1e6 >= config['duration_ms'] * .3 and offset / 1e6 < config['duration_ms'] * .5 else 1
        step = int(1e9 / (rate * multiplier))
        if step <= 0:
            raise ValueError('invalid workload schedule step')
        offset += step
    if offset < duration:
        raise ValueError('workload ledger ended before the offered schedule')
    return result, report.signature(rows)


def validate(root, cpp_binary, go_binary, seeds=(42,), repeats=1, require_both_classes=True):
    root = Path(root).resolve()
    binaries = {'cpp': Path(cpp_binary).resolve(strict=True), 'go': Path(go_binary).resolve(strict=True)}
    digests = {name: file_hash(path) for name, path in binaries.items()}
    if digests['cpp'] == digests['go']:
        raise ValueError('C++ and Go binary hashes must differ to establish role identity')
    seeds = tuple(seeds)
    if not seeds or len(set(seeds)) != len(seeds) or any(s < 0 or s >= 2**64 for s in seeds) or repeats < 1:
        raise ValueError('invalid seed or repeat configuration')
    expected = {(s, a, p, seed, repeat) for s in SCENARIOS for a, p in MODES
                for seed in seeds for repeat in range(1, repeats + 1)}
    inputs, configs, details = {}, {}, []
    for impl in IMPLEMENTATIONS:
        folder = root / impl
        try:
            environment = json.loads((folder / 'environment.json').read_text())
        except (OSError, ValueError) as exc:
            raise ValueError('missing or invalid environment metadata for ' + impl) from exc
        seen = set()
        for child in folder.iterdir():
            if child.is_dir() and not (child / 'run.json').is_file():
                raise ValueError('incomplete trial directory: ' + child.name)
        for path in sorted(folder.glob('*/run.json')):
            config = json.loads(path.read_text())
            key = (config['scenario'], config['admission'], config['policy'], config['seed'], config['repeat'])
            if key in seen:
                raise ValueError('duplicate trial: ' + str((impl, key)))
            seen.add(key)
            if key not in expected:
                raise ValueError('unexpected trial: ' + str((impl, key)))
            validate_roles(config, impl, binaries, digests, environment)
            validate_commands(config, path.parent)
            common = tuple(config[k] for k in COMMON)
            shared = (key[0], key[3], key[4])
            if shared in configs and configs[shared] != common:
                raise ValueError('configuration mismatch for ' + str(shared))
            configs[shared] = common
            with (path.parent / 'outcomes.csv').open(newline='') as f:
                rows = list(csv.DictReader(f))
            result, signature = validate_workload(rows, config, path.parent)
            if require_both_classes and {row['class'] for row in rows} != {'critical', 'bulk'}:
                raise ValueError('parity evidence must contain both traffic classes')
            if shared in inputs and inputs[shared] != signature:
                raise ValueError('workload mismatch for ' + str(shared))
            inputs[shared] = signature
            details.append({'impl': impl, 'scenario': key[0], 'mode': key[1] + '/' + key[2],
                            'seed': key[3], 'repeat': key[4], 'messages': result['generated'],
                            'critical': result['classes']['critical']['completed'],
                            'bulk': result['classes']['bulk']['completed'],
                            'path': path})
        missing = expected - seen
        if missing:
            raise ValueError('missing trials for ' + impl + ': ' + str(sorted(missing)))
    return {'trials': len(details), 'messages': sum(d['messages'] for d in details),
            'digests': digests, 'details': details, 'seeds': list(seeds), 'repeats': repeats}


def write_report(result, destination):
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    lines = ['# Cross-language parity results', '',
             'PASS: all requested cases completed with matching logical workloads and zero producer drops or unknown outcomes.', '',
             f"{result['trials']} trials, {result['messages']} completed messages; seeds {result['seeds']}; repeats {result['repeats']}.", '',
             f"C++ SHA-256: `{result['digests']['cpp']}`", "", f"Go SHA-256: `{result['digests']['go']}`", '',
             'Mixed labels list producer then collector; the sink is C++ for both mixed directions. '
             'Role metadata and recorded command paths were checked against the supplied executable hashes. '
             'Timing comparisons are excluded; absolute clock epochs are not compared.', '',
             '| Implementation | Scenario | Mode | Seed | Repeat | Critical | Bulk | Completed | Evidence |', '|---|---|---|---:|---:|---:|---:|---:|---|']
    for d in result['details']:
        path = os.path.relpath(d['path'], destination.parent).replace('\\', '/')
        lines.append(f"| {d['impl']} | {d['scenario']} | {d['mode']} | {d['seed']} | {d['repeat']} | {d['critical']} | {d['bulk']} | {d['messages']} | [run metadata](<{path}>) |")
    lines += ['', 'Success means these recorded trials matched and received ACKs; it is not a claim about all workloads, durable storage, or performance.']
    with destination.open('x', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cpp-binary', required=True)
    parser.add_argument('--go-binary', required=True)
    parser.add_argument('--output', required=True, help='new results directory, or existing directory with --validate-only')
    parser.add_argument('--report', default=str(ROOT / 'compare' / 'PARITY-RESULTS.md'))
    parser.add_argument('--seeds', default='42')
    parser.add_argument('--repeats', type=int, default=1)
    parser.add_argument('--duration-ms', type=int, default=3000)
    parser.add_argument('--validate-only', action='store_true')
    args = parser.parse_args()
    seeds = [int(x) for x in args.seeds.split(',')]
    if Path(args.report).exists():
        raise ValueError('report already exists; choose a new path')
    destination = Path(args.output).resolve()
    if not args.validate_only:
        destination.mkdir(parents=True, exist_ok=False)
        for impl in IMPLEMENTATIONS:
            command = [sys.executable, str(ROOT / 'scripts' / 'bench.py'), '--impl', impl,
                       '--cpp-binary', str(Path(args.cpp_binary).resolve()), '--go-binary', str(Path(args.go_binary).resolve()),
                       '--output', str(destination / impl), '--seeds', args.seeds, '--repeats', str(args.repeats),
                       '--duration-ms', str(args.duration_ms), '--skip-report']
            subprocess.run(command, check=True)
    result = validate(destination, args.cpp_binary, args.go_binary, seeds, args.repeats)
    write_report(result, args.report)
    print(f"verified {result['trials']} trials and {result['messages']} completed messages; wrote {args.report}")


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, KeyError, subprocess.CalledProcessError) as error:
        raise SystemExit(str(error))
