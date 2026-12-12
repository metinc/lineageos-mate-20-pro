#!/usr/bin/env python3
"""Fault-inject extracted network-manager publication and message reads."""
import argparse
import json
from pathlib import Path
import subprocess
from build_ack_modem_rnic_check import ROOT, sha
from test_ack_appvcom_startup import function


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('build', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--report', required=True, type=Path)
    args = parser.parse_args()
    build, out = args.build.resolve(), args.output.resolve()
    if not out.is_relative_to(ROOT / 'work'):
        parser.error('outputs must remain in work/')
    rows = json.loads((build / 'commands.json').read_text())
    row = next(r for r in rows if r['source'].endswith('/NetMgrCtrlVcom.c'))
    source = build / 'source' / row['source']
    if row['exit_code'] or sha(source) != row['patched_sha256']:
        raise SystemExit('Requires unchanged compiled network-manager source')
    out.mkdir(parents=True, exist_ok=False)
    inc = out / 'nmctrl-functions.inc'
    text = source.read_text(encoding='latin1')
    inc.write_bytes(''.join(function(text, prefix) for prefix in (
        'int NM_CTRL_Open(', 'static int NM_CTRL_Read_List_Entry(',
        'ssize_t NM_CTRL_Read(', 'int __init NM_CTRL_Init(')).encode('latin1'))
    compiler = ROOT / 'work/kernel-ack-6.18/prebuilts/clang/host/linux-x86/clang-r584948c/bin/clang'
    test = ROOT / 'scripts/tests/ack_nmctrl_test.c'
    binary = out / 'test'
    subprocess.run([str(compiler), '-std=gnu11', '-O1', '-g', '-Wall', '-Wextra',
                    '-Werror', '-Wno-unused-parameter', '-fsanitize=address,undefined',
                    '-I', str(out), str(test), '-o', str(binary)], check=True)
    results = []
    for case in range(6):
        run = subprocess.run([str(binary), str(case)], capture_output=True, text=True, timeout=10)
        (out / f'case-{case}.log').write_text(run.stdout + run.stderr)
        if run.returncode:
            raise SystemExit(run.stdout + run.stderr)
        results.append(run.stdout.strip())
    args.report.write_text(json.dumps({
        'status': 'nmctrl_publication_failure_and_read_checks_passed',
        'patched_source_sha256': sha(source), 'extracted_sha256': sha(inc),
        'test_sha256': sha(test), 'binary_sha256': sha(binary), 'compiler_sha256': sha(compiler),
        'results': results,
        'coverage': ['All five startup failures unwind registration/allocation; early and delayed opens reject until readiness.',
                     'Queues, mutex and waitqueue precede publication; failed retry rejects and successful retry is idempotent.',
                     'Zero/small buffers and copy faults preserve messages; successful reads consume exactly one message.',
                     'Available nonblocking reads succeed; empty nonblocking reads return EAGAIN; blocking reads wait.',
                     'Host stand-ins for kernel APIs/refcounts, with ASan/UBSan and leak detection.'],
        'limitations': ['No live VFS concurrency, firmware transport or Android network-manager traffic.',
                        'Successful startup is boot lifetime; teardown in the harness is test-only.']}, indent=2) + '\n')
    print('nmctrl_publication_failure_and_read_checks_passed')


if __name__ == '__main__':
    main()
