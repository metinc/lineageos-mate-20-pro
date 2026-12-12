#!/usr/bin/env python3
"""Fault-inject extracted ADS ownership, VOS registration and DMA probe functions."""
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
    sources = {}
    pieces = []
    for filename, prefixes in (
        ('AdsCtx.c', ('static VOS_VOID ADS_ReleaseWakeLocks(',
                      'static VOS_UINT32 ADS_InitWakeLocks(',
                      'static VOS_UINT32 ADS_InitResetSem(',
                      'VOS_UINT32 ADS_InitCtx(', 'VOS_INT32 ADS_PlatDevProbe(')),
        ('AdsInit.c', ('VOS_UINT32 ADS_UL_PidInit(',
                       'static VOS_VOID ADS_RnicProcMsg(', 'VOS_UINT32 ADS_UL_FidInit('))):
        row = next(r for r in rows if r['source'].endswith('/' + filename))
        source = build / 'source' / row['source']
        if row['exit_code'] or sha(source) != row['patched_sha256']:
            raise SystemExit('Requires unchanged successful ADS compilation')
        sources[row['source']] = sha(source)
        text = source.read_text(encoding='latin1')
        pieces += [function(text, p) for p in prefixes]
    out.mkdir(parents=True, exist_ok=False)
    extracted = out / 'ads-functions.inc'
    extracted.write_bytes(''.join(pieces).encode('latin1'))
    test = ROOT / 'scripts/tests/ack_ads_startup_test.c'
    compiler = ROOT / 'work/kernel-ack-6.18/prebuilts/clang/host/linux-x86/clang-r584948c/bin/clang'
    results, binaries = [], {}
    for pc5 in (0, 1):
        binary = out / f'startup-{pc5}'
        subprocess.run([str(compiler), '-std=gnu11', '-O1', '-g', '-Wall', '-Wextra',
                        '-Werror', '-Wcast-function-type-strict', '-fsanitize=address,undefined,function',
                        f'-DFEATURE_PC5_DATA_CHANNEL={pc5}', '-I', str(out),
                        str(test), '-o', str(binary)], check=True)
        binaries[str(pc5)] = sha(binary)
        for case in range(12):
            result = subprocess.run([str(binary), str(case)], capture_output=True,
                                    text=True, timeout=10)
            (out / f'case-{pc5}-{case}.log').write_text(result.stdout + result.stderr)
            if result.returncode:
                raise SystemExit(result.stdout + result.stderr)
            results.append(result.stdout.strip())
    args.report.write_text(json.dumps({
        'status': 'ads_startup_checks_passed', 'source_build': str(build.relative_to(ROOT)),
        'commands_sha256': sha(build / 'commands.json'), 'script_sha256': sha(Path(__file__)),
        'sources': sources, 'extracted_sha256': sha(extracted),
        'test_sha256': sha(test), 'compiler_sha256': sha(compiler), 'binaries': binaries,
        'results': results,
        'coverage': ['Four wakeup allocation failures unwind acquired sources.',
                     'Both semaphore failures propagate; DL failure releases the acquired UL semaphore.',
                     'Full context initialization precedes UL reset notification registration.',
                     'Reset registration failure propagates with boot-lifetime resources pinned.',
                     'Repeated initialization rejects without altering state or publishing again.',
                     'Typed RNIC adapter dispatches the same message; all four VOS registration failures propagate.',
                     'DMA-mask setup failure does not publish the device; successful setup publishes it.'],
        'limitations': ['Extracted C with host provider stand-ins and ASan/UBSan/function checks.',
                       'Captured product disables PC5; optional branch has host-only coverage.',
                       'No live DMA, IPF descriptors, interrupt concurrency, firmware exchange or ACK boot.',
                       'Data-path DMA mapping/identity assumptions and partial-startup teardown remain unqualified.']
    }, indent=2) + '\n')
    print(f'Passed {len(results)} ADS startup cases')


if __name__ == '__main__':
    main()
