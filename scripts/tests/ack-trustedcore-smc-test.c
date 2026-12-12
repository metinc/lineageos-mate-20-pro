/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <linux/errno.h>
#include <linux/arm-smccc.h>
#include "lya-trustedcore-smc.h"

struct peer {
	struct lya_tc_smc_reply replies[8];
	struct lya_tc_smc_frame frames[16];
	unsigned int reply_count, calls, isb, wmb;
};
static struct peer *active;
static unsigned int cpu,preempt;
static bool cpu0_online = true;
unsigned int model_get_cpu(void) { assert(!preempt);preempt=1;return cpu; }
void model_put_cpu(void) { assert(preempt==1);preempt=0; }
void model_cpus_read_lock(void) { assert(!preempt); }
void model_cpus_read_unlock(void) { assert(!preempt); }
bool model_cpu_online(unsigned int n) { return !n && cpu0_online; }
long work_on_cpu(unsigned int n, long (*run)(void *), void *arg)
{
	unsigned int saved = cpu;
	long ret;

	assert(cpu0_online && n == 0 && !preempt);
	cpu = n;
	ret = run(arg);
	cpu = saved;
	return ret;
}
void model_barrier(int instruction) { if(instruction) active->isb++;else active->wmb++; }
static struct lya_tc_smc_reply enter(const struct lya_tc_smc_frame *f)
{
	assert(active->calls<16);
	active->frames[active->calls]=*f;
	unsigned int i=active->calls<active->reply_count?active->calls:active->reply_count-1;
	active->calls++;return active->replies[i];
}
void model_smc(unsigned long a0,unsigned long a1,unsigned long a2,unsigned long a3,
	       unsigned long a4,unsigned long a5,unsigned long a6,unsigned long a7,
	       struct arm_smccc_res *out)
{
	assert(preempt==1 && cpu==0);
	struct lya_tc_smc_frame f={.x={a0,a1,a2,a3,a4,a5,a6,a7}};
	struct lya_tc_smc_reply r=enter(&f);out->a0=r.a[0];out->a1=r.a[1];out->a2=r.a[2];out->a3=r.a[3];
}
/* The original C control flow is retained. Only its inline asm/register
 * bindings are replaced with a synthetic peer for host execution. */
#define noinline __attribute__((noinline))
#define tlogd(...) ((void)0)
#define isb() model_barrier(1)
#define wmb() model_barrier(0)
#define TSP_REQUEST LYA_TC_TSP_REQUEST
typedef u64 phys_addr_t;
static void legacy_smp_enter(u64 x0,u64 x1,u64 x2,u64 x3,u64 x4,
			     u64 *a0,u64 *a1,u64 *a2,u64 *a3)
{
	struct lya_tc_smc_frame f={.x={x0,x1,x2,x3,x4,0,0,0}};
	struct lya_tc_smc_reply r=enter(&f);*a0=r.a[0];*a1=r.a[1];*a2=r.a[2];*a3=r.a[3];
}
static u64 legacy_raw_enter(u64 x0,u64 x1,u64 x2,u64 x3)
{
	struct lya_tc_smc_frame f={.x={x0,x1,x2,x3,0,0,0,0}};return enter(&f).a[0];
}
#include "legacy-smc.h"

