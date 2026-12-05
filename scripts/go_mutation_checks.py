#!/usr/bin/env python3
"""Exercise five tagged Go mutants in isolated copies; never modify source.

The unmodified targeted tests must pass. Each mutant must compile and be
rejected by its designated behavioral assertion, not a panic or timeout.
"""
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError('mutation site missing or ambiguous: ' + repr(old))
    return source.replace(old, new, 1)


def validate_failure(code, output, test, assertion):
    if (code != 1 or '--- FAIL: ' + test not in output or assertion not in output
            or re.search(r'(?m)^(?:panic:|fatal error:)', output)
            or '[build failed]' in output or 'test timed out' in output):
        raise ValueError('mutant did not fail the intended assertion cleanly')


def validate_baseline(code, output, test):
    if code != 0 or '--- PASS: ' + test + ' ' not in output:
        raise ValueError('unmodified targeted test did not pass')


def run(command, cwd):
    result = subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=45)
    return result.returncode, result.stdout + result.stderr


def main():
    go = os.environ.get('GO', 'go')
    admission = '^TestCollectorNetworkSchedulingOrder$/^admission$/^push$/^priority$'
    service = '^TestCollectorNetworkSchedulingOrder$/^service$/^push$/^priority$'
    credit = '^TestCreditWithheldUntilReservationReleased$'
    quota = '^TestMutationBulkOpportunity$'

    grant = '''\tif h.Credit {
\t\tgrant := h
\t\tgrant.Type = wire.Grant
\t\tif writeHeader(c, grant, s.cfg.Timeout) != nil {
\t\t\treturn false, false
\t\t}
\t}
'''
    early_grant = '''\t\tif h.Credit {
\t\t\tgrant := h
\t\t\tgrant.Type = wire.Grant
\t\t\tif writeHeader(c, grant, s.cfg.Timeout) != nil {
\t\t\t\treturn
\t\t\t}
\t\t}
'''
    # Return the prematurely released bytes to accounting after backend
    # processing, so cleanup does not underflow or mask the intended failure.
    early_release = '''\ts.gate.mu.Lock()
\ts.gate.reserved -= item.Bytes
\ts.gate.notify()
\ts.gate.mu.Unlock()
\tsuccess := s.forward(ctx, h, body)
\ts.gate.mu.Lock()
\ts.gate.reserved += item.Bytes
\ts.gate.mu.Unlock()
\treturn true, success'''

    # Each tuple contains one test with a known, defect-specific assertion.
    mutants = [
        ('mut_admission_priority', 'gate.go', admission, 'TestCollectorNetworkSchedulingOrder', 'backend order got 2, want 3',
         [('admission: selector{priority: priority, quota: quota}', 'admission: selector{priority: false, quota: quota}')]),
        ('mut_service_priority', 'gate.go', service, 'TestCollectorNetworkSchedulingOrder', 'backend order got 2, want 3',
         [('service: selector{priority: priority, quota: quota}', 'service: selector{priority: false, quota: quota}')]),
        ('mut_premature_grant', 'server.go', credit, 'TestCreditWithheldUntilReservationReleased', 'grant issued while reservation was held',
         [(grant, ''), ('\t\tacquireCtx, cancel := context.WithTimeout(ctx, s.cfg.Timeout)', early_grant + '\t\tacquireCtx, cancel := context.WithTimeout(ctx, s.cfg.Timeout)')]),
        ('mut_bulk_quota', 'gate.go', quota, 'TestMutationBulkOpportunity', 'bulk opportunity missing',
         [('\tif s.streak >= s.quota && bulk >= 0 {\n\t\treturn bulk\n\t}\n', '')]),
        ('mut_early_release', 'server.go', credit, 'TestCreditWithheldUntilReservationReleased', 'grant issued while reservation was held',
         [('\treturn true, s.forward(ctx, h, body)', early_release)]),
    ]

    # Check the actual checkout before trying any deliberately broken code.
    baselines = [(admission, 'TestCollectorNetworkSchedulingOrder/admission/push/priority'),
                 (service, 'TestCollectorNetworkSchedulingOrder/service/push/priority'),
                 (credit, 'TestCreditWithheldUntilReservationReleased'),
                 (quota, 'TestMutationBulkOpportunity')]
    for pattern, test in baselines:
        command = [go, 'test', '-v', '-count=1', '-timeout=20s', '-run', pattern, './internal/collector']
        code, output = run(command, ROOT / 'go')
        try:
            validate_baseline(code, output, test)
        except ValueError as error:
            raise RuntimeError(str(error) + ': ' + pattern + '\n' + output) from error
        print('baseline passed:', pattern, flush=True)

    with tempfile.TemporaryDirectory(prefix='prento-go-mutations-') as tmp:
        for tag, filename, pattern, test, assertion, replacements in mutants:
            module = Path(tmp) / tag
            shutil.copytree(ROOT / 'go', module)
            path = module / 'internal' / 'collector' / filename
            original = path.read_text(encoding='utf-8')
            changed = original
            for old, new in replacements:
                changed = replace_once(changed, old, new)
            path.write_text('//go:build !' + tag + '\n\n' + original, encoding='utf-8')
            path.with_name(path.stem + '_mutated.go').write_text('//go:build ' + tag + '\n\n' + changed, encoding='utf-8')
            compile_cmd = [go, 'test', '-tags=' + tag, '-run=^$', './internal/collector']
            code, output = run(compile_cmd, module)
            if code != 0:
                raise RuntimeError(tag + ' failed to compile:\n' + output)
            command = [go, 'test', '-tags=' + tag, '-count=1', '-timeout=20s', '-run', pattern, './internal/collector']
            code, output = run(command, module)
            try:
                validate_failure(code, output, test, assertion)
            except ValueError as error:
                raise RuntimeError(tag + ': ' + str(error) + '\n' + output) from error
            print(tag + ': caught by ' + test + ': ' + assertion, flush=True)
    print('All five tagged mutations were rejected for the expected reason; source unchanged.')


if __name__ == '__main__':
    main()
