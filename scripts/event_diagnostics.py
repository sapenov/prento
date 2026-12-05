#!/usr/bin/env python3
"""Run adjacent tracing-off/on pairs in an isolated diagnostic dataset."""
import argparse
import csv
import json
import os
from pathlib import Path
import platform
import shutil
import sys
import time
from types import SimpleNamespace

import bench
import compare_run
import interop
import report


def plan(scenarios, modes, seeds, repeats):
    if (not scenarios or len(set(scenarios))!=len(scenarios) or any(s not in interop.SCENARIOS for s in scenarios)
            or not modes or len(set(modes))!=len(modes) or any(m not in interop.MODES for m in modes)
            or not seeds or len(set(seeds))!=len(seeds) or any(type(s) is not int or s<0 or s>=2**64 for s in seeds)
            or repeats<1):
        raise ValueError('invalid diagnostic matrix')
    jobs=[]
    for scenario in scenarios:
        for admission,policy in modes:
            for seed in seeds:
                for repeat in range(1,repeats+1):
                    for impl in ('cpp','go'):
                        for enabled in ('off','on'):
                            case=f'{scenario}-seed-{seed}-{admission}-{policy}-{repeat}'
                            jobs.append(dict(index=len(jobs),impl=impl,scenario=scenario,admission=admission,policy=policy,
                                             seed=seed,repeat=repeat,events=enabled,status='pending',
                                             started_monotonic_ns=None,finished_monotonic_ns=None,
                                             run_path=f'{impl}/{enabled}/{case}/run.json',event_files={}))
    return jobs


def validate_events(directory, outcomes=None, child_pids=None):
    directory=Path(directory)
    paths=list(directory.glob('*-events.jsonl'))
    if len(paths)!=3: raise ValueError('expected three event files')
    found={}; namespaces=set(); all_events={}
    stages={'producer':{'intended','created','enqueued','dequeued','sent','terminal'},
            'collector':{'received'},'sink':{'sink_completed'}}
    for path in paths:
        try:
            lines=path.read_text(encoding='utf-8').splitlines()
            if not lines: raise ValueError('empty event file')
            rows=[json.loads(line) for line in lines]
            trailer=rows[-1]
            role,pid=trailer['role'],trailer['pid']
            if (role not in stages or role in found or type(pid) is not int or pid<1
                    or path.name!=f'{role}-{pid}-events.jsonl' or trailer['schema_version']!=1
                    or trailer['record_type']!='trailer' or trailer['clock']!='CLOCK_MONOTONIC'):
                raise ValueError('invalid event identity')
            if child_pids is not None and child_pids.get(role)!=pid:
                raise ValueError('event PID disagrees with resource sidecar')
            if (trailer['complete'] is not True or trailer['overflow'] is not False
                    or trailer['clock_error'] is not False or type(trailer['event_count']) is not int
                    or trailer['event_count']!=len(rows)-1):
                raise ValueError('incomplete event trace')
            namespace=trailer['time_namespace']
            if not isinstance(namespace,str) or not namespace.startswith('time:[') or not namespace.endswith(']'):
                raise ValueError('unavailable clock namespace')
            namespaces.add(namespace)
            for row in rows[:-1]:
                identity,stage,stamp=row['id'],row['stage'],row['monotonic_ns']
                if (row['schema_version']!=1 or row['record_type']!='event' or row['role']!=role or row['pid']!=pid
                        or type(identity) is not int or identity<1 or stage not in stages[role]
                        or type(stamp) is not int or stamp<1):
                    raise ValueError('invalid event record')
                uncertainty=row.get('uncertainty_ns',0)
                if type(uncertainty) is not int or uncertainty<0: raise ValueError('invalid clock uncertainty')
                if stage=='intended' and ('uncertainty_ns' not in row or uncertainty==0):
                    raise ValueError('missing scheduled clock uncertainty')
                if stage!='intended' and uncertainty!=0:
                    raise ValueError('unexpected event clock uncertainty')
                key=(identity,stage)
                if key in all_events: raise ValueError('duplicate stage')
                all_events[key]=row
            found[role]={'path':str(path.resolve()),'sha256':interop.file_hash(path)}
        except (OSError,KeyError,TypeError,json.JSONDecodeError) as error:
            raise ValueError('invalid event file: '+path.name) from error
    if len(namespaces)!=1: raise ValueError('event clock namespace mismatch')
    if outcomes is not None:
        ids={int(row['id']) for row in outcomes}
        if not ids or len(ids)!=len(outcomes): raise ValueError('invalid outcome IDs')
        if any(identity not in ids for identity,_ in all_events): raise ValueError('event ID missing from outcomes')
        for row in outcomes:
            identity=int(row['id']);status=row['status']
            if status not in report.STATUSES: raise ValueError('invalid outcome')
            required=['intended','created','terminal']
            if status=='completed': required+=['enqueued','dequeued','sent','received','sink_completed']
            if status=='failed_unknown': required+=['enqueued','dequeued']
            if any((identity,stage) not in all_events for stage in required): raise ValueError('missing required message event')
            terminal=all_events[(identity,'terminal')]
            if terminal.get('outcome')!=status: raise ValueError('terminal outcome mismatch')
            if status=='producer_drop' and any((identity,stage) in all_events for stage in ('enqueued','dequeued','sent','received','sink_completed')):
                raise ValueError('drop has impossible downstream event')
            intended=all_events[(identity,'intended')]
            created=all_events[(identity,'created')]['monotonic_ns']
            if created+intended['uncertainty_ns']<intended['monotonic_ns']:
                raise ValueError('creation predates intended schedule beyond clock uncertainty')
            chain=('created','enqueued','dequeued','sent','received','sink_completed')
            for previous,stage in zip(chain,chain[1:]):
                current=all_events.get((identity,stage))
                if current is None: continue
                predecessor=all_events.get((identity,previous))
                if predecessor is None: raise ValueError('missing predecessor event')
                if current['monotonic_ns']<predecessor['monotonic_ns']:
                    raise ValueError('event times out of order')
            # A timeout can be observed before the collector or sink finishes,
            # but producer-local stages always precede its terminal outcome.
            last='created' if status=='producer_drop' else ('sent' if (identity,'sent') in all_events else 'dequeued')
            if terminal['monotonic_ns']<all_events[(identity,last)]['monotonic_ns']:
                raise ValueError('terminal event out of order')
            if status=='completed' and terminal['monotonic_ns']<all_events[(identity,'sink_completed')]['monotonic_ns']:
                raise ValueError('completed event times out of order')
    return found


