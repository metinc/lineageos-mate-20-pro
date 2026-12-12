#!/usr/bin/env python3
"""Exercise actual ring transactions and native lock adapter against Huawei.

The peer, CPU0 scheduler and authentication effects are synthetic models. No
firmware, session authorization or user interface is provided by these tests.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

from sync_ack_build import ROOT, WORK
from verify_ack_trustedcore_abi import PINNED, VENDOR, structure
from verify_ack_trustedcore_bootstrap import function


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    out = WORK/'tee-port/ring-tests';out.mkdir(parents=True,exist_ok=True)
    original = VENDOR/'smc_smp.c'
    assert sha(original)==PINNED['smc_smp.c']
    agent = VENDOR/'agent.h';constants = VENDOR/'teek_client_constants.h'
    assert sha(agent)=='3356eed409a6745644872b688cf2dcaedae55445ec2cd3d91e40330ce49ddb49'
    assert sha(constants)=='414fdac62b97cdf96177aeac35666bae9d018239440e1c17a84a08c19481d293'
    assert re.search(r'#define SS_AGENT_MSG\s+11723\b',agent.read_text())
    assert re.search(r'#define MT_AGENT_MSG\s+11724\b',agent.read_text())
    assert 'TEEC_PENDING = 0xFFFF2000' in constants.read_text(encoding='latin1')
    assert 'TEEC_PENDING2 = 0xFFFF2001' in constants.read_text(encoding='latin1')
    text = original.read_text()
    queue = structure(text,r'(typedef struct __attribute__ \(\(__packed__\)\) TC_NS_SMC_QUEUE \{.*?\} TC_NS_SMC_QUEUE;)')
    enum = structure(text,r'(enum cmd_reuse \{.*?\};)')
    names = ['acquire_smc_buf_lock','release_smc_buf_lock','occupy_free_smc_in_entry',
             'reuse_smc_in_entry','copy_smc_out_entry','copy_shadow_task_agent_cmd']
    legacy = queue+'\nstatic TC_NS_SMC_QUEUE *cmd_data;\n'+enum+'\n'+'\n'.join(function(text,n) for n in names)
    (out/'legacy-ring.h').write_text(legacy+'\n')
    include = out/'include';(include/'linux').mkdir(parents=True,exist_ok=True);(include/'asm').mkdir(exist_ok=True)
    shims = {
        'linux/types.h':'#pragma once\n#include <stdint.h>\n#include <stdbool.h>\ntypedef uint8_t __u8; typedef uint32_t __u32; typedef uint64_t __u64; typedef uint32_t u32; typedef uint64_t u64;\n',
        'linux/errno.h':'#include <asm-generic/errno.h>\n',
        'linux/string.h':'#include <string.h>\n',
        'linux/preempt.h':'void model_preempt_disable(void); void model_preempt_enable(void);\n#define preempt_disable() model_preempt_disable()\n#define preempt_enable() model_preempt_enable()\n',
        'asm/processor.h':'void model_relax(void);\n#define cpu_relax() model_relax()\n',
        'asm/barrier.h':'void model_barrier(int);\n#define isb() model_barrier(1)\n#define wmb() model_barrier(0)\n',
        'linux/atomic.h':'''#include <stdint.h>
#define READ_ONCE(x) __atomic_load_n(&(x),__ATOMIC_RELAXED)
#define WRITE_ONCE(x,v) __atomic_store_n(&(x),(v),__ATOMIC_RELAXED)
static inline uint32_t cmpxchg_acquire(uint32_t *p,uint32_t old,uint32_t new) {
 __atomic_compare_exchange_n(p,&old,new,0,__ATOMIC_ACQUIRE,__ATOMIC_RELAXED);return old;
}
static inline uint32_t cmpxchg_release(uint32_t *p,uint32_t old,uint32_t new) {
 __atomic_compare_exchange_n(p,&old,new,0,__ATOMIC_RELEASE,__ATOMIC_RELAXED);return old;
}
''',
    }
    for name,data in shims.items():(include/name).write_text(data)
    tee = ROOT/'device/huawei/lya/ack/tee';source = tee/'lya-trustedcore-ring.c'
    test = ROOT/'scripts/tests/ack-trustedcore-ring-test.c';binary = out/'test'
    command = ['cc','-std=gnu11','-O1','-g','-Wall','-Wextra','-Werror','-Wno-address-of-packed-member',
               '-fsanitize=address,undefined','-fno-pie','-no-pie','-pthread',
               '-I'+str(include),'-I'+str(out),'-I'+str(tee),str(test),str(source),'-o',str(binary)]
    subprocess.run(command,check=True)
    run = subprocess.run([str(binary)],text=True,capture_output=True,check=True,
                         env=dict(os.environ,ASAN_OPTIONS='detect_leaks=1'))
    (out/'host.log').write_text(run.stdout+run.stderr)
    assert run.stdout.strip()=='TRUSTEDCORE_RING_PASS serial_cases=204 concurrent_roundtrips=1024 callers=8',run.stdout
    assert not run.stderr,run.stderr
    inputs = [Path(__file__),ROOT/'scripts/verify_ack_trustedcore_bootstrap.py',original,agent,constants,
              source,tee/'lya-trustedcore-ring.h',tee/'lya-trustedcore-bootstrap.h',tee/'lya-trustedcore-abi.h',
              ROOT/'reports/kernel-ack-trustedcore-abi-tests.json',test,out/'legacy-ring.h',
              *[include/n for n in shims]]
    report = dict(status='trustedcore_ring_matches_original_and_faults_fail_closed_host',
                  output=run.stdout.strip(),serial_cases=204,concurrent_roundtrips=1024,concurrent_callers=8,
                  original_helpers=names,sanitizers=['address','undefined','leak'],
                  compared='All4096 shared-page bytes, usage classifications, timestamp/checksum calls and ISB/WMB counts on valid original paths.',
                  production_wire_lock_adapter_executed=True,
                  model='Single CPU0 preemption model with C atomic shared-word acquire/release and explicit synthetic peer responses.',
                  inputs={str(p.relative_to(ROOT)):sha(p) for p in inputs},
                  firmware_calls_made=False,hardware_tested=False,session_auth_implemented=False,
                  limits=['Timestamp/checksum test effects are synthetic; actual session discovery/authentication remains required.',
                          'Peer and scheduler model is not secure-world concurrency/cache-coherence hardware validation.',
                          'Lock timeout/corruption poisons the ring and retains uncertain slots; no active-command cancel/free helper.',
                          'Shadow replies are preserved while searching for a free input slot, instead of overwriting them as the legacy input-only check could.',
                          'Wire copies require caller response authentication before user copies or agent dispatch.',
                          'No SMC dispatcher, firmware registration, interrupts/agent service, real CFC marker binding or Keymaster claim.'])
    (ROOT/'reports/kernel-ack-trustedcore-ring-tests.json').write_text(json.dumps(report,indent=2)+'\n')
    print('ACK_TRUSTEDCORE_RING_HOST_PASS')


if __name__=='__main__':
    main()
