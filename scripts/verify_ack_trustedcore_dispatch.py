#!/usr/bin/env python3
"""Exercise the composed production ring/SMC/SECS/dispatcher with a synthetic peer."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from sync_ack_build import ROOT, WORK


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    fixture_headers = ROOT / 'scripts/tests/trustedcore-include'
    out=WORK/'tee-port/dispatch-tests';out.mkdir(parents=True,exist_ok=True)
    inc=out/'include';(inc/'linux').mkdir(parents=True,exist_ok=True);(inc/'asm').mkdir(exist_ok=True)
    shims={
      'linux/types.h':'#pragma once\n#include <stdint.h>\n#include <stdbool.h>\ntypedef uint8_t __u8;typedef uint32_t __u32;typedef uint64_t __u64;typedef uint32_t u32;typedef uint64_t u64;typedef int32_t s32;\n#define READ_ONCE(x) __atomic_load_n(&(x),__ATOMIC_RELAXED)\n#define WRITE_ONCE(x,v) __atomic_store_n(&(x),(v),__ATOMIC_RELAXED)\n',
      'linux/errno.h':'#include <asm-generic/errno.h>\n',
      'linux/string.h':'#include <string.h>\n',
      'linux/limits.h':'#include <limits.h>\n',
      'linux/crc32.h':'#include <stddef.h>\n#include <linux/types.h>\nu32 crc32_le(u32,const void *,size_t);\n',
      'linux/mutex.h':'#pragma once\nstruct mutex { int held; };void mutex_init(struct mutex *);void mutex_lock(struct mutex *);void mutex_unlock(struct mutex *);\n',
      'linux/preempt.h':'#pragma once\nvoid model_preempt_disable(void);void model_preempt_enable(void);unsigned int model_get_cpu(void);void model_put_cpu(void);\n#define preempt_disable() model_preempt_disable()\n#define preempt_enable() model_preempt_enable()\n#define get_cpu() model_get_cpu()\n#define put_cpu() model_put_cpu()\n',
      'linux/smp.h':'#include <linux/preempt.h>\n',
      'linux/arm-smccc.h':'#pragma once\nstruct arm_smccc_res { unsigned long a0,a1,a2,a3; };void model_smc(unsigned long,unsigned long,unsigned long,unsigned long,unsigned long,unsigned long,unsigned long,unsigned long,struct arm_smccc_res *);\n#define arm_smccc_smc(...) model_smc(__VA_ARGS__)\n',
      'asm/barrier.h':'void model_barrier(int);\n#define isb() model_barrier(1)\n#define wmb() model_barrier(0)\n',
      'asm/processor.h':'void model_relax(void);\n#define cpu_relax() model_relax()\n',
      'linux/atomic.h':'''#include <linux/types.h>
static inline u32 cmpxchg_acquire(u32 *p,u32 old,u32 new) { __atomic_compare_exchange_n(p,&old,new,0,__ATOMIC_ACQUIRE,__ATOMIC_RELAXED);return old; }
static inline u32 cmpxchg_release(u32 *p,u32 old,u32 new) { __atomic_compare_exchange_n(p,&old,new,0,__ATOMIC_RELEASE,__ATOMIC_RELAXED);return old; }
''',
    }
    for name,value in shims.items():(inc/name).write_text(value)
    logging = out / 'logging.h'
    logging.write_text('''#include <linux/printk.h>
#undef pr_err_ratelimited
static inline void mock_pr_err_ratelimited(const char *format, ...) { (void)format; }
#define pr_err_ratelimited mock_pr_err_ratelimited
''')
    tee=ROOT/'device/huawei/lya/ack/tee'
    production=[tee/f'lya-trustedcore-{n}.c' for n in ['dispatch','ring','smc','secs']]
    test=ROOT/'scripts/tests/ack-trustedcore-dispatch-test.c';binary=out/'test'
    subprocess.run(['cc','-std=gnu11','-O1','-g','-Wall','-Wextra','-Werror','-fsanitize=address,undefined',
        '-fno-pie','-no-pie','-I'+str(fixture_headers),'-I'+str(inc),'-I'+str(tee),
        '-include',str(logging),str(test),*[str(p) for p in production],'-o',str(binary)],check=True)
    run=subprocess.run([str(binary)],capture_output=True,text=True,check=True,env=dict(os.environ,ASAN_OPTIONS='detect_leaks=1'))
    match=re.fullmatch(r'TRUSTEDCORE_DISPATCH_PASS complete_paths=12 fault_paths=(\d+) production_components=4\n',run.stdout)
    assert match and int(match[1])==18,run.stdout
    assert not run.stderr,run.stderr
    (out/'host.log').write_text(run.stdout)
    prior=[ROOT/f'reports/kernel-ack-trustedcore-{n}-tests.json' for n in ['ring','smc','secs']]
    for report in prior:
        for name,digest in json.loads(report.read_text())['inputs'].items():assert sha(ROOT/name)==digest,name
    inputs=[Path(__file__),test,*production,*[tee/f'lya-trustedcore-{n}.h' for n in
        ['dispatch','ring','smc','secs','auth','bootstrap','abi']],*prior,*[inc/n for n in shims]]
    inputs.extend([logging, *sorted(fixture_headers.glob('linux/*.h'))])
    inputs.append(tee / 'lya-trustedcore-cpu0.h')
    report=dict(status='composed_ring_smc_secs_dispatch_paths_passed_host',output=run.stdout.strip(),
        complete_paths=12,fault_paths=18,production_components=4,
        inputs={str(p.relative_to(ROOT)):sha(p) for p in inputs},
        sanitizers=['address','undefined','leak'],firmware_calls_made=False,hardware_tested=False,
        limits=['The actual four production components run against synthetic firmware, power, payload, notification and authentication fixtures.',
                'Unknown SMC failures retain acknowledged power instead of speculative power-down. This differs intentionally from vendor cleanup.',
                'Real cache ownership, IRQ notifications, agent transport, per-session identity/token checks and CFC client markers remain unwired.',
                'No automatic call, fake production authenticator, native userspace API or firmware registration is installed.'])
    (ROOT/'reports/kernel-ack-trustedcore-dispatch-tests.json').write_text(json.dumps(report,indent=2)+'\n')
    print('ACK_TRUSTEDCORE_DISPATCH_HOST_PASS')


if __name__=='__main__':main()
