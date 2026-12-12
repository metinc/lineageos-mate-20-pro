#!/usr/bin/env python3
"""Check actual JIT resource, clone and symbol-lifetime code with host stubs."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile


def function(text, name):
    m = re.search(r'(?m)^[A-Za-z_][^;{}]*\b' + re.escape(name) + r'\([^;{}]*\)\s*\{', text)
    assert m, name
    i = text.index('{', m.start()) + 1
    depth = 1
    while depth:
        depth += (text[i] == '{') - (text[i] == '}')
        i += 1
    return text[m.start():i] + '\n'


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--source', required=True, type=Path)
    ap.add_argument('--report', required=True, type=Path)
    args = ap.parse_args()
    tests = Path(__file__).resolve().parent / 'tests'
    core = (args.source / 'kernel/bpf/core.c').read_text()
    syscall = (args.source / 'kernel/bpf/syscall.c').read_text()
    header = (args.source / 'include/linux/filter.h').read_text()
    net_sysctl = (args.source / 'net/core/sysctl_net_core.c').read_text()
    sysctl = (args.source / 'kernel/sysctl.c').read_text()
    kallsyms = (args.source / 'kernel/kallsyms.c').read_text()
    load = function(syscall, 'bpf_prog_load')
    assert load.index('kallsyms_allowed = capable(CAP_SYS_ADMIN)') < load.index('bpf_check(')
    assert load.index('bpf_object_alloc_id') < load.index('bpf_prog_kallsyms_add') < load.index('bpf_prog_new_fd')
    put = function(syscall, 'bpf_prog_put')
    assert put.index('bpf_prog_kallsyms_del') < put.index('call_rcu')
    out = '\n'.join(re.findall(r'^(?:int bpf_jit_(?:harden|kallsyms)|long bpf_jit_limit(?:_max)?)[^\n]*;', core, re.M)) + '\n'
    out += 'static atomic_long_t bpf_jit_current;\n'
    out += 'static DEFINE_SPINLOCK(bpf_kallsyms_lock);\nstatic LIST_HEAD(bpf_kallsyms);\n'
    out += function(header, 'bpf_jit_kallsyms_enabled')
    syscall_functions = ['__bpf_prog_charge', '__bpf_prog_uncharge', 'bpf_prog_charge_memlock', 'bpf_prog_uncharge_memlock']
    out += '\n'.join(function(syscall, f) for f in syscall_functions)
    core_functions = ['bpf_prog_alloc', 'bpf_prog_realloc', '__bpf_prog_free',
        'bpf_prog_clone_create', 'bpf_prog_clone_free', 'bpf_jit_prog_release_other',
        'bpf_ksym_start', 'bpf_ksym_less', 'bpf_ksym_comp']
    out += '\n'.join(function(core, f) for f in core_functions)
    out += re.search(r'static const struct latch_tree_ops bpf_kallsyms_tree_ops = \{.*?\};', core, re.S)[0] + '\n'
    more = ['bpf_prog_kallsyms_add', 'bpf_prog_kallsyms_del', 'bpf_ksym_find',
        '__bpf_address_lookup', 'is_bpf_text_address', 'bpf_get_kallsym',
        'bpf_jit_alloc_exec_limit', 'bpf_jit_charge_init', 'bpf_jit_charge_modmem',
        'bpf_jit_uncharge_modmem', 'bpf_jit_binary_alloc', 'bpf_jit_binary_free',
        'bpf_prog_free_deferred', 'bpf_prog_free']
    core_functions += more
    out += '\n'.join(function(core, f) for f in more)
    syscall_functions += ['__bpf_prog_put_rcu', 'bpf_prog_put']
    out += function(syscall, '__bpf_prog_put_rcu') + function(syscall, 'bpf_prog_put')
    # Exact production table entries and wrappers, with only number parsing stubbed.
    extra = re.search(r'struct do_proc_dointvec_minmax_conv_param \{.*?\};', sysctl, re.S)[0] + '\n'
    extra += function(sysctl, 'do_proc_dointvec_minmax_conv') + function(sysctl, 'proc_dointvec_minmax')
    sysctl_handlers = ['proc_bpf_jit_enable', 'proc_bpf_jit_restricted', 'proc_bpf_jit_limit']
    extra += '\n'.join(function(net_sysctl, f) for f in sysctl_handlers)
    extra += 'static int zero=0,one=1;\n'
    extra += re.search(r'static int bpf_jit_two[^;]*;', net_sysctl)[0] + '\n'
    extra += re.search(r'static unsigned long bpf_jit_long_one[^;]*;', net_sysctl)[0] + '\n'
    entries = re.findall(r'\{\n\s*\.procname\s*=\s*"bpf_jit_[^"]+".*?\n\s*\},', net_sysctl, re.S)
    assert len(entries) == 4
    extra += 'static struct ctl_table jit_tables[] = {\n' + '\n'.join(entries) + '\n};\n'
    ulong_parser = function(sysctl, '__do_proc_doulongvec_minmax')
    assert re.search(r'if \(neg\)\s*continue;', ulong_parser)
    assert re.search(r'if \(\(min && val < \*min\) \|\| \(max && val > \*max\)\)\s*continue;', ulong_parser)
    extra += re.search(r'struct kallsym_iter \{.*?\};', kallsyms, re.S)[0] + '\n'
    iterator_functions = ['get_ksymbol_mod', 'get_ksymbol_bpf', 'get_ksymbol_core', 'reset_iter', 'update_iter_mod', 'update_iter']
    extra += '\n'.join(function(kallsyms, f) for f in iterator_functions)
    flags = ['-std=gnu11', '-O1', '-g', '-Wall', '-Wextra', '-Werror',
             '-Wno-unused-function', '-Wno-unused-parameter', '-Wno-sign-compare',
             '-Wno-misleading-indentation', '-fno-strict-aliasing', '-fno-pie', '-no-pie',
             '-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-pthread']
    env = os.environ.copy()
    env['ASAN_OPTIONS'] = 'detect_leaks=0:abort_on_error=1'
    env['UBSAN_OPTIONS'] = 'halt_on_error=1:print_stacktrace=1'
    mutations = []
    with tempfile.TemporaryDirectory(prefix='lya-jit-') as tmp:
        root = Path(tmp)
        (root / 'jit_functions.c').write_text(out)
        (root / 'jit_extra_functions.c').write_text(extra)
        cmd = ['cc', *flags, '-I' + str(root), '-I' + str(tests), str(tests / 'jit_host.c'), '-o', str(root / 'test')]
        subprocess.run(cmd, check=True)
        result = subprocess.run([str(root / 'test')], capture_output=True, text=True, timeout=120, env=env)
        print(result.stdout, end='')
        if result.returncode:
            print(result.stderr)
        result.check_returncode()
        assert 'JIT_HOST_PASSED' in result.stdout
        for name, old, new in [
            ('realloc_failure_charge_not_rolled_back', '__bpf_prog_uncharge(fp_old->aux->user, delta);', '(void)delta;'),
            ('symbol_removal_after_rcu_enqueue', 'bpf_prog_kallsyms_del(prog);\n\t\tcall_rcu(&prog->aux->rcu, __bpf_prog_put_rcu);', 'call_rcu(&prog->aux->rcu, __bpf_prog_put_rcu);\n\t\tbpf_prog_kallsyms_del(prog);'),
            ('failed_blinding_clone_growth_not_unaccounted', '__bpf_prog_uncharge(fp->aux->user,\n\t\t\t\t   fp_other->pages - fp->pages);', '(void)fp_other;'),
        ]:
            assert out.count(old) == 1, name
            (root / 'jit_functions.c').write_text(out.replace(old, new, 1))
            subprocess.run(cmd, check=True)
            broken = subprocess.run([str(root / 'test')], capture_output=True, text=True, timeout=120, env=env)
            assert broken.returncode != 0 and 'FAIL ' in broken.stderr, (name, broken.returncode, broken.stderr)
            mutations.append({'mutation': name, 'detected': True, 'returncode': broken.returncode, 'failure': broken.stderr.splitlines()[0]})
        print('PASS three intentionally broken accounting/symbol-lifetime variants rejected')
    names = ['kernel/bpf/core.c', 'kernel/bpf/syscall.c', 'include/linux/filter.h', 'include/linux/bpf.h', 'net/core/sysctl_net_core.c', 'kernel/sysctl.c', 'kernel/kallsyms.c']
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    report = {
        'status': 'host_jit_checks_passed', 'output': result.stdout,
        'source_sha256': {name: sha(args.source / name) for name in names},
        'test_sha256': {p.name: sha(p) for p in [Path(__file__), tests / 'jit_host.c', tests / 'jit_host_shim.h', tests / 'jit_extra_host.h']},
        'extracted_functions': {'kernel/bpf/core.c': core_functions, 'kernel/bpf/syscall.c': syscall_functions, 'include/linux/filter.h': ['bpf_jit_kallsyms_enabled'], 'net/core/sysctl_net_core.c': sysctl_handlers, 'kernel/sysctl.c': ['do_proc_dointvec_minmax_conv', 'proc_dointvec_minmax'], 'kernel/kallsyms.c': iterator_functions},
        'negative_tests': mutations,
        'unsigned_sysctl_parser_audit': 'The existing unsigned-long parser skips negative/out-of-range values without changing the setting; success is not evidence the requested value was accepted.',
        'source_integration_checks': ['load-time capability captured before verifier', 'symbol publication after object ID and before FD publication', 'symbol removal before final RCU callback'],
        'compiler_flags': flags, 'sanitizers': {k: env[k] for k in ['ASAN_OPTIONS', 'UBSAN_OPTIONS']},
        'limitations': ['Allocator, user accounting primitives, capabilities, list/tree containers, locking and deferred work/RCU are controlled host stubs.', 'Actual charge/realloc/clone-transfer/budget/symbol functions and final put/RCU/work sequencing execute; program load publication order is source-inspected.', 'Actual JIT sysctl wrappers/table entries and integer min/max conversion execute with controlled numeric parser input. Unsigned parser range handling is source-audited; only its capability/delegation path executes in this harness.', 'Actual kallsyms iterator functions execute against simulated core/module names and the tested BPF registry; this is not a full seq_file read/seek test.', 'No ARM64 instructions or actual JIT compiler run in this resource test.', 'Concurrent budget stress is bounded and is not a Linux memory-order/RCU proof.', 'LeakSanitizer disabled for sandbox compatibility; tracked VM, auxiliary and module allocations plus user references must return to zero.', 'No device operations.'],
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + '\n')


if __name__ == '__main__':
    main()
