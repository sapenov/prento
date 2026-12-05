#!/usr/bin/env python3
"""Orchestrate native TCP services. Linux /proc sampling; Python stdlib only."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import socket
import subprocess
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from report import render

def unused_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]

def wait_ready(port, process):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("service exited before readiness; inspect service log")
        try:
            with socket.create_connection(("127.0.0.1", port), .1):
                return
        except OSError:
            time.sleep(.02)
    raise RuntimeError("readiness timeout")

def rss(pid):
    try:
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1])
    except FileNotFoundError:
        pass
    return 0

def cpu_seconds(pid):
    try:
        text = Path(f"/proc/{pid}/stat").read_text()
        fields = text[text.rfind(")") + 2:].split()
        return (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK")
    except (OSError, ValueError, IndexError):
        return 0

def stop(process):
    if process.poll() is None:
        process.terminate()
    try:
        process.wait(8)
    except subprocess.TimeoutExpired:
        process.kill(); process.wait()

def child_running(process):
    """Check Linux child status without reaping, retaining wait4 accounting."""
    if process.returncode is not None:
        return False
    try:
        return os.waitid(os.P_PID, process.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is None
    except ChildProcessError:
        return False

def reap_with_usage(process, timeout=None):
    """Reap one child and return its CPU time and Linux peak RSS, or None if already reaped."""
    if process.returncode is not None:
        return None
    deadline = None if timeout is None else time.monotonic() + timeout
    while True:
        try:
            pid, status, usage = os.wait4(process.pid, os.WNOHANG)
        except ChildProcessError:
            return None
        if pid:
            process.returncode = os.waitstatus_to_exitcode(status)
            return {"cpu_seconds": usage.ru_utime + usage.ru_stime, "peak_rss_kib": usage.ru_maxrss}
        if deadline is not None and time.monotonic() >= deadline:
            raise subprocess.TimeoutExpired(process.args, timeout)
        time.sleep(.01)

def stop_with_usage(process, timeout=8):
    if process.returncode is not None:
        return None
    if child_running(process):
        try:
            process.terminate()
        except ProcessLookupError:
            pass
    try:
        return reap_with_usage(process, timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        return reap_with_usage(process)

def parse_seeds(text, fallback):
    try:
        seeds = [int(value) for value in text.split(",")] if text is not None else [fallback]
    except ValueError as error:
        raise ValueError("seeds must be comma-separated unsigned integers") from error
    if not seeds or len(set(seeds)) != len(seeds) or any(value < 0 or value >= 2**64 for value in seeds):
        raise ValueError("seeds must be unique unsigned 64-bit integers")
    return seeds

def work_items(scenarios, seeds, repeats, order_seed):
    jobs = [(s,a,p,seed,r) for s in scenarios for a in ("push","credit")
            for p in ("fifo","priority") for seed in seeds for r in range(1,repeats+1)]
    random.Random(order_seed).shuffle(jobs)
    return jobs

def implementation_work_items(scenarios, seeds, repeats, order_seed, implementations):
    """Create matched sequential jobs, alternating the given implementations."""
    if not implementations or len(set(implementations)) != len(implementations) or any(
            impl not in ("cpp", "go", "cpp-go", "go-cpp") for impl in implementations):
        raise ValueError("implementations must be a nonempty list of unique known values")
    return [(*job, impl) for job in work_items(scenarios, seeds, repeats, order_seed)
            for impl in implementations]

def role_binaries(impl, cpp_binary, go_binary):
    """Resolve and identify each role; mixed labels name producer then collector."""
    mapping = {
        "cpp": ("cpp", "cpp", "cpp"),
        "go": ("go", "go", "go"),
        "cpp-go": ("cpp", "go", "cpp"),
        "go-cpp": ("go", "cpp", "cpp"),
    }
    if impl not in mapping:
        raise ValueError("unknown implementation")
    binaries = {"cpp": cpp_binary, "go": go_binary}
    resolved = {}
    for language in set(mapping[impl]):
        path = Path(binaries[language]).resolve(strict=True)
        if not path.is_file():
            raise ValueError(f"{language} binary is not a file: {path}")
        resolved[language] = {"implementation": language, "path": str(path),
                              "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    return {role: dict(resolved[language]) for role, language in
            zip(("producer", "collector", "sink"), mapping[impl])}

def run(args, scenario, admission, policy, seed, repeat, destination):
    folder = destination / f"{scenario}-seed-{seed}-{admission}-{policy}-{repeat}"
    folder.mkdir()
    ports = []
    while len(ports) < 3:
        candidate = unused_port()
        if candidate not in ports:
            ports.append(candidate)
    sinkport, collectorport, metricsport = ports
    roles = args.role_binaries
    for item in roles.values():
        if hashlib.sha256(Path(item["path"]).read_bytes()).hexdigest() != item["sha256"]:
            raise RuntimeError("binary changed after environment capture: " + item["path"])
    sinkcmd = [roles["sink"]["path"], "sink", "--port", str(sinkport), "--bytes-per-sec", str(args.sink_rate)]
    if scenario == "slow":
        sinkcmd += ["--slow-start-ms", str(args.duration_ms * .3), "--slow-ms", str(args.duration_ms * .3), "--slow-factor", "10"]
    if scenario == "outage":
        sinkcmd += ["--outage-start-ms", str(args.duration_ms * .3), "--outage-ms", str(args.duration_ms * .3)]
    collectorcmd = [roles["collector"]["path"], "collector", "--port", str(collectorport), "--metrics-port", str(metricsport),
                    "--sink", f"127.0.0.1:{sinkport}", "--admission", admission, "--policy", policy,
                    "--buffer-bytes", str(args.buffer_bytes), "--max-batch-bytes", str(max(args.bulk_bytes, args.critical_bytes)),
                    "--timeout-ms", str(args.timeout_ms)]
    producercmd = [roles["producer"]["path"], "producer", "--target", f"127.0.0.1:{collectorport}", "--admission", admission,
                   "--duration-ms", str(args.duration_ms), "--rate", str(args.rate), "--producers", str(args.producers),
                   "--bulk-bytes", str(args.bulk_bytes), "--critical-bytes", str(args.critical_bytes),
                   "--critical-fraction", str(args.critical_fraction), "--queue-items", str(args.queue_items),
                   "--timeout-ms", str(args.timeout_ms), "--seed", str(seed), "--output", str(folder / "outcomes.csv")]
    if scenario == "burst":
        producercmd += ["--burst-factor", "3"]
    process_env = os.environ.copy()
    # Trial instrumentation is opt-in; ambient settings must not leak into
    # baseline trials or write sidecars outside the retained run directory.
    process_env.pop('PRENTO_METRICS_DIR', None)
    process_env.pop('PRENTO_EVENTS_DIR', None)
    collect_go_metrics = getattr(args, 'go_metrics', False)
    collect_events = getattr(args, 'events', False)
    if collect_go_metrics:
        process_env['PRENTO_METRICS_DIR'] = str(folder / 'gc')
    if collect_events:
        process_env['PRENTO_EVENTS_DIR'] = str(folder / 'events')
    processes, logs = [], []
    exact_resources = getattr(args, 'exact_resources', False)
    launch_commands = {}
    if exact_resources:
        launcher = Path(getattr(args, 'usage_binary', str(ROOT / 'build/prento-usage'))).resolve(strict=True)
        if not launcher.is_file() or not os.access(launcher, os.X_OK):
            raise ValueError('resource launcher is not executable')
        launcher_info = {'path': str(launcher), 'sha256': hashlib.sha256(launcher.read_bytes()).hexdigest()}
        (folder / 'resources').mkdir()
        measurements = {f'{name}_{key}': None for name in ('collector', 'producer', 'sink')
                        for key in ('cpu_seconds', 'peak_rss_kib')}
        measurements.update(resource_method='tiny_launcher_wait4_v1', resource_launcher=launcher_info,
                            resource_files={name: None for name in ('collector', 'producer', 'sink')})
    else:
        measurements = {"collector_peak_rss_kib": 0, "producer_peak_rss_kib": 0, "sink_peak_rss_kib": 0}
    def launch(name, command):
        actual = [str(launcher), str(folder / 'resources' / f'{name}.json'), '--', *command] if exact_resources else command
        launch_commands[name] = actual
        return actual
    started = time.monotonic()
    try:
        for name, command, port in (("sink", sinkcmd, sinkport), ("collector", collectorcmd, metricsport)):
            log = (folder / f"{name}.log").open("w")
            logs.append(log)
            process = subprocess.Popen(launch(name, command), stdout=log, stderr=log, env=process_env)
            processes.append(process)
            wait_ready(port, process)
        producerlog = (folder / "producer.log").open("w")
        logs.append(producerlog)
        producer = subprocess.Popen(launch('producer', producercmd), stdout=producerlog, stderr=producerlog, env=process_env)
        processes.append(producer)
        limit = time.monotonic() + args.duration_ms / 1000 + args.drain_timeout
        while child_running(producer) if exact_resources else producer.poll() is None:
            if not exact_resources:
                for name, process in zip(("sink", "collector", "producer"), processes):
                    key = f"{name}_peak_rss_kib"
                    measurements[key] = max(measurements[key], rss(process.pid))
                    cpu_key = f"{name}_sampled_cpu_seconds"
                    measurements[cpu_key] = max(measurements.get(cpu_key, 0), cpu_seconds(process.pid))
            if time.monotonic() > limit:
                raise RuntimeError("producer drain deadline exceeded; partial results preserved")
            time.sleep(.02)
        if exact_resources:
            reap_with_usage(producer, timeout=1)
            if producer.returncode is None:
                raise RuntimeError("producer exit status unavailable; partial results preserved")
        if producer.returncode:
            raise RuntimeError("producer failed; inspect producer.log")
        with urllib.request.urlopen(f"http://127.0.0.1:{metricsport}/metrics", timeout=2) as response:
            metrics = response.read().decode()
        (folder / "collector.prom").write_text(metrics)
        measurements["collector_final_counters"] = {
            line.split()[0]: int(line.split()[1]) for line in metrics.splitlines()
        }
    finally:
        for name, p in reversed(list(zip(("sink", "collector", "producer"), processes))):
            if exact_resources:
                stop_with_usage(p)
            else:
                stop(p)
        for log in logs:
            log.close()
    if exact_resources:
        for name, process in zip(('sink', 'collector', 'producer'), processes):
            path = folder / 'resources' / f'{name}.json'
            try:
                raw = path.read_bytes()
                usage = json.loads(raw)
                if (usage['schema_version'] != 1 or usage['exec_errno'] != 0
                        or usage['exit_code'] != process.returncode
                        or usage['cpu_seconds'] < 0 or usage['peak_rss_kib'] <= 0):
                    raise ValueError('invalid resource sidecar')
                measurements[f'{name}_cpu_seconds'] = usage['cpu_seconds']
                measurements[f'{name}_peak_rss_kib'] = usage['peak_rss_kib']
                measurements['resource_files'][name] = {'path': str(path.relative_to(folder)),
                                                        'sha256': hashlib.sha256(raw).hexdigest()}
            except (OSError, ValueError, KeyError, TypeError):
                pass  # Missing/invalid evidence remains null and is rejected by the comparison runner.
    if collect_go_metrics:
        gc_files = {}
        for role, binary in roles.items():
            if binary['implementation'] == 'go':
                found = list((folder / 'gc').glob(f'{role}-*-gc.json'))
                gc_files[role] = str(found[0].relative_to(folder)) if len(found) == 1 else None
        measurements['go_gc_files'] = gc_files
    if collect_events:
        event_files = {}
        for role in ('producer', 'collector', 'sink'):
            found = list((folder / 'events').glob(f'{role}-*-events.jsonl'))
            if len(found) == 1:
                raw = found[0].read_bytes()
                event_files[role] = {'path': str(found[0].relative_to(folder)),
                                     'sha256': hashlib.sha256(raw).hexdigest()}
            else:
                event_files[role] = None
        measurements['event_files'] = event_files
    producer_summary = json.loads((folder / "producer.log").read_text().strip().splitlines()[-1])
    config = {**vars(args), "seed": seed, "order_seed": args.seed, "scenario": scenario, "admission": admission, "policy": policy, "repeat": repeat,
              "measurements": measurements, "producer_summary": producer_summary,
              "elapsed_seconds": time.monotonic() - started,
              "commands": {"sink": sinkcmd, "collector": collectorcmd, "producer": producercmd},
              "launch_commands": launch_commands}
    (folder / "run.json").write_text(json.dumps(config, indent=2) + "\n")
    print(f"{folder.name}: generated={producer_summary['generated']} completed={producer_summary['completed']} drops={producer_summary['producer_drop']} unknown={producer_summary['failed_unknown']}", flush=True)

def main():
    parser = argparse.ArgumentParser()
    cpp_group = parser.add_mutually_exclusive_group()
    cpp_group.add_argument("--binary", help="Legacy alias for --cpp-binary")
    cpp_group.add_argument("--cpp-binary")
    parser.add_argument("--go-binary", default=str(ROOT / "build/prento-go"))
    parser.add_argument("--impl", choices=("cpp", "go", "cpp-go", "go-cpp"), default="cpp",
                        help="Mixed labels name producer then collector; mixed runs use the C++ sink")
    parser.add_argument("--skip-report", action="store_true", help="Keep raw run data without the single-binary report")
    parser.add_argument("--exact-resources", action="store_true", help="Use Linux wait4 per-process CPU and peak RSS accounting")
    parser.add_argument("--usage-binary", default=str(ROOT / 'build/prento-usage'), help="Linux usage launcher for exact resource accounting")
    parser.add_argument("--go-metrics", action="store_true", help="Retain opt-in Go runtime GC sidecars for each Go role")
    parser.add_argument("--events", action="store_true", help="Retain opt-in per-message event sidecars; diagnostic runs only")
    parser.add_argument("--output", default="results/latest")
    parser.add_argument("--duration-ms", type=int, default=3000)
    parser.add_argument("--rate", type=float, default=100)
    parser.add_argument("--sink-rate", type=float, default=4194304)
    parser.add_argument("--producers", type=int, default=16)
    parser.add_argument("--queue-items", type=int, default=16)
    parser.add_argument("--buffer-bytes", type=int, default=262144)
    parser.add_argument("--bulk-bytes", type=int, default=32768)
    parser.add_argument("--critical-bytes", type=int, default=256)
    parser.add_argument("--critical-fraction", type=float, default=.05)
    parser.add_argument("--timeout-ms", type=int, default=5000)
    parser.add_argument("--drain-timeout", type=float, default=30)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--seeds", help="Comma-separated workload seeds; --seed also determines run order")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--scenarios", default="steady,burst,slow,outage")
    args = parser.parse_args()
    try:
        seeds = parse_seeds(args.seeds,args.seed)
    except ValueError as error:
        parser.error(str(error))
    if args.repeats < 1 or args.duration_ms < 1 or args.drain_timeout <= 0:
        parser.error("positive repeats, duration and drain-timeout required")
    scenarios = args.scenarios.split(",")
    if not scenarios or any(s not in ("steady", "burst", "slow", "outage") for s in scenarios):
        parser.error("unknown scenario")
    if args.impl in ("cpp-go", "go-cpp") and not args.skip_report:
        parser.error("mixed implementations require --skip-report; the existing report assumes one binary")
    cpp_binary = args.cpp_binary or args.binary or str(ROOT / "build/prento")
    try:
        args.role_binaries = role_binaries(args.impl, cpp_binary, args.go_binary)
    except (ValueError, OSError) as error:
        parser.error(str(error))
    destination = Path(args.output).resolve()
    if destination.exists() and any(destination.iterdir()):
        raise SystemExit("output directory is nonempty; select a new path to preserve evidence")
    destination.mkdir(parents=True, exist_ok=True)
    environment = {"platform": platform.platform(), "cpu_count": os.cpu_count(),
                   "python": sys.version, "argv": sys.argv, "cpu_model": "unknown",
                   "impl": args.impl, "role_binaries": args.role_binaries}
    if args.impl in ("cpp", "go"):
        environment["binary_sha256"] = args.role_binaries["producer"]["sha256"]
        args.binary_sha256 = environment["binary_sha256"]
    for key, path in (("cgroup_cpu_max", "/sys/fs/cgroup/cpu.max"),
                      ("cgroup_memory_max", "/sys/fs/cgroup/memory.max")):
        try:
            environment[key] = Path(path).read_text().strip()
        except OSError:
            environment[key] = "unavailable"
    try:
        environment["cpu_model"] = next(line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines() if line.startswith("model name"))
    except (OSError, StopIteration):
        pass
    (destination / "environment.json").write_text(json.dumps(environment, indent=2) + "\n")
    jobs = work_items(scenarios,seeds,args.repeats,args.seed)
    for scenario, admission, policy, seed, repeat in jobs:
        run(args, scenario, admission, policy, seed, repeat, destination)
    if not args.skip_report:
        render(destination)
        print("report:", destination / "REPORT.md")

if __name__ == "__main__":
    main()
