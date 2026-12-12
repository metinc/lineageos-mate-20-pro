/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <limits.h>
#include <pthread.h>
#include <sched.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <linux/arm-smccc.h>
#include <linux/errno.h>
#include "lya-trustedcore-secs.h"

struct frame { u64 service,command,length,subfunction; };
struct peer { struct frame frames[8192];unsigned int calls,fail_at;int failure; };
static struct peer now,old;
static _Thread_local struct peer *active;
static _Thread_local unsigned int model_cpu,hotplug;
static unsigned int model_online=1;
static bool online0=true;
void model_cpus_read_lock(void) { assert(!hotplug);hotplug=1; }
void model_cpus_read_unlock(void) { assert(hotplug);hotplug=0; }
bool model_cpu_online(unsigned int cpu) { return cpu ? cpu < model_online : online0; }
long work_on_cpu(unsigned int cpu, long (*run)(void *), void *arg)
{
	unsigned int saved = model_cpu;
	long ret;

	assert(hotplug && model_cpu_online(cpu));
	model_cpu = cpu;
	ret = run(arg);
	model_cpu = saved;
	return ret;
}
void model_mutex_init(struct mutex *m) { assert(!pthread_mutex_init(&m->value,NULL)); }
void model_mutex_lock(struct mutex *m) { assert(!pthread_mutex_lock(&m->value)); }
void model_mutex_unlock(struct mutex *m) { assert(!pthread_mutex_unlock(&m->value)); }
static int record(u64 service,u64 command,u64 length,u64 sub)
{
	assert(active && active->calls<8192 && service==LYA_TC_SECS_SERVICE && !length && sub==LYA_TC_SECS_SUBFUNCTION);
	active->frames[active->calls++]=(struct frame){service,command,length,sub};
	return active->calls==active->fail_at?active->failure:0;
}
void model_smc(unsigned long a0,unsigned long a1,unsigned long a2,unsigned long a3,
	       unsigned long a4,unsigned long a5,unsigned long a6,unsigned long a7,
	       struct arm_smccc_res *r)
{
	assert(hotplug && !a4 && !a5 && !a6 && !a7);
	if (model_cpu)
		assert(model_cpu == 1 && a1 == LYA_TC_SECS_CLOCK_ENABLE);
	r->a0=(unsigned long)record(a0,a1,a2,a3);r->a1=r->a2=r->a3=0;
}

/* Original device-specific branch; unsupported regulator/DVFS stubs abort
 * if reached. The real frequency guard and CPU0 timer setup are retained. */
