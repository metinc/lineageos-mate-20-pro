#!/usr/bin/env python3
"""Exercise actual IRQ owner/router/wait registry with synthetic kernel IRQ/work fixtures."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
from sync_ack_build import ROOT, WORK


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    out=WORK/'tee-port/notify-worker-tests';out.mkdir(parents=True,exist_ok=True)
    inc=out/'include';(inc/'linux').mkdir(parents=True,exist_ok=True);(inc/'asm').mkdir(exist_ok=True)
    shims={
      'linux/kthread.h':'''#pragma once
#include <stddef.h>
#include <stdbool.h>
#define container_of(p,t,m) ((t *)((char *)(p)-offsetof(t,m)))
struct kthread_work { void (*func)(struct kthread_work *);bool pending; };
struct kthread_worker { struct kthread_work *work; };
#define kthread_init_work(w,f) do { (w)->func=(f);(w)->pending=false; } while(0)
struct kthread_worker *kthread_create_worker_on_cpu(int,unsigned int,const char *,...);
bool kthread_queue_work(struct kthread_worker *,struct kthread_work *);
''',
      'linux/mutex.h':'#pragma once\nstruct mutex { int unused; };\n',
      'linux/string.h':'#include <string.h>\nvoid memzero_explicit(void *,size_t);\n',
      'linux/of.h':'''#pragma once
struct device_node { const char *compatible;unsigned int args_count,args[3];struct device_node *parent; };
int of_device_is_compatible(const struct device_node *,const char *);void of_node_put(struct device_node *);
''',
      'linux/of_irq.h':'#pragma once\n#include <linux/of.h>\nstruct of_phandle_args { struct device_node *np;unsigned int args_count,args[3]; };int of_irq_parse_one(const struct device_node *,int,struct of_phandle_args *);\n',
      'linux/platform_device.h':'#pragma once\n#include <linux/of.h>\nstruct platform_device { struct { struct device_node *of_node; } dev; };int platform_get_irq(struct platform_device *,int);\n',
      'linux/irq.h':'#pragma once\nstruct irq_data { unsigned long hwirq; };struct irq_data *irq_get_irq_data(unsigned int);\n#define irqd_to_hwirq(d) ((d)->hwirq)\n#define IRQ_TYPE_LEVEL_HIGH 4\nunsigned int irq_get_trigger_type(unsigned int);\n',
      'linux/interrupt.h':'''#pragma once
typedef int irqreturn_t;
#define IRQ_NONE 0
#define IRQ_HANDLED 1
#define IRQF_NO_AUTOEN 0x00080000
struct cpumask { int unused; };
const struct cpumask *cpumask_of(unsigned int);
int request_irq(unsigned int,irqreturn_t (*)(int,void *),unsigned long,const char *,void *);
int irq_set_affinity(unsigned int,const struct cpumask *);void free_irq(unsigned int,void *);
void enable_irq(unsigned int);void disable_irq_nosync(unsigned int);
''',
      'linux/err.h':'#pragma once\n#define ERR_PTR(e) ((void *)(long)(e))\n#define IS_ERR(p) ((unsigned long)(p)>(unsigned long)-4096L)\n#define PTR_ERR(p) ((long)(p))\n',
      'linux/cpu.h':'#include <linux/types.h>\nvoid cpus_read_lock(void);void cpus_read_unlock(void);unsigned int num_online_cpus(void);bool cpu_online(unsigned int);\n',
      'linux/preempt.h':'unsigned int get_cpu(void);void put_cpu(void);\n',
      'asm/barrier.h':'#define smp_mb() __atomic_thread_fence(__ATOMIC_SEQ_CST)\n',
      'linux/atomic.h':'''#pragma once
#include <linux/types.h>
typedef struct { int value; } atomic_t;
#define atomic_set(p,v) __atomic_store_n(&(p)->value,(v),__ATOMIC_RELEASE)
#define atomic_read(p) __atomic_load_n(&(p)->value,__ATOMIC_ACQUIRE)
#define atomic_xchg(p,v) __atomic_exchange_n(&(p)->value,(v),__ATOMIC_ACQ_REL)
#define atomic_or(v,p) ((void)__atomic_fetch_or(&(p)->value,(v),__ATOMIC_ACQ_REL))
#define xchg(p,v) __atomic_exchange_n((p),(v),__ATOMIC_ACQ_REL)
''',
    }
    for name,value in shims.items():(inc/name).write_text(value)
    prior=[ROOT/f'reports/kernel-ack-trustedcore-{n}-tests.json' for n in ['notify','wait']]
    for report in prior:
        for name,digest in json.loads(report.read_text())['inputs'].items():assert sha(ROOT/name)==digest,name
    tee=ROOT/'device/huawei/lya/ack/tee';production=[tee/f'lya-trustedcore-{n}.c' for n in ['notify','wait','notify-worker','notify-irq']]
    test=ROOT/'scripts/tests/ack-trustedcore-notify-worker-test.c';binary=out/'test'
    fixture=WORK/'tee-port/wait-tests'
    subprocess.run(['cc','-std=gnu11','-O1','-g','-Wall','-Wextra','-Werror','-fsanitize=address,undefined',
        '-fno-pie','-no-pie','-pthread','-I'+str(inc),'-I'+str(fixture/'include'),'-I'+str(fixture),'-I'+str(tee),
        str(test),*[str(p) for p in production],'-o',str(binary)],check=True)
    run=subprocess.run([str(binary)],capture_output=True,text=True,check=True,timeout=30,env=dict(os.environ,ASAN_OPTIONS='detect_leaks=1'))
    expected='TRUSTEDCORE_NOTIFY_WORKER_PASS arm_guards=8 routing_paths=8 bounded_events=141 fault_paths=6'
    assert run.stdout.splitlines()[-1]==expected,run.stdout
    assert not run.stderr,run.stderr
    (out/'host.log').write_text(run.stdout)
    inputs=[Path(__file__),test,ROOT/'scripts/tests/ack-trustedcore-wait-test.c',*production,
        *[tee/f'lya-trustedcore-{n}.h' for n in ['notify-worker','notify','wait','mailbox']],*prior,*[inc/n for n in shims]]
    report=dict(status='native_notification_irq_worker_and_routing_passed_host',output=expected,
        arm_guards=8,routing_paths=8,bounded_events=141,fault_paths=6,
        inputs={str(p.relative_to(ROOT)):sha(p) for p in inputs},sanitizers=['address','undefined','leak'],
        firmware_calls_made=False,hardware_tested=False,
        limits=['Actual IRQ/router/reader/waiter source executes with synthetic IRQ, DT, kthread, cache and shadow/timer fixtures.',
                'No real IRQ is requested and no firmware memory is registered; native scheduling/IRQ routing still needs hardware proof.',
                'Timer and shadow callbacks must enqueue their real work without waiting on this notification worker.',
                'The owner and published page remain boot-lifetime. No automatic probe/initcall or published-owner destructor is installed.'])
    (ROOT/'reports/kernel-ack-trustedcore-notify-worker-tests.json').write_text(json.dumps(report,indent=2)+'\n')
    print('ACK_TRUSTEDCORE_NOTIFY_WORKER_HOST_PASS')


if __name__=='__main__':main()
