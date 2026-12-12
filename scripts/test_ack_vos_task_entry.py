#!/usr/bin/env python3
"""Check the real VOS task-registration API and all four source callback types."""
import argparse
import json
from pathlib import Path
import re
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
        parser.error('outputs must remain in work/')
    rows = json.loads((build / 'commands.json').read_text())
    row = next(r for r in rows if r['source'].endswith('/vos_Id.c'))
    source = build / 'source' / row['source']
    if row['exit_code'] or sha(source) != row['patched_sha256']:
        raise SystemExit('Requires unchanged compiled VOS task registration')
    modem = build / 'source/drivers/hisi/modem'
    task = modem / 'include/oam/gu/comm/osa/v_task.h'
    api = modem / 'include/oam/gu/comm/osa/vos_Id.h'
    typedef = re.search(r'typedef VOS_VOID\s*\(\s*\*\s*VOS_TASK_ENTRY_TYPE\s*\).*?;', task.read_text(encoding='latin1'), re.S)[0]
    declaration = re.search(r'VOS_UINT32 VOS_RegisterMsgTaskEntry\([^;]+;', api.read_text(encoding='latin1'))[0]
    entries = (
        ('ps/comm/comm/acore/NFEXT/NetfilterExCtrl.c', 'NFExt_FidTask'),
        ('ps/comm/comm/acore/PPP/Src/ppp_init.c', 'APP_PPP_FidTask'),
        ('tafnew/acore/ads/src/AdsInit.c', 'ADS_UL_FidTask'),
        ('tafnew/acore/ads/src/AdsInit.c', 'ADS_DL_FidTask'))
    prototypes, inputs = [], {str(p.relative_to(ROOT)): sha(p) for p in (source, task, api)}
    for relative, name in entries:
        path = modem / relative
        text = path.read_text(encoding='latin1')
        definition = function(text, 'VOS_VOID ' + name + '(')
        signature = definition[:definition.index('{')].strip()
        assert re.search(r'VOS_RegisterMsgTaskEntry\(\w+,\s*' + name + r'\)', text)
        prototypes += [signature + ';',
            f'_Static_assert(__builtin_types_compatible_p(__typeof__(&{name}), VOS_TASK_ENTRY_TYPE), "{name}");']
        inputs[str(path.relative_to(ROOT))] = sha(path)
    out.mkdir(parents=True, exist_ok=False)
    inc = out / 'vos-task-entry.inc'
    inc.write_text(typedef + '\n' + declaration + '\n' + '\n'.join(prototypes) + '\n' +
                   function(source.read_text(encoding='latin1'), 'MODULE_EXPORTED VOS_UINT32 VOS_RegisterMsgTaskEntry('))
    compiler = ROOT / 'work/kernel-ack-6.18/prebuilts/clang/host/linux-x86/clang-r584948c/bin/clang'
    test = ROOT / 'scripts/tests/ack_vos_task_entry_test.c'
    binary = out / 'test'
    subprocess.run([str(compiler), '-std=gnu11', '-O1', '-g', '-Wall', '-Wextra', '-Werror',
                    '-Wcast-function-type-strict', '-fsanitize=address,undefined,function',
                    '-I', str(out), str(test), '-o', str(binary)], check=True)
    run = subprocess.run([str(binary)], capture_output=True, text=True, timeout=10)
    (out / 'run.log').write_text(run.stdout + run.stderr)
    if run.returncode:
        raise SystemExit(run.stdout + run.stderr)
    args.report.write_text(json.dumps({
        'status': 'vos_task_callback_types_and_registration_passed',
        'sources_sha256': inputs, 'extracted_sha256': sha(inc), 'test_sha256': sha(test),
        'compiler_sha256': sha(compiler), 'binary_sha256': sha(binary),
        'source_callbacks_checked': [name for _, name in entries], 'result': run.stdout.strip(),
        'coverage': ['Actual task-entry typedef, API declaration and registration function are extracted from the compiled source tree.',
                     'All four caller definitions match the four-argument task type without casts.',
                     'Valid registration/invocation carries four distinct arguments; null and out-of-range FIDs reject without replacing entries.',
                     'Host ASan/UBSan/function-type sanitizer and strict function-pointer cast diagnostics.'],
        'limitations': ['No live kernel task scheduling, ICC mailbox, DMA mapping or modem boot.',
                        'The selected VOS runtime objects compile, but legacy task deletion and partial-startup teardown remain unqualified.']}, indent=2) + '\n')
    print(run.stdout.strip())


if __name__ == '__main__':
    main()
