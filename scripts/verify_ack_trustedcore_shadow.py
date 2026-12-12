#!/usr/bin/env python3
"""Exercise full shadow state/power/idle/agent flow and native job lifecycle."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
from sync_ack_build import ROOT, WORK


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    fixture_headers = ROOT / 'scripts/tests/trustedcore-include'
    out=WORK/'tee-port/shadow-tests';out.mkdir(parents=True,exist_ok=True)
    emui=ROOT/'work/kernel/source-restored/drivers/hisi/tzdriver'
    harmony=ROOT/'work/reference/huawei-lya-harmony4/modem-reference/Code_Opensource/kernel/drivers/hisi/tzdriver/core'
    references={
      emui/'smc_smp.c':'b2cb98aa2beb90fc3ece3e912b4dc1ba56897323b658bed0967845210b101aad',
      emui/'tz_spi_notify.c':'387a83e4c10a4b70f395721a751d93f1f90663599383d80658ce2314a24a5beb',
      harmony/'smc_smp.c':'8b017559d5b8827229fc5e4c4b5d3621b3091e983831241024c9eaf1c2efe578',
      harmony/'tz_spi_notify.c':'ce1f54fc10b75c690cff4d9e7e7aae5040fd72461cb7a23d19ed26cc4e9adfd6',
    }
    for path,digest in references.items():assert sha(path)==digest,path
    inc=out/'include';(inc/'linux').mkdir(parents=True,exist_ok=True)
    wait_fixture=WORK/'tee-port/wait-tests';dispatch_fixture=WORK/'tee-port/dispatch-tests'
    wait=(wait_fixture/'include/linux/wait.h').read_text()
    assert 'while(!(predicate)) { int error=' in wait
    wait=wait.replace('typedef struct { pthread_mutex_t lock;', 'extern bool model_force_timeout;\ntypedef struct { pthread_mutex_t lock;')
    wait=wait.replace('while(!(predicate)) { int error=', 'while(!(predicate)) { if(model_force_timeout){result=0;break;}int error=')
    shims={
      'wait.h':wait,
      'atomic.h':'''#pragma once
#include <linux/types.h>
typedef struct { int value; } atomic_t;
#define atomic_set(p,v) __atomic_store_n(&(p)->value,(v),__ATOMIC_RELEASE)
#define atomic_read(p) __atomic_load_n(&(p)->value,__ATOMIC_ACQUIRE)
#define atomic_xchg(p,v) __atomic_exchange_n(&(p)->value,(v),__ATOMIC_ACQ_REL)
#define atomic_or(v,p) ((void)__atomic_fetch_or(&(p)->value,(v),__ATOMIC_ACQ_REL))
static inline u32 cmpxchg_acquire(u32 *p,u32 old,u32 new){__atomic_compare_exchange_n(p,&old,new,0,__ATOMIC_ACQUIRE,__ATOMIC_RELAXED);return old;}
static inline u32 cmpxchg_release(u32 *p,u32 old,u32 new){__atomic_compare_exchange_n(p,&old,new,0,__ATOMIC_RELEASE,__ATOMIC_RELAXED);return old;}
''',
      'list.h':'''#pragma once
#include <stddef.h>
struct list_head { struct list_head *next,*prev; };
#define INIT_LIST_HEAD(p) do {(p)->next=(p);(p)->prev=(p);}while(0)
static inline int list_empty(const struct list_head *p){return p->next==p;}
static inline void list_add_tail(struct list_head *n,struct list_head *h){n->prev=h->prev;n->next=h;h->prev->next=n;h->prev=n;}
static inline void list_del(struct list_head *n){n->prev->next=n->next;n->next->prev=n->prev;}
#define list_for_each_entry(pos, head, member) \
    for (struct list_head *link = (head)->next; link != (head) && \
         ((pos) = (typeof(pos))((char *)link - offsetof(typeof(*(pos)), member)), 1); link = link->next)
''',
      'kthread.h':'''#pragma once
#include <linux/types.h>
struct task_struct { int (*fn)(void *);void *arg;int pid;bool bound,runnable; };
struct task_struct *kthread_create(int (*)(void *),void *,const char *,...);
void kthread_bind(struct task_struct *,unsigned int);int kthread_stop(struct task_struct *);bool kthread_should_stop(void);
''',
      'sched.h':'#include <limits.h>\n#include <linux/kthread.h>\n#define MAX_SCHEDULE_TIMEOUT LONG_MAX\nstatic inline int task_pid_nr(struct task_struct *t){return t->pid;}\nint wake_up_process(struct task_struct *);void cond_resched(void);\n',
      'slab.h':'#include <stddef.h>\n#define GFP_KERNEL 0\nvoid *kzalloc(size_t,unsigned int);void kfree_sensitive(void *);\n',
      'err.h':'#define ERR_PTR(e) ((void *)(long)(e))\n#define IS_ERR(p) ((unsigned long)(p)>(unsigned long)-4096L)\n#define PTR_ERR(p) ((long)(p))\n',
    }
    for name,value in shims.items():(inc/'linux'/name).write_text(value)
    prior=[ROOT/f'reports/kernel-ack-trustedcore-{n}-tests.json' for n in ['dispatch','wait','smc','shadow-start']]
    for report in prior:
        for name,digest in json.loads(report.read_text())['inputs'].items():assert sha(ROOT/name)==digest,name
    tee=ROOT/'device/huawei/lya/ack/tee';names=['shadow','shadow-native','dispatch','ring','smc','secs','wait']
    production=[tee/f'lya-trustedcore-{n}.c' for n in names]
    test=ROOT/'scripts/tests/ack-trustedcore-shadow-test.c';binary=out/'test'
    subprocess.run(['cc','-std=gnu11','-O1','-g','-Wall','-Wextra','-Werror','-fsanitize=address,undefined',
        '-fno-pie','-no-pie','-pthread','-I'+str(fixture_headers),'-I'+str(inc),'-I'+str(dispatch_fixture/'include'),'-I'+str(wait_fixture/'include'),
        '-I'+str(wait_fixture),'-I'+str(tee),'-include',str(dispatch_fixture/'logging.h'),
        str(test),*[str(p) for p in production],'-o',str(binary)],check=True)
    run=subprocess.run([str(binary)],capture_output=True,text=True,check=True,timeout=30,env=dict(os.environ,ASAN_OPTIONS='detect_leaks=1'))
    expected='TRUSTEDCORE_SHADOW_PASS lifecycle_paths=7 fault_paths=9 native_jobs=3 fiq_calls=3 queue_guards=5'
    assert run.stdout.splitlines()[-1]==expected,run.stdout
    assert not run.stderr,run.stderr
    (out/'host.log').write_text(run.stdout)
    inputs=[Path(__file__),test,ROOT/'scripts/tests/ack-trustedcore-dispatch-test.c',ROOT/'scripts/tests/ack-trustedcore-wait-test.c',
        *production,*[tee/f'lya-trustedcore-{n}.h' for n in ['shadow','smc','ring','secs','wait']],*prior,*references,
        *[inc/'linux'/n for n in shims]]
    inputs.extend(sorted(fixture_headers.glob('linux/*.h')))
    inputs.append(tee / 'lya-trustedcore-cpu0.h')
    report=dict(status='shadow_lifecycle_power_idle_agents_and_native_jobs_passed_host',output=expected,
        lifecycle_paths=7,fault_paths=9,native_jobs=3,fiq_calls=3,queue_guards=5,
        inputs={str(p.relative_to(ROOT)):sha(p) for p in inputs},sanitizers=['address','undefined','leak'],
        firmware_calls_made=False,hardware_tested=False,
        limits=['Actual lifecycle/native job/ring/SMC/SECS/wait sources run against synthetic firmware, agent, kernel-task and timeout fixtures.',
                'Probe follows 101 idle timeouts. Native scheduling, firmware agent acknowledgements and service lifetime still need hardware evidence.',
                'The ordinary shadow worker passes through both zero and nonzero firmware targets in START_SHADOW.',
                'FIQ tests check the notification caller PID, target and preempted continuation without creating a job. The missed-FIQ frame uses target zero.',
                'No automatic startup, published-resource destructor or fake production agent handler is installed.',
                'DONE does not release registered agent buffers or cancel queued acknowledgements. Failed native jobs remain retained.'])
    (ROOT/'reports/kernel-ack-trustedcore-shadow-tests.json').write_text(json.dumps(report,indent=2)+'\n')
    print('ACK_TRUSTEDCORE_SHADOW_HOST_PASS')


if __name__=='__main__':main()
