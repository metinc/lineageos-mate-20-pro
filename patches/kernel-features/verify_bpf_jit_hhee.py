#!/usr/bin/env python3
"""Run extracted HHEE authorization and JIT publication/unwind with host controls."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess


def function(text, name):
    m = re.search(r'(?m)^[A-Za-z_][^;{}]*\b' + re.escape(name) + r'\([^;{}]*\)\s*\{', text)
    assert m, name
    i = text.index('{', m.start()) + 1
    depth = 1
    while depth:
        depth += (text[i] == '{') - (text[i] == '}')
        i += 1
    return text[m.start():i] + '\n'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    tests = Path(__file__).resolve().parent / 'tests'
    work = root / 'work/kernel-bpf-jit-hhee/host-tests'
    work.mkdir(parents=True, exist_ok=True)
    names = ['kernel/module.c', 'include/linux/module.h', 'arch/arm64/net/bpf_jit_comp.c', 'kernel/bpf/core.c']
    module, header, jit, core = [(args.source / n).read_text() for n in names]
    before = root / 'work/kernel-bpf-jit-hhee/before'
    old_module = (before / 'kernel/module.c').read_text()
    # Existing module behavior/token acquisition must stay byte-for-byte intact.
    for f in ['hhee_lkm_update', 'module_enable_ro', 'module_token_init']:
        assert function(module, f) == function(old_module, f), f
    helper = function(module, 'hhee_lkm_text_update')
    stub = function(header, 'hhee_lkm_text_update')
    context = re.search(r'struct jit_ctx \{.*?\n\};', jit, re.S)[0]
    driver = function(jit, 'bpf_int_jit_compile')
    assert driver.index('bpf_flush_icache') < driver.index('set_memory_ro') < driver.index('hhee_lkm_text_update') < driver.index('prog->bpf_func =')
    assert re.search(r'#ifdef CONFIG_HISI_HHEE_TOKEN\s*/\*.*?\*/\s*int hhee_lkm_text_update', module, re.S)
    assert '#include <linux/module.h>' in jit
    auxiliary = '''
static int build_body(struct jit_ctx *ctx) { ctx->idx += 3; return 0; }
static int build_prologue(struct jit_ctx *ctx) { ctx->idx += 2; return 0; }
static void build_epilogue(struct jit_ctx *ctx) { ctx->idx++; }
static int validate_code(struct jit_ctx *ctx) { return 0; }
'''
    common = (tests / 'hhee_jit_host.c').read_text() + '\n' + context + auxiliary
    common += function(core, 'bpf_jit_prog_release_other')
    cases = (tests / 'hhee_jit_cases.c').read_text()
    flags = ['-std=gnu11', '-O1', '-g', '-Wall', '-Wextra', '-Werror', '-Wno-unused-function',
             '-Wno-unused-parameter', '-Wno-misleading-indentation', '-fno-strict-aliasing',
             '-fno-pie', '-no-pie', '-fsanitize=address,undefined', '-fno-omit-frame-pointer']
    runs = []
    def run(label, body, enabled, expect_ok=True):
        path = work / (label + '.c')
        path.write_text(common + ('\n' + helper if enabled else '\n' + stub) + '\n' + body + cases)
        binary = path.with_suffix('')
        cmd = ['cc', *flags, *( ['-DCONFIG_HISI_HHEE_TOKEN=1'] if enabled else [] ), str(path), '-o', str(binary)]
        p = subprocess.run(cmd, text=True, capture_output=True)
        assert p.returncode == 0, p.stdout + p.stderr
        p = subprocess.run([str(binary)], text=True, capture_output=True, timeout=20,
                           env={**os.environ, 'ASAN_OPTIONS': 'detect_leaks=0'})
        runs.append({'name': label, 'compiler_argv': cmd, 'returncode': p.returncode,
                     'stdout': p.stdout, 'stderr': p.stderr, 'expected_pass': expect_ok})
        assert (p.returncode == 0) == expect_ok, runs[-1]
    run('token-enabled', driver, True)
    run('token-disabled', driver, False)
    # Negative controls must fail the assertions without any real kernel execution.
    original_helper = helper
    helper = helper.replace('return -EACCES;', 'return 0;')
    run('mutation-ignore-hvc-rejection', driver, True, False)
    helper = original_helper
    early = driver.replace('\terr = set_memory_ro', '\tprog->bpf_func = (void *)ctx.image;\n\terr = set_memory_ro')
    run('mutation-early-publication', early, True, False)
    broken = driver.replace('\t\tbpf_jit_binary_free(header);\n\t\tprog = orig_prog;\n\t\tgoto out_off;\n\t}\n\tprog->bpf_func', '\t\tprog = orig_prog;\n\t\tgoto out_off;\n\t}\n\tprog->bpf_func')
    assert broken != driver
    run('mutation-leak-after-finalization-error', broken, True, False)
    report = {'status': 'host_hhee_jit_checks_passed', 'created_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
              'source_sha256': {n: sha(args.source / n) for n in names},
              'test_sha256': {str(p.relative_to(root)): sha(p) for p in [Path(__file__), tests/'hhee_jit_host.c', tests/'hhee_jit_cases.c']},
              'runs': runs, 'extracted_functions': ['hhee_lkm_text_update', 'bpf_int_jit_compile', 'bpf_jit_prog_release_other'],
              'unchanged_module_functions': ['hhee_lkm_update', 'module_enable_ro', 'module_token_init'],
              'sanitizers': ['address', 'undefined'], 'leak_sanitizer': False,
              'limitations': ['LeakSanitizer cannot inspect sandbox processes; allocation/free balance is checked by explicit controlled counters.',
                             'HVC, page-permission calls, allocation and emitter helpers are controlled host substitutes; no Huawei EL2 execution.',
                             'Actual JIT driver and shared-aux clone release code are executed, but the ISA emitter and real verifier are separate tests.',
                             'A partially applied EL2 authorization failure cannot be modeled from public interfaces; cleanup follows the existing module/JIT vfree path without inventing an unregister HVC.']}
    args.report.write_text(json.dumps(report, indent=2) + '\n')
    print(report['status'])
    print(runs[0]['stdout'].strip(), runs[1]['stdout'].strip())


if __name__ == '__main__':
    main()
