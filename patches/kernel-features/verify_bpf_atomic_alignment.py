#!/usr/bin/env python3
"""Exercise the real XADD admission guards with isolated memory-access stubs."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'work/kernel-screen-log/kernel/source'
WORK = ROOT / 'work/kernel-bpf-atomic-align/host-tests'


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    spec = importlib.util.spec_from_file_location('extract', Path(__file__).with_name('verify_bpf_adjust_room.py'))
    extract = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(extract)
    path = SOURCE / 'kernel/bpf/verifier.c'
    text = path.read_text()
    before = (ROOT / 'work/kernel-bpf-atomic-align/before/kernel/bpf/verifier.c').read_text()
    headers = {name: (SOURCE/name).read_text() for name in ['include/linux/bpf.h', 'include/linux/bpf_verifier.h']}
    prefix = '''#include <linux/bpf.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
typedef uint64_t u64; typedef int64_t s64;
typedef uint32_t u32; typedef uint16_t u16; typedef uint8_t u8;
#define MAX_BPF_STACK 512
#define BPF_REG_SIZE 8
#define NET_IP_ALIGN 2
#define IS_ENABLED(option) (option)
#define verbose(...) ((void)0)
#define SRC_OP 0
static unsigned checks;
#define CHECK(x) do { checks++; if (!(x)) { fprintf(stderr,"FAIL line=%d check=%u\\n",__LINE__,checks); exit(1); } } while (0)
'''
    for enum in ['bpf_reg_type', 'bpf_access_type']:
        prefix += extract.declaration(headers['include/linux/bpf.h'], 'enum '+enum)
    for macro in ['BPF_REGISTER_MAX_RANGE', 'BPF_REGISTER_MIN_RANGE']:
        prefix += re.search(r'^#define '+macro+r'[^\n]*', headers['include/linux/bpf_verifier.h'], re.M)[0]+'\n'
    prefix += extract.declaration(headers['include/linux/bpf_verifier.h'], 'struct bpf_reg_state')
    prefix += '''struct bpf_verifier_state { struct bpf_reg_state regs[MAX_BPF_REG]; };
struct bpf_verifier_env { struct bpf_verifier_state cur_state; bool allow_ptr_leaks; };
static int reads,writes,read_error,write_error;
static int check_reg_arg(struct bpf_reg_state *regs,u32 reg,int op) {
 return reg>=MAX_BPF_REG || regs[reg].type==NOT_INIT ? -EINVAL : 0;
}
'''
    for name in ['bpf_size_to_bytes', '__is_pointer_value', 'is_pointer_value', 'is_ctx_reg', 'check_ptr_alignment']:
        prefix += extract.function(text, name)
        assert extract.function(text, name) == extract.function(before, name), name
    prefix += '''static int check_mem_access(struct bpf_verifier_env *env,u32 reg,int off,
 int bpf_size,enum bpf_access_type type,int value_reg) {
 struct bpf_reg_state *state=&env->cur_state.regs[reg];
 if(state->type==PTR_TO_STACK)off+=state->imm;
 int rc=check_ptr_alignment(env,state,off,bpf_size_to_bytes(bpf_size));
 if(rc)return rc;
 if(type==BPF_READ){reads++;return read_error;}
 writes++;return write_error;
}
'''
    production = extract.function(text, 'check_xadd_alignment') + extract.function(text, 'check_xadd')
    cases = (Path(__file__).parent/'tests/atomic_alignment_cases.c').read_text()
    env = dict(os.environ, ASAN_OPTIONS='detect_leaks=0:abort_on_error=1', UBSAN_OPTIONS='halt_on_error=1')
    flags = ['-std=gnu11', '-O1', '-g', '-Wall', '-Wextra', '-Werror',
             '-Wno-unused-parameter', '-Wno-unused-function', '-Wno-sign-compare',
             '-fno-pie', '-no-pie', '-fsanitize=address,undefined']
    def run(name, body, efficient):
        source = WORK/(name+'.c'); binary = WORK/name
        source.write_text(prefix+body+cases)
        argv = ['cc', *flags, '-DCONFIG_HAVE_EFFICIENT_UNALIGNED_ACCESS='+str(efficient), str(source), '-o', str(binary)]
        subprocess.run(argv, check=True, capture_output=True)
        result = subprocess.run([str(binary)], capture_output=True, text=True, env=env, timeout=30)
        (WORK/(name+'.stdout')).write_text(result.stdout)
        (WORK/(name+'.stderr')).write_text(result.stderr)
        return result
    runs = []
    for efficient in [0, 1]:
        result = run('unaligned-config-'+str(efficient), production, efficient)
        assert result.returncode == 0, result.stdout+result.stderr
        runs.append({'efficient_unaligned_access': efficient, 'stdout': result.stdout, 'returncode': result.returncode})
    mutations = []
    for label, old, new in [
        ('guard_not_called', 'err = check_xadd_alignment(env, insn);', 'err = 0;'),
        ('ignore_pointer_adjustment', '(u64)reg->min_value + (s64)insn->off', '(s64)insn->off'),
        ('accept_variable_range', '(u64)reg->min_value != reg->max_value', 'false'),
        ('accept_packet_atomic', 'reg->type == PTR_TO_PACKET || reg->type == PTR_TO_PACKET_END', 'false'),
    ]:
        assert production.count(old) == 1, label
        result = run(label, production.replace(old, new), 1)
        assert result.returncode == 1 and 'FAIL line=' in result.stderr, (label, result.stderr)
        mutations.append({'name': label, 'detected': True, 'failure': result.stderr.strip()})
    # Ordinary memory-access admission is byte-for-byte unchanged.
    preserved = ['check_mem_access', 'check_ptr_alignment', 'check_map_access', 'check_stack_read', 'check_stack_write']
    assert all(extract.function(text, name) == extract.function(before, name) for name in preserved)
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    report = {'status': 'atomic_alignment_host_checks_passed', 'runs': runs, 'mutation_tests': mutations,
              'source_sha256': {'kernel/bpf/verifier.c': sha(path), **{n: sha(SOURCE/n) for n in headers}},
              'test_sha256': {str(p.relative_to(ROOT)): sha(p) for p in [Path(__file__), Path(__file__).parent/'tests/atomic_alignment_cases.c']},
              'preserved_actual_functions': preserved,
              'limitations': ['Full verifier control-flow, memory bounds and map lifetimes require separate device tests.',
                              'Register-readability and memory read/write callbacks are controlled stubs; no BPF program is executed here.',
                              'A single interval value is required for adjusted-map atomic alignment; no modern tnum tracking is introduced.']}
    (ROOT/'reports/kernel-bpf-atomic-align-host-tests.json').write_text(json.dumps(report, indent=2)+'\n')
    print(report['status'], [v['stdout'].strip() for v in runs])


if __name__ == '__main__':
    main()
