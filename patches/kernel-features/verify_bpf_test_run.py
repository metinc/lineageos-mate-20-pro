#!/usr/bin/env python3
"""Exercise actual bounded SKB TEST_RUN code with tracked host kernel stubs."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]


def function(text, name):
    match = re.search(r'(?m)^[A-Za-z_][^;{}]*\b' + re.escape(name) + r'\([^;{}]*\)\s*\{', text)
    assert match, name
    i = text.index('{', match.start()) + 1
    depth = 1
    while depth:
        depth += (text[i] == '{') - (text[i] == '}')
        i += 1
    return text[match.start():i] + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=ROOT/'work/kernel-screen-log/kernel/source')
    parser.add_argument('--report', type=Path, default=ROOT/'reports/kernel-bpf-test-run-host-tests.json')
    args = parser.parse_args()
    tests = Path(__file__).resolve().parent/'tests'
    source_names = ['include/uapi/linux/bpf.h', 'include/linux/bpf.h', 'kernel/bpf/syscall.c',
                    'net/core/filter.c', 'net/Makefile', 'net/bpf/Makefile', 'net/bpf/test_run.c']
    sources = {name: (args.source/name).read_text() for name in source_names}
    kernel = sources['net/bpf/test_run.c']
    syscall = sources['kernel/bpf/syscall.c']
    union = re.search(r'union bpf_attr \{.*?\} __attribute__\(\(aligned\(8\)\)\);',sources['include/uapi/linux/bpf.h'],re.S)[0]
    checks = '''
_Static_assert(offsetof(union bpf_attr,test.duration)==36,"40-byte test prefix");
_Static_assert(sizeof(((union bpf_attr*)0)->test)==40,"test size");
'''
    command_enum = re.search(r'enum bpf_cmd \{.*?\};', sources['include/uapi/linux/bpf.h'], re.S)[0]
    checks += '_Static_assert(BPF_PROG_TEST_RUN == 10, \"canonical command\");\n'
    header = (tests/'test_run_host_shim.h').read_text() + command_enum + union + checks
    header += (tests/'test_run_host_program.h').read_text()
    body = re.sub(r'^#include[^\n]*\n', '', kernel, flags=re.M)
    body += re.search(r'#define CHECK_ATTR\(CMD\).*?!= NULL',syscall,re.S)[0] + '\n'
    body += re.search(r'#define BPF_PROG_TEST_RUN_LAST_FIELD[^\n]*',syscall)[0] + '\n'
    body += function(syscall,'bpf_prog_test_run')
    prefix = syscall[syscall.index('SYSCALL_DEFINE3(bpf'):]
    prefix = prefix[prefix.index('{')+1:prefix.index('\n\tswitch (cmd)')]
    body += 'static int host_syscall_prefix(int cmd, union bpf_attr *uattr, unsigned size) {\n'+prefix+'\nreturn bpf_prog_test_run(&attr,uattr);\n}\n'
    cases = (tests/'test_run_cases.c').read_text()
    # Verify integration locations, while behavioral tests below execute bodies.
    assert 'BPF_PROG_TEST_RUN' in sources['include/uapi/linux/bpf.h']
    assert '.test_run' in sources['net/core/filter.c']
    assert sources['net/core/filter.c'].count('.test_run\t\t= bpf_prog_test_run_skb') == 2
    assert 'bpf_prog_test_run_skb' in sources['include/linux/bpf.h']
    assert 'bpf/' in sources['net/Makefile'] and 'test_run.o' in sources['net/bpf/Makefile']
    assert re.search(r'case BPF_PROG_TEST_RUN:\s*err = bpf_prog_test_run\(&attr, uattr\);',syscall)
    flags = ['-std=gnu11','-O1','-g','-Wall','-Wextra','-Werror',
             '-Wno-unused-function','-Wno-unused-parameter','-Wno-sign-compare',
             '-Wno-misleading-indentation','-fno-strict-aliasing','-fno-pie','-no-pie',
             '-fsanitize=address,undefined']
    env = {**os.environ,'ASAN_OPTIONS':'detect_leaks=0:abort_on_error=1',
           'UBSAN_OPTIONS':'halt_on_error=1'}
    mutations = {}
    with tempfile.TemporaryDirectory(prefix='lya-bpf-test-run-host-') as td:
        temp = Path(td)
        def run(label, production):
            c = temp/(label+'.c');binary=temp/label;c.write_text(header+production+cases)
            build=subprocess.run(['cc',*flags,str(c),'-o',str(binary)],capture_output=True,text=True)
            assert build.returncode==0,build.stderr
            return subprocess.run([str(binary)],capture_output=True,text=True,env=env,timeout=30)
        result=run('valid',body)
        assert result.returncode==0,result.stdout+result.stderr
        alternatives = {
            'missing_program_put': ('\tbpf_prog_put(prog);','\t/* mutation: reference leaked */'),
            'missing_output_capacity_bound': ('u32 copy_size = min(size, capacity);','u32 copy_size = size; (void)capacity;'),
            'run_without_rcu': ('\t\trcu_read_lock();','\t\t/* mutation: missing RCU entry */'),
            'missing_socket_free': ('\tsk_free(sk);','\t/* mutation: socket leaked */'),
        }
        for name,(old,new) in alternatives.items():
            assert body.count(old)==1,(name,body.count(old))
            p=run(name,body.replace(old,new,1));assert p.returncode!=0,name
            mutations[name]={'rejected':True,'returncode':p.returncode,'first_error':(p.stderr or p.stdout).splitlines()[0][:300]}
    report={'status':'host_test_run_checks_passed','output':result.stdout,
            'source_sha256':{name:hashlib.sha256((args.source/name).read_bytes()).hexdigest() for name in source_names},
            'test_sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in [Path(__file__),tests/'test_run_host_shim.h',tests/'test_run_host_program.h',tests/'test_run_cases.c']},
            'allocation_leak_tracking':'Explicit live allocation and reference counters; LeakSanitizer disabled because sandbox tracing prevents it from running.',
            'compiler_flags':flags,'sanitizers':['address','undefined'],
            'extracted_functions':['bpf_test_run_skb','bpf_test_finish','bpf_prog_test_run_skb','bpf_prog_test_run'],
            'syscall_prefix_tested':True,'mutation_tests':mutations,
            'limitations':['BPF execution is a controlled callback, not the verifier/interpreter/JIT.',
                           'SKB/socket allocation, RCU, preemption, time, and user copies are tracked stubs; actual kernel concurrency and network side effects require separate tests.',
                           'The syscall prefix is extracted exactly through security_bpf; only TEST_RUN is routed afterward. Other syscall commands are not exercised.',
                           'Mock packet resizing exercises the production output/cleanup paths but does not execute real skb modification helpers.']}
    args.report.parent.mkdir(parents=True,exist_ok=True);args.report.write_text(json.dumps(report,indent=2)+'\n')
    print(result.stdout,end='');print('Mutation checks:',', '.join(mutations))


if __name__=='__main__':main()
