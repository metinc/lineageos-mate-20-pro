#!/usr/bin/env python3
"""Check extracted ADS NV fallback and downlink callback activation ordering."""
import argparse
import json
from pathlib import Path
import re
import resource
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
    sources, pieces = {}, []
    for filename, prefixes in (
        ('AdsCtx.c', ('static VOS_VOID ADS_InitUlAssemCfg(', 'VOS_VOID ADS_DL_SndEvent(')),
        ('AdsDownLink.c', ('VOS_UINT32 ADS_DL_AllocMemForAdq(',)),
        ('AdsInit.c', ('VOS_UINT32 ADS_DL_IsReady(', 'static VOS_VOID ADS_DL_KickPending(', 'static VOS_VOID ADS_DL_SetTaskReady(',
                       'static VOS_INT32 ADS_DL_RxReady(', 'static VOS_INT32 ADS_DL_AdqReady(',
                       'static VOS_INT ADS_DL_ResetNotify(', 'VOS_UINT32 ADS_DL_PidInit(',
                       'VOS_UINT32 ADS_DL_FidInit('))):
        row = next(r for r in rows if r['source'].endswith('/' + filename))
        source = build / 'source' / row['source']
        if row['exit_code'] or sha(source) != row['patched_sha256']:
            raise SystemExit('Requires unchanged successful ADS compilation')
        sources[row['source']] = sha(source)
        text = source.read_text(encoding='latin1')
        pieces += [function(text, p) for p in prefixes]
    headers, typedefs = {}, {}
    for name in ('acore_nv_stru_gucnas.h', 'AdsCtx.h'):
        path = next((build / 'source').rglob(name))
        headers[str(path.relative_to(build / 'source'))] = sha(path)
        for match in re.finditer(r'typedef struct(?:\s+\w+)?\s*\{(?:(?!typedef struct).)*?}\s*(\w+)\s*;',
                                 path.read_text(encoding='latin1'), re.S):
            typedefs[match[1]] = match[0]
    types = ('ADS_UL_WATER_MARK_LEVEL_STRU', 'ADS_UL_THRESHOLD_LEVEL_STRU',
             'ADS_NV_DYNAMIC_THRESHOLD_STRU', 'ADS_UL_THRESHOLD_STAT_STRU', 'ADS_UL_DYNAMIC_ASSEM_INFO_STRU')
    out.mkdir(parents=True, exist_ok=False)
    extracted, types_file = out / 'ads-initialization.inc', out / 'ads-types.inc'
    extracted.write_bytes(''.join(pieces).encode('latin1'))
    types_file.write_bytes('\n'.join(typedefs[name] for name in types).encode('latin1'))
    test = ROOT / 'scripts/tests/ack_ads_initialization_test.c'
    compiler = ROOT / 'work/kernel-ack-6.18/prebuilts/clang/host/linux-x86/clang-r584948c/bin/clang'
    binary = out / 'initialization'
    cmd = [str(compiler), '-std=gnu11', '-O1', '-g', '-Wall', '-Wextra', '-Werror',
           '-Wcast-function-type-strict', '-fsanitize=address,undefined,function',
           '-I', str(out), str(test), '-o', str(binary)]
    subprocess.run(cmd, check=True)
    results = []
    for fault in range(9):
        for order in (0, 1):
            result = subprocess.run([str(binary), str(fault), str(order)], capture_output=True,
                                    text=True, timeout=10)
            (out / f'case-{fault}-{order}.log').write_text(result.stdout + result.stderr)
            if result.returncode:
                raise SystemExit(result.stdout + result.stderr)
            results.append(result.stdout.strip())
    binary_sha = sha(binary)
    # Restore the previous unconditional copy after a failed NV read. The same
    # functional check must reject it, rather than merely matching the port.
    original_text = extracted.read_bytes()
    mutant_text = original_text.replace(b'    else\n    {\n', b'    {\n', 1)
    if mutant_text == original_text:
        raise SystemExit('NV negative-control edit did not match')
    mutant = out / 'negative-control'
    mutant.mkdir()
    (mutant / extracted.name).write_bytes(mutant_text)
    (mutant / types_file.name).write_bytes(types_file.read_bytes())
    mutant_binary = mutant / 'initialization'
    mutant_cmd = [part.replace(str(out), str(mutant)) for part in cmd]
    subprocess.run(mutant_cmd, check=True)
    result = subprocess.run([str(mutant_binary), '0', '0'], capture_output=True, text=True,
                            timeout=10, preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_CORE, (0, 0)))
    (mutant / 'run.log').write_text(result.stdout + result.stderr)
    if result.returncode != -6 or 'check_nv' not in result.stderr:
        raise SystemExit('Previous NV overwrite behavior was not rejected by the expected assertion')
    args.report.write_text(json.dumps({
        'status': 'ads_nv_and_downlink_initialization_checks_passed',
        'source_build': str(build.relative_to(ROOT)), 'commands_sha256': sha(build / 'commands.json'),
        'script_sha256': sha(Path(__file__)), 'sources': sources, 'headers': headers,
        'extracted_sha256': sha(extracted), 'typedefs_sha256': sha(types_file),
        'test_sha256': sha(test), 'compiler_sha256': sha(compiler), 'binary_sha256': binary_sha,
        'results': results, 'nv_cases': 6, 'downlink_cases': len(results),
        'negative_control': {'status': 'previous_nv_overwrite_rejected',
                             'source_sha256': sha(mutant / extracted.name),
                             'binary_sha256': sha(mutant_binary), 'exit_code': result.returncode,
                             'log_sha256': sha(mutant / 'run.log')},
        'coverage': ['Failed and partially written NV reads preserve fallback values; successful active/inactive settings and timer counts are retained.',
                     'FID setup publishes no IPF callbacks or queue buffers.',
                     'UL readiness and DMA-device prerequisites precede the downlink initialization attempt.',
                     'Reset registration, queue query, partial/zero queue population and IPF registration failures propagate.',
                     'Callbacks remain inert during registration and after partial startup failure.',
                     'Failed initial queue population arms no retry timer; active runtime refill retains the timer retry.',
                     'Successful activation forwards callback arguments and results; repeated PID initialization makes no changes.',
                     'Pending work is signaled whether task readiness precedes or follows PID readiness.'],
        'limitations': ['Extracted production C and typedefs with host provider stand-ins, not live IRQ or SMP concurrency.',
                       'Host acquire/release stand-ins check ordering logic only; production uses kernel memory-order primitives.',
                       'No real DMA mapping, descriptor programming, NV provider, modem reset or device boot.',
                       'Partial callback/descriptor ownership remains pinned until reboot; dynamic teardown is unqualified.']
    }, indent=2) + '\n')
    print('Passed 6 NV cases and 18 downlink ordering cases; previous NV overwrite rejected')


if __name__ == '__main__':
    main()