def run_diagnostics(destination,cpp_binary,go_binary,scenarios=('burst','slow'),modes=interop.MODES,
                    seeds=(42,),repeats=1,duration_ms=5000,warmup_ms=1000,usage_binary=None):
    jobs=plan(scenarios,modes,seeds,repeats)
    if duration_ms<1 or warmup_ms<1: raise ValueError('durations must be positive')
    source_roles={impl:bench.role_binaries(impl,cpp_binary,go_binary) for impl in ('cpp','go')}
    if source_roles['cpp']['producer']['sha256']==source_roles['go']['producer']['sha256']: raise ValueError('binary identities must differ')
    source_launcher=Path(usage_binary or (bench.ROOT/'build/prento-usage')).resolve(strict=True)
    if not source_launcher.is_file() or not os.access(source_launcher,os.X_OK): raise ValueError('resource launcher is not executable')
    source_launcher_hash=interop.file_hash(source_launcher)
    dest=Path(destination).resolve();dest.mkdir(parents=True,exist_ok=False)
    binary_dir=dest/'bin';binary_dir.mkdir()
    snapshots={}
    for name,source,digest in (('cpp',Path(source_roles['cpp']['producer']['path']),source_roles['cpp']['producer']['sha256']),
                               ('go',Path(source_roles['go']['producer']['path']),source_roles['go']['producer']['sha256']),
                               ('usage',source_launcher,source_launcher_hash)):
        target=binary_dir/(name+'-'+digest)
        shutil.copyfile(source,target)
        target.chmod(0o555)
        if interop.file_hash(target)!=digest: raise ValueError('source binary changed during snapshot: '+name)
        snapshots[name]=target
    roles={impl:bench.role_binaries(impl,snapshots['cpp'],snapshots['go']) for impl in ('cpp','go')}
    launcher_info={'path':str(snapshots['usage']),'sha256':source_launcher_hash}
    memory=compare_run.read_limit('/sys/fs/cgroup/memory.max')
    gomem=os.environ.get('GOMEMLIMIT') or (str(int(memory)*9//10) if memory.isdigit() else None)
    environment=dict(platform=platform.platform(),python=sys.version,cpu_model=compare_run.cpu_model(),cpu_count=os.cpu_count(),
                     cgroup_cpu_max=compare_run.read_limit('/sys/fs/cgroup/cpu.max'),cgroup_memory_max=memory,
                     gomemlimit=gomem,gomaxprocs=os.environ.get('GOMAXPROCS'),gogc=os.environ.get('GOGC'),
                     runner_image=os.environ.get('PRENTO_RUNNER_IMAGE'),argv=list(sys.argv))
    manifest=dict(schema_version=1,status='running',scenarios=list(scenarios),modes=[a+'/'+p for a,p in modes],
                  seeds=list(seeds),repeats=repeats,config=dict(compare_run.BASE,duration_ms=duration_ms),
                  role_binaries=roles,environment=environment,jobs=jobs,warmup=[],
                  source_binaries={'cpp':source_roles['cpp']['producer'],'go':source_roles['go']['producer'],
                                   'usage':{'path':str(source_launcher),'sha256':source_launcher_hash}},
                  instrumentation={'exact_resources':True,'go_gc_sidecars':True,'resource_method':'tiny_launcher_wait4_v1',
                                   'resource_launcher':launcher_info},
                  note='Diagnostic off/on trials; separate from baseline comparison. Tracing adds clock calls, buffering and locks.')
    def persist():
        tmp=dest/'.event-diagnostics.json.tmp';tmp.write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8');os.replace(tmp,dest/'event-diagnostics.json')
    persist()

    def execute(job,warmup=False):
        prefix='warmup/' if warmup else ''
        job['run_path']=prefix+job['run_path']
        job['status']='running';job['started_monotonic_ns']=time.monotonic_ns();persist()
        try:
            path=dest/job['run_path'];folder=path.parent.parent;folder.mkdir(parents=True,exist_ok=True)
            trace_dir=path.parent/'events'
            cfg=SimpleNamespace(**compare_run.BASE,duration_ms=warmup_ms if warmup else duration_ms,
                                impl=job['impl'],role_binaries=roles[job['impl']],binary_sha256=roles[job['impl']]['producer']['sha256'],
                                output=str(folder),seeds=','.join(map(str,seeds)),seed=42,repeats=repeats,
                                skip_report=True,exact_resources=True,go_metrics=True,events=job['events']=='on')
            cfg.usage_binary=launcher_info['path']
            values={'GOMEMLIMIT':gomem,'PRENTO_EVENTS_DIR':None,
                    'PRENTO_PROFILE_DIR':None,'PRENTO_METRICS_DIR':None}
            with compare_run.trial_environment(values):
                bench.run(cfg,job['scenario'],job['admission'],job['policy'],job['seed'],job['repeat'],folder)
            config=json.loads(path.read_text())
            expected=dict(compare_run.BASE,duration_ms=warmup_ms if warmup else duration_ms,
                          impl=job['impl'],scenario=job['scenario'],admission=job['admission'],policy=job['policy'],
                          seed=job['seed'],repeat=job['repeat'],events=job['events']=='on')
            if any(config.get(key)!=value for key,value in expected.items()) or config.get('role_binaries')!=roles[job['impl']]:
                raise ValueError('run identity or configuration mismatch')
            if config['measurements'].get('resource_method')!='tiny_launcher_wait4_v1' or config['measurements'].get('resource_launcher')!=launcher_info:
                raise ValueError('resource launcher identity or method mismatch')
            job['resources']=compare_run.validate_resources(config['measurements'])
            child_pids={}
            for role in ('producer','collector','sink'):
                info=config['measurements']['resource_files'][role]
                resource_path=path.parent/info['path']
                if interop.file_hash(resource_path)!=info['sha256']: raise ValueError('resource sidecar hash mismatch')
                resource=json.loads(resource_path.read_text())
                if resource['exit_code']!=0 or resource['exec_errno']!=0 or type(resource['child_pid']) is not int or resource['child_pid']<1:
                    raise ValueError('component failed or PID missing: '+role)
                child_pids[role]=resource['child_pid']
            if job['impl']=='go':
                gc=compare_run.validate_gc(path.parent/'gc')
                job['gc_files']={role:dict(info,path=str(Path(info['path']).relative_to(dest))) for role,info in gc.items()}
            with (path.parent/'outcomes.csv').open(newline='') as stream: outcomes=list(csv.DictReader(stream))
            report.summarize(outcomes,duration_ms if not warmup else warmup_ms)
            if job['events']=='on':
                evidence=validate_events(trace_dir,outcomes,child_pids)
                job['event_files']={role:dict(info,path=str(Path(info['path']).relative_to(dest))) for role,info in evidence.items()}
                expected_files={role:dict(info,path=str(Path(info['path']).relative_to(path.parent))) for role,info in evidence.items()}
                if config['measurements'].get('event_files')!=expected_files: raise ValueError('recorded event sidecars disagree with files')
            elif trace_dir.exists(): raise ValueError('tracing-off run created event directory')
            job['raw_files']={name:{'path':str((path.parent/name).relative_to(dest)),
                                    'sha256':interop.file_hash(path.parent/name)}
                              for name in ('run.json','outcomes.csv','collector.prom','producer.log','collector.log','sink.log')}
            job['status']='completed'
        except Exception as error:
            job['status']='failed';job['error']=f'{type(error).__name__}: {error}';raise
        finally:
            job['finished_monotonic_ns']=time.monotonic_ns();persist()

    try:
        for impl in ('cpp','go'):
            warm=plan(['steady'],[('push','fifo')],[42],1)
            job=next(j for j in warm if j['impl']==impl and j['events']=='off')
            manifest['warmup'].append(job);execute(job,True)
        for off,on in zip(jobs[::2],jobs[1::2]):
            execute(off);execute(on)
            with (dest/off['run_path']).parent.joinpath('outcomes.csv').open(newline='') as stream: off_rows=list(csv.DictReader(stream))
            with (dest/on['run_path']).parent.joinpath('outcomes.csv').open(newline='') as stream: on_rows=list(csv.DictReader(stream))
            if report.signature(off_rows)!=report.signature(on_rows): raise ValueError('paired diagnostic workload mismatch')
            off_status={int(r['id']):r['status'] for r in off_rows};on_status={int(r['id']):r['status'] for r in on_rows}
            on['outcome_changes']=sum(off_status[k]!=on_status[k] for k in off_status)
            persist()
        manifest['status']='execution_completed'
    except Exception as error:
        manifest['status']='failed';manifest['error']=f'{type(error).__name__}: {error}';raise
    finally:
        persist()
    return manifest


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cpp-binary',required=True);parser.add_argument('--go-binary',required=True)
    parser.add_argument('--output',required=True);parser.add_argument('--duration-ms',type=int,default=5000)
    parser.add_argument('--warmup-ms',type=int,default=1000);parser.add_argument('--seeds',default='42')
    parser.add_argument('--repeats',type=int,default=1);parser.add_argument('--scenarios',default='burst,slow')
    parser.add_argument('--usage-binary',help='path to the matching-platform prento-usage resource launcher')
    args=parser.parse_args()
    seeds=bench.parse_seeds(args.seeds,42)
    result=run_diagnostics(args.output,args.cpp_binary,args.go_binary,args.scenarios.split(','),interop.MODES,seeds,args.repeats,args.duration_ms,args.warmup_ms,args.usage_binary)
    print(f"executed {len(result['jobs'])} paired diagnostic jobs; raw data retained separately")


if __name__=='__main__':
    try: main()
    except (ValueError,OSError,KeyError,RuntimeError) as error: raise SystemExit(str(error))
