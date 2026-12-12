#!/usr/bin/env python3
"""Execute actual ACK pack allocator with a modeled whole-page protection gate."""
from pathlib import Path
import hashlib
import json
import shutil
import subprocess
from ack_hhee_pack import patch_core

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'work/kernel-ack-6.18/hhee-pack-host'


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    OUT.mkdir(exist_ok=True)
    core=ROOT/'work/kernel-ack-6.18/common/kernel/bpf/core.c'
    source=ROOT/'scripts/tests/ack-hhee-pack-test.c'
    text=patch_core(core.read_text())
    # Compile the actual macro definitions, structs and allocator functions.
    fragment=text[text.index('/* HHEE finalizes permissions'):text.index('static atomic_long_t bpf_jit_current;')]
    fragment+='\n'+text[text.index('int bpf_jit_binary_pack_finalize('):text.index('/* bpf_jit_binary_pack_free is called')]
    (OUT/'allocator.inc').write_text(fragment)
    compiler=shutil.which('cc')
    results={}
    for name,enabled in [('isolated',True),('shared_control',False)]:
        binary=OUT/name
        cmd=[compiler,'-std=gnu11','-O1','-g','-Wall','-Wextra','-Werror',
             '-fsanitize=address,undefined','-fno-omit-frame-pointer','-fno-pie','-no-pie',
             '-I'+str(OUT),str(source),'-o',str(binary)]
        if enabled:cmd+=['-DCONFIG_HUAWEI_LYA_HHEE_JIT']
        subprocess.run(cmd,capture_output=True,check=True)
        r=subprocess.run([str(binary)],capture_output=True,text=True)
        (OUT/(name+'.log')).write_text(r.stdout+r.stderr)
        assert (r.returncode==0)==enabled,(name,r.stdout,r.stderr)
        if not enabled:assert 'got==n' in r.stderr,r.stderr
        results[name]={'returncode':r.returncode,'stdout':r.stdout,'stderr':r.stderr,
                       'command':cmd,'log_sha256':sha(OUT/(name+'.log'))}
    inputs=[Path(__file__),ROOT/'scripts/ack_hhee_pack.py',source,core]
    report=dict(status='actual_ack_allocator_isolated_lifetime_tests_passed',
                hardware_tested=False,shared_page_control_rejected=True,results=results,
                patched_core_sha256=hashlib.sha256(text.encode()).hexdigest(),
                inputs={str(p.relative_to(ROOT)):sha(p) for p in inputs},
                limits=['Protection is a host model, not Huawei firmware.',
                        'Real JIT generation, instruction copying and firmware page teardown require device tests.'])
    (ROOT/'reports/kernel-ack-hhee-pack-host.json').write_text(json.dumps(report,indent=2)+'\n')
    print(results['isolated']['stdout'].strip())
    print('Shared-page control reproduced the invalid copied header.')


if __name__=='__main__':main()