static void make_peer(struct peer *p,unsigned int preemptions,unsigned int exit)
{
	*p=(struct peer){.reply_count=preemptions+1};
	for(unsigned int i=0;i<=preemptions;++i) p->replies[i]=(struct lya_tc_smc_reply){.a={
		i<preemptions?LYA_TC_TSP_REQUEST:0xffff0001U,
		i<preemptions?LYA_TC_SMC_EXIT_PREEMPTED:exit,
		0x1234567800000000ULL+i,0xabcdef0100000000ULL+i}};
}
static int failed_entry(void *ctx,const struct lya_tc_smc_frame *f,struct lya_tc_smc_reply *r)
{ (void)ctx;(void)f;(void)r;return -EIO; }
int main(void)
{
	struct lya_tc_smc_io io;assert(lya_tc_smc_native_init(&io)==0);
	unsigned int compared=0,raw_cases=0,faults=0,invalid=0;
	const u64 callers[]={0,1,0xffffffffULL,0x123456789abcdef0ULL};
	const u64 targets[]={0,1,0xfedcba9876543210ULL};
	for(unsigned int op=0;op<5;++op) for(unsigned int initial=0;initial<4;++initial)
	for(unsigned int ca=0;ca<4;++ca) for(unsigned int target=0;target<3;++target)
	for(unsigned int ta=0;ta<2;++ta) for(unsigned int resumes=0;resumes<4;++resumes)
	for(unsigned int exit=0;exit<2;++exit) {
		struct peer old,now;make_peer(&now,resumes,exit?LYA_TC_SMC_EXIT_SHADOW:LYA_TC_SMC_EXIT_NORMAL);old=now;
		u64 task=ta?0xabcdef0000000001ULL:0;
		smc_cmd_ret_t legacy={initial,task,targets[target]};active=&old;
		int status=smp_smc_send(TSP_REQUEST,op,callers[ca],&legacy);
		struct lya_tc_smc_continuation cont={initial,task,targets[target]};
		struct lya_tc_smc_state state={0};u64 wire;active=&now;
		assert(lya_tc_smc_send(&io,&state,op,callers[ca],&cont,8,&wire)==0 && !state.poisoned);
		assert((uint32_t)status==wire && cont.exit==legacy.exit && cont.ta==legacy.ta && cont.target==legacy.target);
		assert(old.calls==now.calls && old.isb==now.isb && old.wmb==now.wmb);
		for(unsigned int i=0;i<now.calls;++i) {
			assert(!memcmp(old.frames[i].x,now.frames[i].x,5*sizeof(u64)));
			assert(!now.frames[i].x[5] && !now.frames[i].x[6] && !now.frames[i].x[7]);
		}
		assert(!preempt);++compared;
	}
	const u64 pages[]={0x10000000,0x123450000,0xfffffff000};
	for(unsigned int p=0;p<3;++p) for(unsigned int repeats=0;repeats<4;++repeats)
	for(unsigned int result=0;result<3;++result) {
		struct peer now={.reply_count=repeats+1},old;
		for(unsigned int i=0;i<=repeats;++i) now.replies[i].a[0]=i<repeats?LYA_TC_TSP_REQUEST:result==0?0:result==1?0xffff0001U:0x80000000U;
		old=now;active=&old;int status=raw_smc_send(TSP_REQUEST,pages[p],LYA_TC_SECURE_CONFIG,1);
		active=&now;struct lya_tc_smc_state state={0};u64 wire;
		assert(lya_tc_smc_config_call(&io,&state,pages[p],8,&wire)==0 && (u32)status==wire);
		assert(old.calls==now.calls);
		for(unsigned int i=0;i<now.calls;++i) {
			assert(!memcmp(old.frames[i].x,now.frames[i].x,4*sizeof(u64)));
			assert(!now.frames[i].x[4] && !now.frames[i].x[5] && !now.frames[i].x[6] && !now.frames[i].x[7]);
		}
		assert(now.isb==2*now.calls && now.wmb==2*now.calls && !preempt);++raw_cases;
	}
	for(unsigned int fault=0;fault<6;++fault) {
		struct peer p;make_peer(&p,0,LYA_TC_SMC_EXIT_NORMAL);active=&p;
		struct lya_tc_smc_state state={0};struct lya_tc_smc_continuation cont={0};u64 wire;
		if(fault==0) p.replies[0].a[1]=LYA_TC_SMC_EXIT_PREEMPTED;
		if(fault==1) p.replies[0].a[1]=3;
		if(fault==2) p.replies[0].a[0]=0xffffffffb200000bULL;
		if(fault==3) { cpu=1;cpu0_online=false; }
		struct lya_tc_smc_io use=io;if(fault==4) use.enter=failed_entry;
		int ret;
		if(fault==5) { p.replies[0].a[0]=LYA_TC_TSP_REQUEST;ret=lya_tc_smc_config_call(&use,&state,pages[0],3,&wire); }
		else ret=lya_tc_smc_send(&use,&state,LYA_TC_SMC_NORMAL,7,&cont,3,&wire);
		assert(ret<0 && state.poisoned && !preempt);
		assert(p.calls==(fault==3 || fault==4?0:fault==0 || fault==5?3:1));cpu=0;cpu0_online=true;
		unsigned int calls=p.calls;assert(lya_tc_smc_send(&io,&state,LYA_TC_SMC_NORMAL,7,&cont,3,&wire)==-EIO && p.calls==calls);++faults;
	}
	{
		struct peer raw={.reply_count=1,.replies={{{LYA_TC_TSP_CRASH,0xffff,0,0}}}};active=&raw;
		struct lya_tc_smc_state state={0};u64 wire;
		assert(lya_tc_smc_config_call(&io,&state,pages[0],3,&wire)==-EIO);
		assert(state.poisoned && raw.calls==1 && wire==LYA_TC_TSP_CRASH && !preempt);++faults;
	}
	struct peer p;make_peer(&p,0,0);active=&p;struct lya_tc_smc_state state={0};struct lya_tc_smc_continuation cont={0};u64 wire;
	assert(lya_tc_smc_native_init(NULL)==-EINVAL);++invalid;
	assert(lya_tc_smc_send(NULL,&state,0,1,&cont,3,&wire)==-EINVAL);++invalid;
	assert(lya_tc_smc_send(&io,NULL,0,1,&cont,3,&wire)==-EINVAL);++invalid;
	assert(lya_tc_smc_send(&io,&state,0,1,NULL,3,&wire)==-EINVAL);++invalid;
	assert(lya_tc_smc_send(&io,&state,0,1,&cont,0,&wire)==-EINVAL);++invalid;
	assert(lya_tc_smc_send(&io,&state,0,1,&cont,3,NULL)==-EINVAL);++invalid;
	assert(lya_tc_smc_send(&io,&state,5,1,&cont,3,&wire)==-EINVAL);++invalid;
	cont.exit=4;assert(lya_tc_smc_send(&io,&state,0,1,&cont,3,&wire)==-EINVAL);++invalid;cont.exit=0;
	assert(lya_tc_smc_config_call(&io,&state,0,3,&wire)==-EINVAL);++invalid;
	assert(lya_tc_smc_config_call(&io,&state,pages[0]+1,3,&wire)==-EINVAL && !p.calls);++invalid;
	p.replies[0].a[0]=0xabcdef1234567890ULL;
	cpu=7;
	assert(lya_tc_smc_send(&io,&state,0,1,&cont,3,&wire)==0 && wire==p.replies[0].a[0]);
	assert(cpu==7 && !preempt);
	cpu=0;
	printf("TRUSTEDCORE_SMC_PASS original_calls=%u original_config=%u fault_cases=%u invalid_cases=%u\n",compared,raw_cases,faults,invalid);
	return 0;
}
