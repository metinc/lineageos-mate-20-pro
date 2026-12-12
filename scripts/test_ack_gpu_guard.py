#!/usr/bin/env python3
"""Exercise the real GPU guard callback with mocked kernel interfaces."""
from pathlib import Path
import subprocess
import tempfile
from import_lya_battery_lookup import function

root = Path(__file__).resolve().parents[1]
src = (root / 'device/huawei/lya/ack/gpu/lya-gpu-resources.c').read_text()
start = src.index('static void lya_gpu_thermal_poll(')
end = src.index('\nstatic int lya_gpu_regulator_is_enabled', start)
defines = '\n'.join(line for line in src.splitlines() if line.startswith('#define LYA_GPU_'))
code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <errno.h>
#define LYA_GPU_MIN_KHZ 139000U
#define LYA_GPU_SELECTED_KHZ LYA_GPU_MIN_KHZ
#define HWPROT_ACT_SHUTDOWN 1
#define WRITE_ONCE(a,b) ((a)=(b))
#define container_of(ptr,type,member) ((type *)((char *)(ptr)-offsetof(type,member)))
struct work_struct {int dummy;};
struct delayed_work {struct work_struct work;};
struct lya_gpu_resources {void *dev,*owner,*pctrl;int lock;struct delayed_work thermal_work;bool enabled,faulted,clock_ready;unsigned int result_khz,rate_khz;};
struct regulator_dev {struct lya_gpu_resources *r;};
static int temp_ret,vote_ret,schedules,shutdowns,vote_calls,pctrl_ret,pctrl_calls,power_ret,power_calls;static unsigned vote_actual;
static struct delayed_work *to_delayed_work(struct work_struct *w) {return container_of(w,struct delayed_work,work);}
static void mutex_lock(int *p) {assert(!*p);*p=1;}
static void mutex_unlock(int *p) {assert(*p);*p=0;}
static int lya_gpu_check_temperature(struct lya_gpu_resources *r,int limit) {(void)r;assert(limit==LYA_GPU_SHUTDOWN_MC || limit==LYA_GPU_START_LIMIT_MC);return temp_ret;}
static int lya_gpu_vote_min(void *o,unsigned *a) {(void)o;vote_calls++;*a=vote_actual;return vote_ret;}
static void *rdev_get_drvdata(struct regulator_dev *r) {return r->r;}
static int lya_gpu_pctrl_set(void *p,bool on) {(void)p;(void)on;pctrl_calls++;return pctrl_ret;}
static int lya_gpu_power_set(void *p,bool on) {(void)p;(void)on;power_calls++;return power_ret;}
static int msecs_to_jiffies(int ms) {return ms;}
static void schedule_delayed_work(struct delayed_work *w,int ms) {(void)w;assert(ms==1000);schedules++;}
static void __hw_protection_trigger(const char *reason,int delay,int action) {
 assert(reason && delay==LYA_GPU_FORCE_SHUTDOWN_MS && action==HWPROT_ACT_SHUTDOWN);shutdowns++;
}
#define dev_emerg(dev,fmt,...) ((void)(dev))
'''
# Put production limits before the mocks that refer to them.
code = code.replace('#define LYA_GPU_MIN_KHZ', defines + '\n#define LYA_GPU_MIN_KHZ')
code += function(src,'lya_gpu_apply_vote') + src[start:end] + r'''
int main(void) {
 struct lya_gpu_resources r={0};
 lya_gpu_thermal_poll(&r.thermal_work.work);assert(!schedules && !shutdowns && !vote_calls);
 r.enabled=true;vote_actual=128000;lya_gpu_thermal_poll(&r.thermal_work.work);
 assert(schedules==1 && !shutdowns && !r.faulted && vote_calls==1 && !r.lock);
 temp_ret=-EOVERFLOW;lya_gpu_thermal_poll(&r.thermal_work.work);
 assert(shutdowns==1 && r.faulted && schedules==1 && vote_calls==1 && !r.lock);
 r.faulted=false;temp_ret=0;vote_ret=-EIO;lya_gpu_thermal_poll(&r.thermal_work.work);
 assert(shutdowns==2 && r.faulted && schedules==1 && !r.lock);
 r.faulted=false;vote_ret=0;vote_actual=144000;lya_gpu_thermal_poll(&r.thermal_work.work);
 assert(shutdowns==3 && r.faulted && schedules==1 && !r.lock);
 r.faulted=false;vote_actual=0;lya_gpu_thermal_poll(&r.thermal_work.work);
 assert(shutdowns==4 && r.faulted && schedules==1 && !r.lock);
 struct lya_gpu_resources s={.clock_ready=true};struct regulator_dev reg={.r=&s};
 vote_actual=144000;temp_ret=0;power_ret=0;
 assert(lya_gpu_regulator_enable(&reg)==-EBUSY && !s.enabled && !s.faulted);
 assert(!power_calls && !pctrl_calls && shutdowns==4);
 vote_actual=0;
 assert(lya_gpu_regulator_enable(&reg)==-EBUSY && !power_calls && !pctrl_calls);
 vote_ret=-EIO;vote_actual=128000;
 assert(lya_gpu_regulator_enable(&reg)==-EIO && !power_calls && !pctrl_calls);
 vote_ret=0;
 assert(lya_gpu_regulator_enable(&reg)==0 && s.enabled && !s.faulted && schedules==2);
 power_ret=-ETIMEDOUT;
 assert(lya_gpu_regulator_disable(&reg)==-ETIMEDOUT && s.enabled && s.faulted && shutdowns==5 && !s.lock);
 s=(struct lya_gpu_resources){.clock_ready=true};
 assert(lya_gpu_regulator_enable(&reg)==-ETIMEDOUT && !s.enabled && s.faulted && shutdowns==6 && !s.lock);
 s=(struct lya_gpu_resources){.clock_ready=true};temp_ret=-EOVERFLOW;
 assert(lya_gpu_regulator_enable(&reg)==-EOVERFLOW && !s.enabled && !s.faulted && shutdowns==6);
 s=(struct lya_gpu_resources){.enabled=true};temp_ret=0;power_ret=0;pctrl_ret=-EIO;
 assert(lya_gpu_regulator_disable(&reg)==-EIO && s.enabled && s.faulted && shutdowns==7 && !s.lock);
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-gpu-guard-') as tmp:
    p = Path(tmp)
    for selected in (139000, 208000):
        variant = code
        if selected == 208000:
            variant = (variant.replace('#define LYA_GPU_SELECTED_KHZ LYA_GPU_MIN_KHZ',
                                       '#define LYA_GPU_SELECTED_KHZ 208000U')
                       .replace('128000', '208000').replace('144000', '224000'))
        (p / 'test.c').write_text(variant)
        subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                        str(p / 'test.c'), '-o', str(p / 'test')], check=True)
        subprocess.run([str(p / 'test')], check=True)
print('GPU guard: temperature, clock vote and timed shutdown paths passed')
