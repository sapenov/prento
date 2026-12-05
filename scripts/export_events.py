#!/usr/bin/env python3
"""Export validated diagnostic traces as one observed row per message."""
import argparse
import csv
import json
import os
from pathlib import Path, PurePosixPath
import sys

import event_diagnostics as diagnostic
import interop
import report

FIELDS=('implementation','scenario','mode','seed','repeat','message_id','class','bytes',
        'scheduled_monotonic_ns','scheduled_uncertainty_ns','created_monotonic_ns','enqueued_monotonic_ns',
        'dequeued_monotonic_ns','sent_monotonic_ns','received_monotonic_ns','completed_monotonic_ns',
        'terminal_monotonic_ns','outcome','clock','time_namespace')
STAGES={'intended':'scheduled_monotonic_ns','created':'created_monotonic_ns','enqueued':'enqueued_monotonic_ns',
        'dequeued':'dequeued_monotonic_ns','sent':'sent_monotonic_ns','received':'received_monotonic_ns',
        'sink_completed':'completed_monotonic_ns','terminal':'terminal_monotonic_ns'}


def safe_path(root, name):
    relative=Path(name)
    if relative.is_absolute() or '..' in relative.parts: raise ValueError('unsafe evidence path')
    path=(root/relative).resolve(strict=True)
    if os.path.commonpath((str(root),str(path)))!=str(root) or not path.is_file(): raise ValueError('evidence escapes diagnostic root')
    return path


def checked_file(root, entry, expected):
    if not isinstance(entry,dict) or entry.get('path')!=expected or not isinstance(entry.get('sha256'),str):
        raise ValueError('evidence reference mismatch')
    path=safe_path(root,expected)
    if interop.file_hash(path)!=entry['sha256']: raise ValueError('evidence hash mismatch: '+expected)
    return path


