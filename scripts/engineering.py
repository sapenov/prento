#!/usr/bin/env python3
"""Collect reproducible engineering measurements with raw command evidence."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def count_lines(text):
    """Physical, nonblank and lexical code-bearing lines, not AST statements.

    Code-bearing means a nonblank line with a token outside comments or inside
    a multiline literal. This deliberately counts directives and brace-only
    lines; inline comments don't remove code. It is a lexical approximation.
    """
    lines = text.splitlines()
    state, raw_end, code_count = 'normal', None, 0
    for line in lines:
        i, has_code = 0, False
        while i < len(line):
            if state == 'block':
                end = line.find('*/', i)
                if end < 0: break
                state, i = 'normal', end + 2
            elif state == 'raw':
                if line[i:].strip(): has_code = True
                end = line.find(raw_end, i)
                if end < 0: break
                state, i, raw_end = 'normal', end + len(raw_end), None
            elif state == 'quote':
                if not line[i].isspace(): has_code = True
                if line[i] == '\\': i += 2
                elif line[i] == raw_end: state, raw_end, i = 'normal', None, i + 1
                else: i += 1
            elif line.startswith('//', i):
                break
            elif line.startswith('/*', i):
                state, i = 'block', i + 2
            elif line[i].isspace():
                i += 1
            elif line[i] == '`':
                has_code, state, raw_end, i = True, 'raw', '`', i + 1
            elif line.startswith('R"', i):
                match = re.match(r'R"([^\s()\\]{0,16})\(', line[i:])
                if match:
                    has_code, state, raw_end = True, 'raw', ')' + match.group(1) + '"'
                    i += len(match.group(0))
                else:
                    has_code, i = True, i + 1
            elif line[i] in ('"', "'"):
                has_code, state, raw_end, i = True, 'quote', line[i], i + 1
            else:
                has_code, i = True, i + 1
        if has_code: code_count += 1
    return dict(physical=len(lines), nonblank=sum(bool(line.strip()) for line in lines), code_bearing=code_count)


def generated(text):
    head = '\n'.join(text.splitlines()[:20]).lower()
    return ('code generated' in head and 'do not edit' in head) or '@generated' in head


def source_inventory(root):
    root = Path(root)
    selections = {'cpp': [('src', ('.cpp',)), ('include', ('.hpp', '.h'))],
                  'go': [('go/cmd', ('.go',)), ('go/internal', ('.go',))]}
    result = {}
    for language, groups in selections.items():
        files = []
        for folder, suffixes in groups:
            for path in (root/folder).rglob('*'):
                relative = path.relative_to(root)
                if (not path.is_file() or path.suffix not in suffixes or path.name.endswith(('_test.go','_test.cpp','_test.hpp','_test.h'))
                        or path.name.startswith('test_') or any(part.lower() in ('test','tests','testdata','fixtures') for part in relative.parts)):
                    continue
                raw = path.read_bytes()
                text = raw.decode('utf-8')
                if generated(text): continue
                files.append(dict(path=relative.as_posix(), sha256=digest(raw), **count_lines(text)))
        files.sort(key=lambda item:item['path'])
        result[language] = dict(files=files, totals={key:sum(f[key] for f in files)
                                                     for key in ('physical','nonblank','code_bearing')})
    return result


def source_fingerprint(root):
    """Fingerprint source and test inputs separately from the LOC inventory."""
    root = Path(root)
    paths = [root/'CMakeLists.txt', root/'go/go.mod', root/'go/go.sum']
    for folder, suffixes in (('src',('.cpp',)),('include',('.hpp','.h')),('go',('.go',)),
                             ('tests',('.py','.cpp','.json')),('scripts',('.py',)),('tools',('.cpp',))):
        paths.extend(p for p in (root/folder).rglob('*') if p.is_file() and p.suffix in suffixes)
    return {p.relative_to(root).as_posix():digest(p.read_bytes()) for p in sorted(set(paths)) if p.is_file()}


def go_test_summary(text):
    groups = {name:{'passed':0,'failed':0,'skipped':0} for name in ('top_level_tests','subtests','fuzz_targets','fuzz_seed_cases','other')}
    seen = {}
    for line in text.splitlines():
        if not line.strip(): continue
        event = json.loads(line)
        action, name, package = event.get('Action'), event.get('Test'), event.get('Package')
        if action not in ('pass','fail','skip') or not name: continue
        key = (package,name)
        if key in seen: raise ValueError('duplicate terminal Go test event: '+str(key))
        seen[key] = action
        if name.startswith('Test'): group = 'subtests' if '/' in name else 'top_level_tests'
        elif name.startswith('Fuzz'): group = 'fuzz_seed_cases' if '/' in name else 'fuzz_targets'
        else: group = 'other'
        groups[group][{'pass':'passed','fail':'failed','skip':'skipped'}[action]] += 1
    return groups


def python_test_summary(text, exit_code):
    match = re.search(r'Ran (\d+) tests? in ([0-9.]+)s', text)
    skipped = re.search(r'skipped=(\d+)', text)
    return dict(methods_run=int(match.group(1)) if match else None,
                reported_seconds=float(match.group(2)) if match else None,
                skipped=int(skipped.group(1)) if skipped else (0 if match else None),
                passed=exit_code == 0 and bool(match) and bool(re.search(r'^OK(?:\s|$|\()',text,re.M)))


def cpp_core_summary(text, exit_code):
    match = re.search(r'^core: (\d+) checks passed$', text, re.M)
    return int(match.group(1)) if exit_code == 0 and match else None


def parse_image_inspect(raw):
    data = json.loads(raw)
    if not isinstance(data,list) or len(data) != 1 or not isinstance(data[0],dict):
        raise ValueError('expected one Docker image inspect record')
    identity, size = data[0].get('Id'), data[0].get('Size')
    if (not isinstance(identity,str) or not re.fullmatch(r'sha256:[0-9a-f]{64}',identity)
            or type(size) is not int or size < 0):
        raise ValueError('image inspect must contain a SHA-256 ID and nonnegative byte size')
    return dict(image_id=identity,size_bytes=size,source='caller-supplied docker image inspect JSON')


def parse_selected_images(raw, frozen):
    data = json.loads(raw)
    if (not isinstance(data,dict) or data.get('schema_version') != 1
            or data.get('command') != 'docker image inspect prento-cpp:verify prento-go:verify'
            or not isinstance(data.get('images'),list) or len(data['images']) != 2
            or not isinstance(data.get('image_binary_sha256'),dict) or not isinstance(data.get('build_scope'),str)):
        raise ValueError('invalid selected image inspect evidence')
    timestamp = datetime.fromisoformat(data['inspected_at_utc'].replace('Z','+00:00'))
    if timestamp.tzinfo is None: raise ValueError('image inspection time must include timezone')
    result = {}
    for language in ('cpp','go'):
        tag = f'prento-{language}:verify'
        matches = [image for image in data['images'] if isinstance(image,dict) and tag in image.get('RepoTags',[])]
        if len(matches) != 1: raise ValueError('missing or duplicate expected image tag: '+tag)
        image = matches[0]
        item = parse_image_inspect(json.dumps([image]).encode())
        for key in ('Os','Architecture','Created'):
            if not isinstance(image.get(key),str) or not image[key]: raise ValueError('missing image '+key)
        claimed = data['image_binary_sha256'].get(language)
        if not isinstance(claimed,str) or not re.fullmatch(r'[0-9a-f]{64}',claimed):
            raise ValueError('invalid reported image binary hash')
        item.update(tag=tag,os=image['Os'],architecture=image['Architecture'],created=image['Created'],
                    inspect_command=data['command'],inspected_at_utc=data['inspected_at_utc'],
                    reported_image_binary_sha256=claimed,matches_frozen_binary=claimed==frozen[language]['sha256'],
                    binary_identity_source='caller-supplied extracted-binary hash',build_scope=data['build_scope'])
        result[language] = item
    if result['cpp']['image_id'] == result['go']['image_id']: raise ValueError('image identities must differ')
    return result


def run_command(name, argv, out_root, cwd, overrides, timeout=1800):
    out_root, cwd = Path(out_root), Path(cwd)
    logs = out_root/'commands'
    logs.mkdir(parents=True,exist_ok=True)
    env = os.environ.copy()
    for key,value in overrides.items():
        if value is None: env.pop(key,None)
        else: env[key] = str(value)
    started = time.perf_counter_ns()
    exit_code, error, stdout, stderr = None, None, b'', b''
    try:
        process = subprocess.run(list(map(str,argv)),cwd=cwd,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout)
        exit_code, stdout, stderr = process.returncode, process.stdout, process.stderr
    except subprocess.TimeoutExpired as exc:
        stdout, stderr = exc.stdout or b'', exc.stderr or b''
        error = f'timeout after {timeout} seconds'
    except OSError as exc:
        error = f'{type(exc).__name__}: {exc}'
    wall_seconds = (time.perf_counter_ns()-started)/1e9
    entries = {}
    for suffix, data in (('stdout',stdout),('stderr',stderr)):
        path = logs/f'{name}.{suffix}'
        with path.open('xb') as stream: stream.write(data)
        entries[suffix] = dict(path=path.relative_to(out_root).as_posix(),sha256=digest(data),bytes=len(data))
    return dict(name=name,argv=list(map(str,argv)),cwd=str(cwd),environment_overrides=overrides,
                exit_code=exit_code,passed=exit_code == 0 and error is None,error=error,wall_seconds=wall_seconds,**entries)


def file_record(path):
    path=Path(path).resolve(strict=True)
    if not path.is_file(): raise ValueError('binary is not a regular file: '+str(path))
    raw=path.read_bytes()
    return dict(path=str(path),sha256=digest(raw),size_bytes=len(raw))


def collect(destination, cpp_binary, go_binary, startup_repeats=5, cpp_image_inspect=None, go_image_inspect=None, image_inspect=None, source_commit=None, cpp_source_root=None, cpp_source_commit=None):
    if startup_repeats < 1 or startup_repeats > 100: raise ValueError('startup repeats must be 1..100')
    if source_commit is not None:
        if not re.fullmatch(r'(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})',source_commit):
            raise ValueError('source commit must be a full hexadecimal Git object ID')
        source_commit=source_commit.lower()
    if cpp_source_commit is not None:
        if not re.fullmatch(r'(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})',cpp_source_commit):
            raise ValueError('C++ source commit must be a full hexadecimal Git object ID')
        cpp_source_commit=cpp_source_commit.lower()
    cpp_root=Path(cpp_source_root or ROOT).resolve(strict=True)
    if not (cpp_root/'CMakeLists.txt').is_file() or not (cpp_root/'src').is_dir():
        raise ValueError('C++ source root must contain CMakeLists.txt and src')
    if image_inspect is not None and (cpp_image_inspect is not None or go_image_inspect is not None):
        raise ValueError('choose selected image evidence or individual inspect files')
    frozen = {'cpp':file_record(cpp_binary),'go':file_record(go_binary)}
    if frozen['cpp']['sha256'] == frozen['go']['sha256']: raise ValueError('C++ and Go binary identities must differ')
    dest=Path(destination).resolve()
    dest.mkdir(parents=True,exist_ok=False)
    inventory=source_inventory(ROOT)
    inventory['cpp']=source_inventory(cpp_root)['cpp']
    source_before=source_fingerprint(ROOT)
    cpp_source_before=source_fingerprint(cpp_root)
    from compare_run import cpu_model, read_limit
    manifest=dict(schema_version=1,status='running',started_at_utc=datetime.now(timezone.utc).isoformat(),
                  finished_at_utc=None, source_root=str(ROOT),source_files_sha256=source_before,source_stable=None,
                  cpp_source_root=str(cpp_root),cpp_source_files_sha256=cpp_source_before,cpp_source_stable=None,
                  cpp_source_provenance=dict(declared_commit=cpp_source_commit,verification='caller-declared; not verified against Git',
                    note='C++ inventory, fresh CMake build and core test use this source root. Shared Python suites use the current tree and the freshly built C++ executable.'),
                  source_fingerprint_scope='CMakeLists.txt, Go module files, C++ src/include, Go sources, Python/C++/JSON test files, Python scripts and C++ tools; not the entire repository or historical results.',
                  line_method='Physical: lines; nonblank: lines with non-whitespace; code-bearing: nonblank lexical lines outside comments or in multiline literals, including braces and directives; not AST statements.',
                  inventory=inventory,frozen_binaries=frozen,builds={},tests={},startup={},images={'cpp':None,'go':None},commands={},errors=[],
                  source_provenance=dict(declared_commit=source_commit,git_head=None,git_dirty=None,declared_matches_git=None,
                    note='Declared commit is unverified without Git. Source fingerprints cover only the listed scope. Without Git, the default Go build omits Git VCS metadata and may differ from VCS-stamped builds.'),
                  environment=dict(platform=platform.platform(),python=sys.version,cpu_model=cpu_model(),cpu_count=os.cpu_count(),
                                   cgroup_cpu_max=read_limit('/sys/fs/cgroup/cpu.max'),cgroup_memory_max=read_limit('/sys/fs/cgroup/memory.max'),
                                   runner_image=os.environ.get('PRENTO_RUNNER_IMAGE'),runner_image_source='caller-declared PRENTO_RUNNER_IMAGE',
                                   toolchain_environment={key:os.environ.get(key) for key in ('CC','CXX','CFLAGS','CXXFLAGS','CPPFLAGS','LDFLAGS',
                                                                                             'CGO_ENABLED','GOOS','GOARCH','GOAMD64','GOMAXPROCS','GOGC','GOMEMLIMIT','CMAKE_BUILD_PARALLEL_LEVEL')},
                                   argv=list(sys.argv)))
    def persist():
        tmp=dest/'.engineering.json.tmp';tmp.write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8');os.replace(tmp,dest/'engineering.json')
    def command(name, argv, cwd, overrides=None, timeout=1800, optional=False):
        record=run_command(name,argv,dest,cwd,overrides or {},timeout)
        record['optional']=optional
        manifest['commands'][name]=record
        if not record['passed'] and not optional: manifest['errors'].append(name+': '+(record['error'] or f"exit {record['exit_code']}"))
        persist()
        return record
    def text(record,channel): return (dest/record[channel]['path']).read_text(encoding='utf-8',errors='replace')
    persist()
    try:
        for name,argv in (('go_version',['go','version']),('cmake_version',['cmake','--version']),
                          ('ninja_version',['ninja','--version']),('cxx_version',['c++','--version']),
                          ('git_head',['git','rev-parse','HEAD']),('git_status',['git','status','--porcelain'])):
            record=command(name,argv,ROOT,timeout=30,optional=name.startswith('git_'))
            if name=='git_head' and record['passed']:
                head=text(record,'stdout').strip().lower()
                if re.fullmatch(r'(?:[0-9a-f]{40}|[0-9a-f]{64})',head):
                    manifest['source_provenance']['git_head']=head
                    if source_commit is not None:
                        matches=source_commit==head
                        manifest['source_provenance']['declared_matches_git']=matches
                        if not matches: manifest['errors'].append('declared source commit differs from Git HEAD')
            if name=='git_status' and record['passed']:
                manifest['source_provenance']['git_dirty']=bool(text(record,'stdout').strip())
        if image_inspect is not None:
            try:
                raw=Path(image_inspect).read_bytes();images=parse_selected_images(raw,frozen)
                copy=dest/'image-inspect.json'
                with copy.open('xb') as stream:stream.write(raw)
                evidence=dict(path=copy.relative_to(dest).as_posix(),sha256=digest(raw))
                for item in images.values(): item['evidence']=evidence
                manifest['images']=images
            except (OSError,ValueError,TypeError,KeyError) as exc:
                manifest['errors'].append('selected image inspect: '+str(exc))
            persist()
        for language,path in (('cpp',cpp_image_inspect),('go',go_image_inspect)):
            if path is None: continue
            try:
                raw=Path(path).read_bytes();info=parse_image_inspect(raw)
                copy=dest/f'{language}-image-inspect.json'
                with copy.open('xb') as stream:stream.write(raw)
                info['evidence']=dict(path=copy.relative_to(dest).as_posix(),sha256=digest(raw))
                manifest['images'][language]=info
            except (OSError,ValueError,TypeError) as exc:
                manifest['errors'].append(f'{language} image inspect: {exc}')
            persist()
        clean={'PRENTO_METRICS_DIR':None,'PRENTO_EVENTS_DIR':None,'PRENTO_PROFILE_DIR':None,
               'CFLAGS':None,'CXXFLAGS':None,'CPPFLAGS':None,'LDFLAGS':None,
               'PRENTO_BINARY':None,'PRENTO_CPP_BINARY':None,'PRENTO_GO_BINARY':None,
               'PRENTO_CPP_MT_FIXTURE':None,'PRENTO_CPP_WIRE_FIXTURE':None,'PRENTO_CPP_CLOCK_FIXTURE':None,
               'PRENTO_TEST_ROLE':None,'PRENTO_TEST_PORT':None,'PRENTO_TEST_OUT':None,'PRENTO_LEAK_PROFILE_PROBE':None}
        with tempfile.TemporaryDirectory(prefix='prento-engineering-') as tmp:
            temp=Path(tmp);cpp_build=temp/'cpp-build';go_binary_out=temp/'prento-go'
            goenv=dict(clean,GOFLAGS='',GOEXPERIMENT='',GOTOOLCHAIN='local',GOWORK='off',GOPROXY='off',GOSUMDB='off',
                       GOCACHE=str(temp/'go-cache'),GOMODCACHE=str(temp/'go-mod-cache'))
            go_info=command('go_env',['go','env','GOOS','GOARCH','CGO_ENABLED','GOVERSION','GOFLAGS','GOEXPERIMENT'],ROOT/'go',goenv)
            configure=command('cpp_configure',['cmake','-S',cpp_root,'-B',cpp_build,'-G','Ninja','-DCMAKE_BUILD_TYPE=Release'],cpp_root,clean)
            cpp_build_result=command('cpp_build',['cmake','--build',cpp_build,'--target','prento','--verbose'],ROOT,clean) if configure['passed'] else None
            go_build_result=command('go_build',['go','build','-o',go_binary_out,'./cmd/prento'],ROOT/'go',goenv)
            cpp_app=cpp_build/'prento'
            for language,path,records in (('cpp',cpp_app,[configure,cpp_build_result]),('go',go_binary_out,[go_build_result])):
                ok=all(item is not None and item['passed'] for item in records) and path.is_file()
                entry=dict(passed=ok,wall_seconds=sum(item['wall_seconds'] for item in records) if ok else None,
                           definition='CMake Release configure plus prento target' if language=='cpp' else 'go build with fresh GOCACHE and GOMODCACHE; default build flags',
                           commands=[item['name'] for item in records if item is not None],built_binary=None,matches_frozen=None)
                if ok:
                    artifact=dest/'artifacts'/('prento-cpp' if language=='cpp' else 'prento-go');artifact.parent.mkdir(exist_ok=True)
                    shutil.copyfile(path,artifact);raw=artifact.read_bytes()
                    entry['built_binary']=dict(path=artifact.relative_to(dest).as_posix(),sha256=digest(raw),size_bytes=len(raw))
                    entry['matches_frozen']=entry['built_binary']['sha256']==frozen[language]['sha256']
                manifest['builds'][language]=entry
            persist()
            go_test=command('go_test',['go','test','-json','-count=1','./...'],ROOT/'go',goenv)
            try: go_counts=go_test_summary(text(go_test,'stdout'))
            except (ValueError,json.JSONDecodeError) as exc:
                go_counts=None;manifest['errors'].append('parse go test JSON: '+str(exc))
            manifest['tests']['go']=dict(command='go_test',wall_seconds=go_test['wall_seconds'],passed=go_test['passed'],counts=go_counts,
                                         note='Runs after the fresh Go build, so build cache is partly warm. Top-level Test functions, subtests, fuzz targets and fuzz seed cases are counted separately; no equivalence with C++ assertions implied.')
            core_build=command('cpp_core_build',['cmake','--build',cpp_build,'--target','core-test'],ROOT,clean) if configure['passed'] else None
            if core_build and core_build['passed']:
                core=command('cpp_core_test',[cpp_build/'core-test'],ROOT,clean)
                manifest['tests']['cpp_core']=dict(command='cpp_core_test',wall_seconds=core['wall_seconds'],passed=core['passed'],
                                                  checks=cpp_core_summary(text(core,'stdout'),core['exit_code']),source_root=str(cpp_root))
            else: manifest['tests']['cpp_core']=dict(passed=False,checks=None,reason='core test build unavailable')
            if cpp_app.is_file() and cpp_build_result and cpp_build_result['passed']:
                pyenv=dict(clean,PRENTO_BINARY=str(cpp_app),PRENTO_FAILURE_DIR=str(dest/'python-failures'))
                py=command('cpp_python_tests',[sys.executable,'-m','unittest','discover','-s','tests','-p','test_*.py','-v'],ROOT,pyenv)
                manifest['tests']['cpp_python']=dict(command='cpp_python_tests',wall_seconds=py['wall_seconds'],
                                                    counts=python_test_summary(text(py,'stderr'),py['exit_code']),
                                                    note='Current-tree shared Python unittest methods run against the fresh C++ executable; includes runner/QA tests, skips remain separate.')
            else: manifest['tests']['cpp_python']=dict(passed=False,reason='fresh C++ build unavailable')
            if go_binary_out.is_file() and go_build_result['passed']:
                pyenv=dict(clean,PRENTO_BINARY=str(go_binary_out),PRENTO_FAILURE_DIR=str(dest/'go-python-failures'))
                tests=[]
                for suite in ('test_network.py','test_scheduling.py','test_service_priority.py'):
                    name='go_python_'+suite.removesuffix('.py')
                    py=command(name,[sys.executable,'-m','unittest','discover','-s','tests','-p',suite,'-v'],ROOT,pyenv)
                    tests.append(dict(command=name,wall_seconds=py['wall_seconds'],counts=python_test_summary(text(py,'stderr'),py['exit_code'])))
                manifest['tests']['go_python_process']=tests
            else: manifest['tests']['go_python_process']=dict(passed=False,reason='fresh Go build unavailable')
            persist()
        for language in ('cpp','go'):
            samples=[]
            for i in range(startup_repeats):
                name=f'{language}_help_{i+1}'
                rec=command(name,[frozen[language]['path'],'--help'],ROOT,clean,timeout=30)
                samples.append(dict(command=name,wall_seconds=rec['wall_seconds'] if rec['passed'] else None,passed=rec['passed']))
            manifest['startup'][language]=dict(samples=samples,n=len(samples),
                                               definition='Fresh process --help elapsed wall time; OS cache state uncontrolled, not a cold-cache measurement.')
        for language,path in (('cpp',cpp_binary),('go',go_binary)):
            current=file_record(path)
            if current['sha256'] != frozen[language]['sha256']: manifest['errors'].append(language+' frozen binary changed during measurement')
        source_after=source_fingerprint(ROOT)
        manifest['source_stable']=source_before==source_after
        if not manifest['source_stable']: manifest['errors'].append('source or test inputs changed during measurement')
        manifest['cpp_source_stable']=cpp_source_before==source_fingerprint(cpp_root)
        if not manifest['cpp_source_stable']: manifest['errors'].append('C++ source or test inputs changed during measurement')
        manifest['status']='completed_with_errors' if manifest['errors'] else 'completed'
    except Exception as exc:
        manifest['status']='failed';manifest['errors'].append(f'{type(exc).__name__}: {exc}');raise
    finally:
        manifest['finished_at_utc']=datetime.now(timezone.utc).isoformat();persist()
    return manifest


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cpp-binary',required=True);parser.add_argument('--go-binary',required=True)
    parser.add_argument('--output',required=True);parser.add_argument('--startup-repeats',type=int,default=5)
    parser.add_argument('--cpp-image-inspect');parser.add_argument('--go-image-inspect');parser.add_argument('--image-inspect');parser.add_argument('--source-commit')
    parser.add_argument('--cpp-source-root');parser.add_argument('--cpp-source-commit')
    args=parser.parse_args()
    result=collect(args.output,args.cpp_binary,args.go_binary,args.startup_repeats,args.cpp_image_inspect,args.go_image_inspect,args.image_inspect,args.source_commit,args.cpp_source_root,args.cpp_source_commit)
    print('engineering measurements:',result['status'])
    if result['status'] != 'completed': raise SystemExit(1)


if __name__=='__main__':
    try:main()
    except (OSError,ValueError,KeyError) as error:raise SystemExit(str(error))