#define pr_err(...) ((void)0)
#define dev_err(...) ((void)0)
#define ACCESS_REGISTER_FN_MAIN_ID LYA_TC_SECS_SERVICE
#define ACCESS_REGISTER_FN_SUB_ID_SECS_POWER_CTRL LYA_TC_SECS_SUBFUNCTION
#define SECS_POWER_UP LYA_TC_SECS_POWER_UP
#define SECS_POWER_DOWN LYA_TC_SECS_POWER_DOWN
#define SECS_SECCLK_EN LYA_TC_SECS_CLOCK_ENABLE
#define SECS_SECCLK_DIS LYA_TC_SECS_CLOCK_DISABLE
#define SECS_CPU0 0
#define SECS_ONLY_CPU0_ONLINE 0xe5a5
#define SECS_OTHER_CPU_ONLINE 0xa5e5
#define SECS_SUSPEND_STATUS 0xa5a5
#define SECS_TRIGGER_TIMER 100
#define SECS_HIGH_FREQ_INDEX 0
#define SECS_LOW_TEMP_FREQ_INDEX 1
#define SECS_LOW_VOLT_FREQ_INDEX 2
#define SECS_FREQ_MAX 3
#define for_each_online_cpu(cpu) for((cpu)=0;(cpu)<(int)model_online;++(cpu))
struct timer_model { unsigned long expires;bool pending; };
static struct timer_model secs_timer;
static int timer_pending(struct timer_model *t) { return t->pending; }
static void add_timer_on(struct timer_model *t,int cpu) { (void)t;(void)cpu;assert(0); }
static void del_timer_sync(struct timer_model *t) { assert(!t->pending); }
static DEFINE_MUTEX(secs_timer_lock);
static DEFINE_MUTEX(secs_count_lock);
static DEFINE_MUTEX(secs_mutex_lock);
static DEFINE_MUTEX(secs_freq_lock);
static unsigned long g_secs_power_ctrl_count,g_secs_suspend_status;
static void *secs_np,*secs_dev,*secs_clk;
static int regu_burning;
static void *of_get_property(void *np,const char *name,void *size)
{ (void)np;(void)size;return !strcmp(name,"secs-atfd-power-ctrl")?(void *)1:NULL; }
static int of_property_read_u32_array(void *np,const char *name,u32 *data,unsigned int count)
{ (void)np;(void)name;(void)data;(void)count;assert(0);return -EINVAL; }
static int clk_set_rate(void *clk,unsigned int rate) { (void)clk;(void)rate;assert(0);return -EINVAL; }
static int clk_prepare_enable(void *clk) { (void)clk;assert(0);return -EINVAL; }
static void clk_disable_unprepare(void *clk) { (void)clk;assert(0); }
static int devm_regulator_bulk_get(void *dev,int count,void *reg)
{ (void)dev;(void)count;(void)reg;assert(0);return -EINVAL; }
static int regulator_bulk_enable(int count,void *reg) { (void)count;(void)reg;assert(0);return -EINVAL; }
static int regulator_bulk_disable(int count,void *reg) { (void)count;(void)reg;assert(0);return -EINVAL; }
static int atfd_hisi_service_access_register_smc(u64 service,u64 command,u64 length,u64 sub)
{ return record(service,command,length,sub); }
#include "legacy-secs.h"

static struct lya_tc_secs owner;
static struct lya_tc_secs_io io;
static void init(void)
{
	assert(!hotplug);
	if(owner.initialized) assert(!pthread_mutex_destroy(&owner.lock.value));
	memset(&owner,0,sizeof(owner));memset(&now,0,sizeof(now));memset(&old,0,sizeof(old));
	g_secs_power_ctrl_count=0;g_secs_suspend_status=0;secs_timer.pending=false;
	model_cpu=0;model_online=1;online0=true;
	assert(lya_tc_secs_native_io(&io)==0 && lya_tc_secs_init(&owner,&io)==0);active=&now;
}
static void same(void)
{
	assert(!hotplug && !owner.poisoned && owner.users==g_secs_power_ctrl_count);
	assert(now.calls==old.calls && !memcmp(now.frames,old.frames,now.calls*sizeof(now.frames[0])));
}
static void get_both(void)
{ active=&old;assert(hisi_secs_power_on()==0);active=&now;assert(lya_tc_secs_get(&owner)==0);same(); }
static void put_both(void)
{ active=&old;assert(hisi_secs_power_down()==0);active=&now;assert(lya_tc_secs_put(&owner)==0);same(); }
static void *worker(void *unused)
{
	(void)unused;active=&now;
	for(unsigned int i=0;i<128;++i) { assert(lya_tc_secs_get(&owner)==0);sched_yield();assert(lya_tc_secs_put(&owner)==0); }
	assert(!hotplug);return NULL;
}