def assemble_rows(job,outcomes,event_dir,child_pids):
    diagnostic.validate_events(event_dir,outcomes,child_pids)
    events={};namespace=None
    for path in Path(event_dir).glob('*-events.jsonl'):
        rows=[json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
        namespace=rows[-1]['time_namespace']
        for event in rows[:-1]:events[(event['id'],event['stage'])]=event
    output=[]
    for row in outcomes:
        identity=int(row['id'])
        result={key:'' for key in FIELDS}
        result.update(implementation=job['impl'],scenario=job['scenario'],mode=job['admission']+'/'+job['policy'],
                      seed=job['seed'],repeat=job['repeat'],message_id=identity,**{'class':row['class'],'bytes':int(row['bytes'])},
                      outcome=row['status'],clock='CLOCK_MONOTONIC',time_namespace=namespace)
        for stage,field in STAGES.items():
            event=events.get((identity,stage))
            if event is not None:
                result[field]=event['monotonic_ns']
                if stage=='intended': result['scheduled_uncertainty_ns']=event['uncertainty_ns']
        output.append(result)
    return output


def write_rows(destination, rows):
    with Path(destination).open('x',newline='',encoding='utf-8') as stream:
        writer=csv.DictWriter(stream,fieldnames=FIELDS)
        writer.writeheader();writer.writerows(rows)


def export(root,destination):
    root=Path(root).resolve(strict=True)
    manifest=json.loads((root/'event-diagnostics.json').read_text(encoding='utf-8'))
    if manifest['schema_version']!=1 or manifest['status']!='execution_completed': raise ValueError('diagnostic execution incomplete')
    try:
        modes=[tuple(m.split('/')) for m in manifest['modes']]
        expected=diagnostic.plan(manifest['scenarios'],modes,manifest['seeds'],manifest['repeats'])
    except (ValueError,TypeError,KeyError) as error: raise ValueError('invalid diagnostic plan') from error
    jobs=manifest['jobs']
    if len(jobs)!=len(expected): raise ValueError('incomplete diagnostic job matrix')
    roles=manifest['role_binaries'];instrumentation=manifest['instrumentation']
    launcher=instrumentation['resource_launcher']
    if instrumentation.get('resource_method')!='tiny_launcher_wait4_v1': raise ValueError('invalid resource method')
    for impl in ('cpp','go'):
        role_info=roles[impl]['producer'];digest=role_info['sha256']
        if any(roles[impl][role]!=role_info for role in ('collector','sink')) or role_info['implementation']!=impl:
            raise ValueError('diagnostic role identities differ')
        snapshot=safe_path(root,'bin/'+impl+'-'+digest)
        if interop.file_hash(snapshot)!=digest or Path(role_info['path']).name!=snapshot.name: raise ValueError('diagnostic binary hash mismatch')
    launcher_path=safe_path(root,'bin/usage-'+launcher['sha256'])
    if interop.file_hash(launcher_path)!=launcher['sha256'] or Path(launcher['path']).name!=launcher_path.name: raise ValueError('resource launcher hash mismatch')
    if roles['cpp']['producer']['sha256']==roles['go']['producer']['sha256']: raise ValueError('binary identities not distinct')
    all_rows=[];previous_end=None;off_rows=None
    for job,planned in zip(jobs,expected):
        for key in ('index','impl','scenario','admission','policy','seed','repeat','events','run_path'):
            if job.get(key)!=planned[key]: raise ValueError('diagnostic job order or identity mismatch')
        start,end=job['started_monotonic_ns'],job['finished_monotonic_ns']
        if (job['status']!='completed' or type(start) is not int or type(end) is not int or start<1 or end<start
                or (previous_end is not None and start<previous_end)):
            raise ValueError('diagnostic jobs overlap or are incomplete')
        previous_end=end
        case=PurePosixPath(job['run_path']).parent
        files=job['raw_files']
        required=('run.json','outcomes.csv','collector.prom','producer.log','collector.log','sink.log')
        if set(files)!=set(required): raise ValueError('missing raw evidence references')
        raw={name:checked_file(root,files[name],str(case/name)) for name in required}
        config=json.loads(raw['run.json'].read_text(encoding='utf-8'))
        for key in ('impl','scenario','admission','policy','seed','repeat'):
            if config.get(key)!=job[key]: raise ValueError('run metadata disagrees with job')
        for key,value in manifest['config'].items():
            if config.get(key)!=value: raise ValueError('diagnostic configuration mismatch: '+key)
        if config.get('events')!=(job['events']=='on') or config.get('role_binaries')!=roles[job['impl']]:
            raise ValueError('diagnostic instrumentation identity mismatch')
        measured=config['measurements']
        if measured.get('resource_method')!='tiny_launcher_wait4_v1' or measured.get('resource_launcher')!=launcher:
            raise ValueError('resource launcher mismatch')
        child_pids={}
        for role in ('producer','collector','sink'):
            ref=measured['resource_files'][role]
            expected_resource=str(case/'resources'/(role+'.json'))
            if ref.get('path')!='resources/'+role+'.json': raise ValueError('invalid resource path')
            resource=json.loads(checked_file(root,{'path':expected_resource,'sha256':ref['sha256']},expected_resource).read_text())
            if resource['exec_errno']!=0 or resource['exit_code']!=0 or type(resource['child_pid']) is not int or resource['child_pid']<1:
                raise ValueError('invalid resource process identity')
            child_pids[role]=resource['child_pid']
        with raw['outcomes.csv'].open(newline='',encoding='utf-8') as stream: outcomes=list(csv.DictReader(stream))
        summary=report.summarize(outcomes,manifest['config']['duration_ms'])
        if any(config['producer_summary'].get(key)!=summary[key] for key in ('generated',*report.STATUSES)):
            raise ValueError('producer summary does not match outcomes')
        if job['events']=='off':
            if job['event_files'] or measured.get('event_files') or (root/str(case)/'events').exists(): raise ValueError('events present in baseline diagnostic')
            off_rows=outcomes
        else:
            if off_rows is None or report.signature(off_rows)!=report.signature(outcomes): raise ValueError('paired diagnostic workloads differ')
            refs=job['event_files']
            if set(refs)!={'producer','collector','sink'}: raise ValueError('missing role trace')
            for role,pid in child_pids.items():
                relative=str(case/'events'/f'{role}-{pid}-events.jsonl')
                checked_file(root,refs[role],relative)
                case_ref=measured['event_files'][role]
                if case_ref!={'path':f'events/{role}-{pid}-events.jsonl','sha256':refs[role]['sha256']}:
                    raise ValueError('trace metadata disagrees with file')
            all_rows.extend(assemble_rows(job,outcomes,root/str(case)/'events',child_pids))
            off_rows=None
    write_rows(destination,all_rows)
    return len(all_rows)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',required=True);parser.add_argument('--output',required=True)
    args=parser.parse_args()
    count=export(args.input,args.output)
    print(f'exported {count} observed diagnostic message rows')


if __name__=='__main__':
    try:main()
    except (ValueError,OSError,KeyError,TypeError) as error: raise SystemExit(str(error))
