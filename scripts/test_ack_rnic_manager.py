#!/usr/bin/env python3
"""Fault-inject extracted RNIC startup and dial reset with host provider stand-ins."""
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
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    build, out = args.build.resolve(), args.output.resolve()
    if not out.is_relative_to(ROOT / 'work'):
        parser.error('test outputs must remain under work/')
    rows = json.loads((build / 'commands.json').read_text())
    row = next(r for r in rows if r['source'].endswith('/RnicMain.c'))
    source = build / 'source' / row['source']
    if row['exit_code'] or sha(source) != row['patched_sha256']:
        raise SystemExit('Requires unchanged successful RNIC manager compilation')
    text = source.read_text(encoding='latin1')
    prefixes = ('static VOS_UINT32 RNIC_InitResetSem(VOS_VOID)\n{',
                'VOS_VOID RNIC_InitOnDemandDialInfo(',
                'static VOS_UINT32 RNIC_InitCtx(', 'VOS_UINT32 RNIC_PidInit (')
    out.mkdir(parents=True, exist_ok=False)
    extracted = out / 'rnic-functions.inc'
    extracted.write_bytes(''.join(function(text, p) for p in prefixes).encode('latin1'))
    test = ROOT / 'scripts/tests/ack_rnic_manager_test.c'
    compiler = ROOT / 'work/kernel-ack-6.18/prebuilts/clang/host/linux-x86/clang-r584948c/bin/clang'
    results = []
    binaries = {}
    for mode in (0, 1):
        binary = out / f'startup-{mode}'
        subprocess.run([str(compiler), '-std=gnu11', '-O1', '-g', '-Wall', '-Wextra',
                        '-Werror', '-fsanitize=address,undefined',
                        f'-DFEATURE_DELAY_MODEM_INIT={mode}', '-I', str(out),
                        str(test), '-o', str(binary)], check=True)
        binaries[str(mode)] = sha(binary)
        for case in range(6):
            result = subprocess.run([str(binary), str(case)], capture_output=True,
                                    text=True, timeout=10)
            (out / f'case-{mode}-{case}.log').write_text(result.stdout + result.stderr)
            if result.returncode:
                raise SystemExit(result.stdout + result.stderr)
            results.append(result.stdout.strip())
    args.report.write_text(json.dumps({
        'status': 'rnic_manager_startup_checks_passed',
        'source_build': str(build.relative_to(ROOT)),
        'commands_sha256': sha(build / 'commands.json'),
        'script_sha256': sha(Path(__file__)),
        'source_sha256': sha(source), 'extracted_sha256': sha(extracted),
        'test_sha256': sha(test), 'compiler_sha256': sha(compiler), 'binaries': binaries,
        'results': results,
        'coverage': ['Both delay-init branches; wakeup allocation and semaphore failures.',
                     'Netdev, proc and reset-registration failures propagate.',
                     'Context initialized before synchronous callback publication.',
                     'Retry rejected without changing context or repeating publication.',
                     'Repeated dial resets retain wakeup owner; semaphore failure releases it.'],
        'limitations': ['Host provider stand-ins with ASan/UBSan; no kernel concurrency or modem firmware.',
                       'Successful ownership is boot lifetime. Partial netdev/proc/callback teardown is unqualified.',
                       'Compiled product uses delayed init; alternate branch is host-tested only.']
    }, indent=2) + '\n')
    print(f'Passed {len(results)} RNIC startup cases')


if __name__ == '__main__':
    main()
