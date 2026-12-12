#!/usr/bin/env python3
"""Compare native wait registry semantics to vendor wake helpers and race sleeps."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from sync_ack_build import ROOT, WORK
from verify_ack_trustedcore_secs import extract
from verify_ack_trustedcore_abi import VENDOR, PINNED


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    out=WORK/'tee-port/wait-tests';out.mkdir(parents=True,exist_ok=True)
    vendor=VENDOR/'smc_smp.c';assert sha(vendor)==PINNED['smc_smp.c']
    text=vendor.read_text();assert '#define SHADOW_EXIT_RUN\t\t(0x1234dead)' in text
    legacy=out/'legacy-wait.h';names=['__smc_wakeup_ca','wakeup_pe','smc_wakeup_broadcast','smc_wakeup_ca','smc_shadow_exit']
    legacy.write_text('\n'.join(extract(text,n) for n in names)+'\n')
    inc=out/'include';(inc/'linux').mkdir(parents=True,exist_ok=True)
    shims={
        'types.h':'#pragma once\n#include <stdint.h>\n#include <stdbool.h>\ntypedef uint8_t __u8;typedef uint32_t __u32;typedef uint64_t __u64;\n#define READ_ONCE(x) __atomic_load_n(&(x),__ATOMIC_RELAXED)\n#define WRITE_ONCE(x,v) __atomic_store_n(&(x),(v),__ATOMIC_RELAXED)\n',
        'errno.h':'#include <asm-generic/errno.h>\n',
        'atomic.h':'''#pragma once
#include <linux/types.h>
typedef struct { int value; } atomic_t;
#define atomic_set(p,v) __atomic_store_n(&(p)->value,(v),__ATOMIC_RELEASE)
#define atomic_read(p) __atomic_load_n(&(p)->value,__ATOMIC_ACQUIRE)
#define atomic_xchg(p,v) __atomic_exchange_n(&(p)->value,(v),__ATOMIC_ACQ_REL)
#define atomic_or(v,p) ((void)__atomic_fetch_or(&(p)->value,(v),__ATOMIC_ACQ_REL))
''',
        'spinlock.h':'''#pragma once
#include <pthread.h>
#include <assert.h>
typedef pthread_mutex_t spinlock_t;
#define spin_lock_init(p) assert(!pthread_mutex_init((p),NULL))
#define spin_lock_irqsave(p,f) do { (f)=0;assert(!pthread_mutex_lock(p)); } while(0)
#define spin_unlock_irqrestore(p,f) do { (void)(f);assert(!pthread_mutex_unlock(p)); } while(0)
''',
        'jiffies.h':'#define msecs_to_jiffies(n) (n)\n',
        'sched.h':'#include <limits.h>\n#define MAX_SCHEDULE_TIMEOUT LONG_MAX\n',
        'wait.h':'''#pragma once
#include <pthread.h>
#include <assert.h>
#include <time.h>
#include <errno.h>
typedef struct { pthread_mutex_t lock;pthread_cond_t condition; } wait_queue_head_t;
static inline void init_waitqueue_head(wait_queue_head_t *q) {
 pthread_condattr_t attr;assert(!pthread_mutex_init(&q->lock,NULL));
 assert(!pthread_condattr_init(&attr));assert(!pthread_condattr_setclock(&attr,CLOCK_MONOTONIC));
 assert(!pthread_cond_init(&q->condition,&attr));pthread_condattr_destroy(&attr);
}
static inline void wake_up_all(wait_queue_head_t *q) {
 assert(!pthread_mutex_lock(&q->lock));assert(!pthread_cond_broadcast(&q->condition));assert(!pthread_mutex_unlock(&q->lock));
}
#define wake_up(q) wake_up_all(q)
#define wait_event_interruptible_timeout(q,predicate,ticks) ({ \\
 long result=(ticks);struct timespec deadline;clock_gettime(CLOCK_MONOTONIC,&deadline); \\
 deadline.tv_sec+=(ticks)/1000;deadline.tv_nsec+=((ticks)%1000)*1000000L; \\
 if(deadline.tv_nsec>=1000000000L){deadline.tv_sec++;deadline.tv_nsec-=1000000000L;} \\
 assert(!pthread_mutex_lock(&(q).lock)); \\
 while(!(predicate)) { int error=(ticks)==MAX_SCHEDULE_TIMEOUT ? \\
 pthread_cond_wait(&(q).condition,&(q).lock) : pthread_cond_timedwait(&(q).condition,&(q).lock,&deadline); \\
 if(error==ETIMEDOUT) { if(!(predicate))result=0;break; }assert(!error); } \\
 assert(!pthread_mutex_unlock(&(q).lock));result; })
''',
    }
    for name,value in shims.items():(inc/'linux'/name).write_text(value)
    tee=ROOT/'device/huawei/lya/ack/tee';source=tee/'lya-trustedcore-wait.c'
    test=ROOT/'scripts/tests/ack-trustedcore-wait-test.c';binary=out/'test'
    subprocess.run(['cc','-std=gnu11','-O1','-g','-Wall','-Wextra','-Werror','-fsanitize=address,undefined',
        '-fno-pie','-no-pie','-pthread','-I'+str(inc),'-I'+str(out),'-I'+str(tee),str(test),str(source),'-o',str(binary)],check=True)
    sanitizer_env=os.environ.copy()
    sanitizer_env.setdefault('ASAN_OPTIONS','detect_leaks=1')
    run=subprocess.run([str(binary)],capture_output=True,text=True,check=True,timeout=30,env=sanitizer_env)
    expected='TRUSTEDCORE_WAIT_PASS original_wake_cases=59 concurrent_roundtrips=512 poison_sleepers=8 indefinite_wait=8'
    assert run.stdout.strip()==expected,run.stdout
    assert not run.stderr,run.stderr
    (out/'host.log').write_text(run.stdout)
    inputs=[Path(__file__),vendor,legacy,source,tee/'lya-trustedcore-wait.h',tee/'lya-trustedcore-abi.h',test,*[inc/'linux'/n for n in shims]]
    sanitizers=['address','undefined']
    if 'detect_leaks=0' not in sanitizer_env['ASAN_OPTIONS'].split(':'):
        sanitizers.append('leak')
    report=dict(status='native_wait_registry_wakes_and_lifetimes_passed_host',output=expected,
        original_wake_cases=59,concurrent_roundtrips=512,poison_sleepers=8,indefinite_wait=8,
        inputs={str(p.relative_to(ROOT)):sha(p) for p in inputs},sanitizers=sanitizers,
        firmware_calls_made=False,hardware_tested=False,
        limits=['Actual registry source uses pthread-backed host models of wait queues, atomics and spinlocks; native Linux scheduling still needs device evidence.',
                'Waiters must be attached before publication and retained across PENDING. Detach is caller-proven quiescence, not cancellation.',
                'Shadow-exit is latched with priority instead of being overwritten by a later ordinary wake as in the vendor helper.',
                'Native IRQ, notification routing and dispatcher binding remain to be connected; no automatic activation is installed.'])
    (ROOT/'reports/kernel-ack-trustedcore-wait-tests.json').write_text(json.dumps(report,indent=2)+'\n')
    print('ACK_TRUSTEDCORE_WAIT_HOST_PASS')


if __name__=='__main__':main()
