#!/usr/bin/env python3
"""Exercise the actual bounded observer with sanitizers; never uses a device."""
import argparse
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[5]
WORK = ROOT / 'work/kernel-ack-6.18'
TESTS = Path(__file__).resolve().parent
FILES = [
    'include/linux/lya-mm-isolation.h', 'arch/arm64/mm/lya-mm-isolation.c',
    'arch/arm64/mm/Makefile', 'arch/arm64/mm/context.c',
    'arch/arm64/mm/fault.c', 'kernel/fork.c', 'mm/mmap.c', 'mm/memory.c',
]
PATCH = 'patches/kernel-ack/0019-lya-bounded-first-fork-mm-isolation-trace.patch'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', type=Path, default=WORK/'usb2-mm-trace/host-tests')
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    source = WORK/'lya-kernel'
    historical = WORK/'usb2-fault-boot/sources-at-test'
    baseline_series = json.loads((historical/'patches/kernel-ack/series.json').read_text())
    baseline_inputs = json.loads((WORK/'usb2-fault-boot/verification-inputs.json').read_text())
    assert sha(historical/'patches/kernel-ack/series.json') == baseline_inputs['series_sha256']
    series = json.loads((ROOT/'patches/kernel-ack/series.json').read_text())
    assert len(series['patches']) == 19 and len(series['expected_files']) == 73
    assert series['patches'][:18] == baseline_series['patches']
    assert series['patches'][18] == {'path': PATCH, 'sha256': sha(ROOT/PATCH)}
    assert series['copies'] == baseline_series['copies']
    assert series['generated_files'] == baseline_series['generated_files']
    assert set(series['expected_files']) == set(baseline_series['expected_files']) | set(FILES)
    assert all(series['expected_files'][name] == digest for name, digest in
               baseline_series['expected_files'].items() if name not in FILES)
    for name in FILES:
        assert sha(source/name) == series['expected_files'][name], name

    baselines = {}
    for name in FILES[2:]:
        if name in baseline_series['expected_files']:
            before = (historical/'patched-kernel'/name).read_bytes()
            assert hashlib.sha256(before).hexdigest() == baseline_series['expected_files'][name]
        else:
            before = subprocess.check_output(['git', '-C', str(WORK/'common'),
                                               'show', series['base_commit']+':'+name])
        baselines[name] = before
        changes = difflib.SequenceMatcher(None, before.decode().splitlines(True),
                                         (source/name).read_text().splitlines(True)).get_opcodes()
        assert all(kind in ('equal', 'insert') for kind, *_ in changes), name
    with tempfile.TemporaryDirectory(prefix='lya-mm-patch-') as directory:
        tree = Path(directory)
        for name, data in baselines.items():
            (tree/name).parent.mkdir(parents=True, exist_ok=True)
            (tree/name).write_bytes(data)
        subprocess.run(['git', 'apply', '--check', str(ROOT/PATCH)], cwd=tree, check=True)
        subprocess.run(['git', 'apply', str(ROOT/PATCH)], cwd=tree, check=True)
        assert all((tree/name).read_bytes() == (source/name).read_bytes() for name in FILES)

    core = source/FILES[1]
    header = source/FILES[0]
    for forbidden in ['write_sysreg(', 'write_sysreg_s(', 'set_pte(', 'set_pte_at(',
                      'flush_tlb_', 'force_sig', 'copy_to_user(', 'mmap_write_lock(']:
        assert forbidden not in core.read_text(), forbidden
    strip = lambda text: re.sub(r'^#include[^\n]*\n', '', text, flags=re.M)
    unit = ('#define CONFIG_HUAWEI_LYA_DIAG 1\n'+(TESTS/'mock-core.h').read_text()+
            strip(header.read_text())+strip(core.read_text())+(TESTS/'test-core.c').read_text())
    (out/'core.c').write_text(unit)
    subprocess.run(['cc', '-std=gnu11', '-O1', '-g', '-Wall', '-Wextra', '-Werror',
                    '-fsanitize=address,undefined', '-fno-omit-frame-pointer',
                    str(out/'core.c'), '-o', str(out/'core')], check=True)
    run = subprocess.run([str(out/'core')], check=True, text=True, capture_output=True,
                         env={**os.environ, 'ASAN_OPTIONS': 'detect_leaks=0'})
    (out/'stdout.txt').write_text(run.stdout+run.stderr)
    stub = ('#include <stdbool.h>\ntypedef unsigned long long u64;\n'+strip(header.read_text())+
            '\nint main(void) { lya_mm_iso_clone_begin(0); lya_mm_iso_clone_end(); '
            'lya_mm_iso_fork(0,0,LYA_ISO_FORK_ATTACH); '
            'lya_mm_iso_switch(0,0,0,0,0,0,0,LYA_ISO_SWITCH_BEFORE); '
            'lya_mm_iso_wp(0,0,0,0,0,LYA_ISO_WP_BEGIN); lya_mm_iso_dump(); '
            'return lya_mm_iso_tracks(0,0) || lya_mm_iso_range(0,0,1); }\n')
    (out/'stubs.c').write_text(stub)
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Werror', str(out/'stubs.c'),
                    '-o', str(out/'stubs')], check=True)
    subprocess.run([str(out/'stubs')], check=True)
    report = {
        'status': 'passed_actual_core_mock', 'stdout': run.stdout.strip(),
        'source': FILES[1], 'source_sha256': sha(core), 'header_sha256': sha(header),
        'test_root': str(TESTS.relative_to(ROOT)),
        'test_inputs': {p.name: sha(p) for p in [Path(__file__), TESTS/'mock-core.h', TESTS/'test-core.c']},
        'no_device_or_kernel_execution': True, 'sanitizers': ['address', 'undefined'],
        'compiler_flags': ['-O1', '-Wall', '-Wextra', '-Werror'],
        'explicit_assertions': int(re.search(r'passed (\d+) assertions', run.stdout).group(1)),
        'source_forbidden_mutation_check': True, 'disabled_config_stubs_compile_and_run': True,
        'fork_and_makefile_base_equivalence_after_removing_hooks': True,
        'integration_files': {name: sha(source/name) for name in FILES},
        'baseline_files': {name: hashlib.sha256(data).hexdigest() for name, data in baselines.items()},
        'patch': PATCH, 'patch_sha256': sha(ROOT/PATCH),
        'patch_application_matches_all8_sources': True,
        'all_original_statements_preserved_by_insert_only_patch': True,
        'prior18_patches_and_other_sources_unchanged': True,
        'limits': ['Mocks validate ownership, locking and bounds; real page tables and CPU ordering require system tests.',
                   'Instrumentation can change timing and ordering; successful boot alone is not a fix.'],
    }
    text = json.dumps(report, indent=2)+'\n'
    (out/'report.json').write_text(text)
    (ROOT/'reports/kernel-ack-usb2-mm-trace-host-tests.json').write_text(text)
    print(run.stdout.strip())
    print(out/'report.json')


if __name__ == '__main__':
    main()