static void run_renewal(void)
{
	struct delayed_work *renewal = &owner.renewal;

	assert(renewal->pending);
	renewal->pending = false;
	renewal->work.run(&renewal->work);
}
int main(void)
{
	unsigned int sequences=0,failures=0,topology=0;
	for(unsigned int pattern=0;pattern<32;++pattern) {
		init();unsigned int seed=pattern+1;
		for(unsigned int i=0;i<64;++i) {
			seed=seed*1664525U+1013904223U;
			if(!owner.users || ((seed>>20)&1 && owner.users<5)) get_both();else put_both();
		}
		while(owner.users)
			put_both();
		assert(!owner.power_held && !owner.clock_held);++sequences;
	}
	for(unsigned int stage=1;stage<=4;++stage) {
		init();now.fail_at=old.fail_at=stage;now.failure=old.failure=-33;
		if(stage>2) get_both();
		active=&old;int original=stage<=2?hisi_secs_power_on():hisi_secs_power_down();active=&now;
		int ret=stage<=2?lya_tc_secs_get(&owner):lya_tc_secs_put(&owner);
		assert(original!=0 && ret<0 && owner.poisoned && !hotplug);
		assert(now.calls==stage && old.calls==stage && !memcmp(now.frames,old.frames,stage*sizeof(now.frames[0])));
		assert(owner.users==(stage<=2?0U:1U));
		assert(owner.power_held==(stage!=1));assert(owner.clock_held==(stage==3));
		assert(lya_tc_secs_get(&owner)==-EIO && lya_tc_secs_put(&owner)==-EIO && now.calls==stage);++failures;
	}
	init();model_online=8;online0=false;
	assert(lya_tc_secs_get(&owner)==-ENODEV && owner.poisoned && !now.calls && !hotplug);++topology;
	init();model_online=8;model_cpu=7;
	assert(lya_tc_secs_get(&owner)==0 && owner.renewal.pending && now.calls==2 && model_cpu==7);
	assert(lya_tc_secs_get(&owner)==0 && lya_tc_secs_put(&owner)==0 && now.calls==2);
	run_renewal();
	assert(owner.renewal.pending && now.calls==3 && model_cpu==7);
	assert(lya_tc_secs_put(&owner)==0 && !owner.renewal.pending && now.calls==5);++topology;
	init();model_online=8;
	assert(lya_tc_secs_get(&owner)==0);
	now.fail_at=3;now.failure=-ENXIO;
	run_renewal();
	assert(!owner.renewal.pending && owner.renewal_error==-ENXIO && now.calls==3);
	assert(lya_tc_secs_put(&owner)==-EIO && owner.poisoned && owner.clock_held && owner.power_held);
	assert(lya_tc_secs_get(&owner)==-EIO && now.calls==3);++topology;
	init();assert(lya_tc_secs_put(&owner)==-EINVAL && !now.calls && !owner.poisoned);
	owner.users=UINT_MAX;owner.power_held=owner.clock_held=true;
	assert(lya_tc_secs_get(&owner)==-EOVERFLOW && !now.calls && !owner.poisoned);
	init();now.fail_at=1;now.failure=1;assert(lya_tc_secs_get(&owner)==-EIO && owner.poisoned);
	assert(lya_tc_secs_init(&owner,&io)==-EBUSY);
	assert(lya_tc_secs_native_io(NULL)==-EINVAL);assert(lya_tc_secs_init(NULL,&io)==-EINVAL);
	assert(lya_tc_secs_get(NULL)==-EINVAL && lya_tc_secs_put(NULL)==-EINVAL);
	assert(io.command(NULL,0)==-EINVAL && !hotplug);
	init();pthread_t tasks[8];
	for(unsigned int i=0;i<8;++i) assert(!pthread_create(&tasks[i],NULL,worker,NULL));
	for(unsigned int i=0;i<8;++i) assert(!pthread_join(tasks[i],NULL));
	assert(!owner.users && !owner.power_held && !owner.clock_held && !owner.poisoned && now.calls && now.calls%4==0);
	for(unsigned int i=0;i<now.calls;i+=4) {
		assert(now.frames[i].command==LYA_TC_SECS_POWER_UP && now.frames[i+1].command==LYA_TC_SECS_CLOCK_ENABLE);
		assert(now.frames[i+2].command==LYA_TC_SECS_CLOCK_DISABLE && now.frames[i+3].command==LYA_TC_SECS_POWER_DOWN);
	}
	assert(!pthread_mutex_destroy(&owner.lock.value));
	printf("TRUSTEDCORE_SECS_PASS original_sequences=%u failures=%u topology=%u concurrent_cycles=1024\n",sequences,failures,topology);
	return 0;
}
