/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <linux/errno.h>
#include <linux/arm-smccc.h>
#include "lya-trustedcore-startup.h"
#include "bootstrap-fixtures.h"

u32 crc32_le(u32 crc,const void *data,size_t size)
{
	const unsigned char *p=data;
	while(size--) { crc^=*p++;for(unsigned int b=0;b<8;++b) crc=(crc>>1)^((crc&1)?0xedb88320U:0); }
	return crc;
}
void memzero_explicit(void *p,size_t n) { volatile unsigned char *q=p;while(n--) *q++=0; }
unsigned int model_get_cpu(void) { assert(0);return 0; }
void model_put_cpu(void) { assert(0); }
void model_barrier(int kind) { (void)kind;assert(0); }
void model_smc(unsigned long a0,unsigned long a1,unsigned long a2,unsigned long a3,
	       unsigned long a4,unsigned long a5,unsigned long a6,unsigned long a7,struct arm_smccc_res *r)
{ (void)a0;(void)a1;(void)a2;(void)a3;(void)a4;(void)a5;(void)a6;(void)a7;(void)r;assert(0); }

/* Actual CFC readiness/binding functions, extracted verbatim. The host
 * anchors below are fixtures only and are never linked into a phone image. */
#define LYA_TC_CFC_TEXT_FN
#define READ_ONCE(x) (x)
#define smp_load_acquire(p) (*(p))
#define smp_store_release(p,v) (*(p)=(v))
struct clock_model { int unused; };
struct clock_bulk_model { struct clock_model *clk; };
struct lya_tc_cfc_provider {
	struct clock_bulk_model clocks[2];
	const struct lya_tc_bootstrap *binding;
	bool clocks_enabled;
};
static struct lya_tc_cfc_provider provider_object,*provider;
static int clock_status;
static bool cpu0_online = true;
void model_cpus_read_lock(void) { assert(0); }
void model_cpus_read_unlock(void) { assert(0); }
bool model_cpu_online(unsigned int cpu) { return !cpu && cpu0_online; }
long work_on_cpu(unsigned int cpu, long (*run)(void *), void *arg)
{ (void)cpu;(void)run;(void)arg;assert(0);return 0; }
#define cpu_online(cpu) model_cpu_online(cpu)
#define ARRAY_SIZE(array) (sizeof(array) / sizeof((array)[0]))
static int clk_bulk_prepare_enable(unsigned int count, struct clock_bulk_model *clocks)
{ assert(count==2 && clocks==provider_object.clocks);return 0; }
static int lya_cfc_clocks_health(struct clock_model *at,struct clock_model *apb)
{ (void)at;(void)apb;return clock_status; }
_Alignas(524288) char __cfc_area_start[524288];
_Alignas(4096) char __cfc_rules_start[784];
extern char __cfc_audit_start[],__cfc_audit_stop[],__cfc_rules_stop[];
__asm__(".global __cfc_audit_start\n.set __cfc_audit_start, __cfc_area_start\n"
        ".global __cfc_audit_stop\n.set __cfc_audit_stop, __cfc_area_start + 16\n"
        ".global __cfc_rules_stop\n.set __cfc_rules_stop, __cfc_rules_start + 784\n");
#include "cfc-binding.inc"

struct fixture {
	struct lya_tc_startup startup;
	void *page;
	u64 phys;
	unsigned int failure,allocated,freed,cleaned,invalidated,entered,completed;
	char order[32];unsigned int length;
};
static int zero(const void *p,size_t n) { const unsigned char *v=p;while(n--) if(*v++) return 0;return 1; }
static void event(struct fixture *f,char value) { assert(f->length<sizeof(f->order));f->order[f->length++]=value; }
static int describe(void *ctx,struct lya_tc_startup_layout *l)
{
	struct fixture *f=ctx;event(f,'D');
	if(f->failure==1) return -ENODATA;
	*l=(struct lya_tc_startup_layout){.code=__cfc_area_start,.rules=__cfc_rules_start,
		.audit_begin=(unsigned long)__cfc_audit_start,.audit_end=(unsigned long)__cfc_audit_stop,
		.physical={.code_phys=0x20000000,.code_bytes=524288,.rules_phys=0x30000000,.rules_bytes=784}};
	if(f->failure==2) l->audit_end=l->audit_begin;
	return 0;
}
static int ready(void *ctx)
{ struct fixture *f=ctx;event(f,'R');return lya_tc_cfc_startup_ready(); }
static void *allocate(void *ctx,u64 *physical)
{
	struct fixture *f=ctx;event(f,'A');if(f->failure==4) return NULL;
	assert(!f->page);f->page=aligned_alloc(4096,4096);assert(f->page);memset(f->page,0,4096);
	*physical=f->failure==5?0x20000000:f->phys;f->allocated++;return f->page;
}
static void release(void *ctx,void *page)
{
	struct fixture *f=ctx;event(f,'X');assert(lya_tc_bootstrap_page_releasable(&f->startup.boot));
	assert(page==f->page && zero(page,4096));free(page);f->page=NULL;f->freed++;
}
static int clean(void *ctx,const void *p,unsigned int bytes)
{
	struct fixture *f=ctx;f->cleaned++;
	if(f->cleaned==1) { event(f,'C');assert(p==__cfc_area_start && bytes==524288); }
	else if(f->cleaned==2) { event(f,'L');assert(p==__cfc_rules_start && bytes==784); }
	else { event(f,'Q');assert(p==f->page && bytes==4096); }
	if(f->cleaned<=3) assert(f->startup.boot.phase==LYA_TC_BOOT_PREPARED && !f->entered);
	else {
		assert(f->invalidated==1 && f->entered && f->cleaned==4);
		assert(zero(f->startup.boot.queue->in,sizeof(f->startup.boot.queue->in)));
		assert(zero(f->startup.boot.queue->out,sizeof(f->startup.boot.queue->out)));
	}
	if((f->failure>=6 && f->failure<=8 && f->cleaned==f->failure-5) || (f->failure==14 && f->cleaned==4)) return -EIO;
	return 0;
}
static int invalidate(void *ctx,void *page,unsigned int bytes)
{
	struct fixture *f=ctx;event(f,'I');assert(page==f->page && bytes==4096 && f->startup.boot.phase==LYA_TC_BOOT_PUBLISHED);
	f->invalidated++;return f->failure==11?-EIO:0;
}
static int enter(void *ctx,const struct lya_tc_smc_frame *frame,struct lya_tc_smc_reply *reply)
{
	struct fixture *f=ctx;event(f,'S');assert(f->startup.boot.phase==LYA_TC_BOOT_PUBLISHED && !f->freed);
	assert(frame->x[0]==LYA_TC_TSP_REQUEST && frame->x[1]==f->phys && frame->x[2]==15 && frame->x[3]==f->phys>>32);
	f->entered++;
	if(f->failure==9) return -EIO;
	*reply=(struct lya_tc_smc_reply){.a={f->failure==10?LYA_TC_TSP_REQUEST:0xb2000009U,0,0,0}};
	if(f->failure==10) return 0;
	struct lya_tc_root_crypto root=fixture_data[0].root;u32 crc=fixture_data[0].crc;
	assert(crc32_le(0,&root,sizeof(root))==crc);
	memcpy(f->startup.boot.queue->in,&crc,4);
	memcpy((unsigned char *)f->startup.boot.queue->in+4,&root,sizeof(root));
	u32 flag=f->failure==13?LYA_TC_CFC_DISABLED:LYA_TC_CFC_ENABLED;
	memcpy(f->startup.boot.queue->out,&flag,4);
	if(f->failure==12) ((unsigned char *)f->startup.boot.queue->in)[4]^=1;
	if(f->failure==19) reply->a[0]=LYA_TC_TSP_CRASH;
	return 0;
}
static int complete(void *ctx,const struct lya_tc_bootstrap *b)
{
	struct fixture *f=ctx;event(f,'F');f->completed++;
	assert(b==&f->startup.boot && b->phase==LYA_TC_BOOT_READY && b->cfc_enabled && f->cleaned==4);
	if(f->failure==15) clock_status=-EIO;
	return lya_tc_cfc_bind_bootstrap(b);
}
static struct lya_tc_startup_ops operations(struct fixture *f)
{
	return (struct lya_tc_startup_ops){f,describe,ready,allocate,release,clean,invalidate,complete,{f,enter}};
}
static void reset(struct fixture *f,unsigned int failure)
{
	*f=(struct fixture){.failure=failure,.phys=0x123450000};provider_object=(struct lya_tc_cfc_provider){0};
	provider=&provider_object;clock_status=failure==3?-EIO:0;cpu0_online=failure!=17;
	if(failure==18) provider=NULL;
}
int main(void)
{
	unsigned int failures=0;
	struct fixture f;reset(&f,0);struct lya_tc_startup_ops io=operations(&f);
	assert(lya_tc_startup_run(&f.startup,&io,3)==0);
	assert(f.startup.boot.phase==LYA_TC_BOOT_READY && f.startup.boot.cfc_enabled && provider->binding==&f.startup.boot);
	assert(!memcmp(&f.startup.boot.root,&fixture_data[0].root,sizeof(f.startup.boot.root)));
	assert(f.length==10 && !memcmp(f.order,"DRACLQSIQF",10));
	unsigned int length=f.length;assert(lya_tc_startup_run(&f.startup,&io,3)==-EALREADY && f.length==length);
	assert(lya_tc_cfc_bind_bootstrap(&f.startup.boot)==-EALREADY);
	struct fixture second={.phys=0x123460000};struct lya_tc_startup_ops other=operations(&second);
	assert(lya_tc_startup_run(&second.startup,&other,3)==-EBUSY && !second.allocated && !second.entered);
	free(f.page);
	for(unsigned int failure=1;failure<=19;++failure) {
		if(failure==16) continue;
		reset(&f,failure);io=operations(&f);assert(lya_tc_startup_run(&f.startup,&io,3)<0);
		if(failure<9 || failure==17 || failure==18) {
			assert(f.startup.boot.phase==LYA_TC_BOOT_NEW && !f.startup.boot.queue && !f.entered);
			assert(f.allocated==f.freed);
		} else {
			assert(f.startup.boot.phase==LYA_TC_BOOT_POISONED && f.startup.smc.poisoned && f.page && !f.freed);
			assert(!f.startup.boot.cfc_enabled && zero(&f.startup.boot.root,sizeof(f.startup.boot.root)));
			assert(!lya_tc_bootstrap_page_releasable(&f.startup.boot));
			unsigned int count=f.length;assert(lya_tc_startup_run(&f.startup,&io,3)==-EIO && count==f.length);
			if(failure==9 || failure==10 || failure==19) assert(!f.invalidated && f.cleaned==3);
			if(failure==11) assert(f.cleaned==3);
			if(failure==12 || failure==13 || failure==14 || failure==15) assert(f.cleaned==4);
			if(failure==10) assert(f.entered==3);
			/* Synthetic peer teardown only, NOT a production cleanup API. */
			free(f.page);
		}
		assert(!provider || !provider->binding);++failures;
	}
	reset(&f,0);io=operations(&f);assert(lya_tc_startup_run(NULL,&io,3)==-EINVAL);
	assert(lya_tc_startup_run(&f.startup,NULL,3)==-EINVAL);
	assert(lya_tc_startup_run(&f.startup,&io,0)==-EINVAL);
	io.complete=NULL;assert(lya_tc_startup_run(&f.startup,&io,3)==-EINVAL && !f.length);
	printf("TRUSTEDCORE_STARTUP_PASS complete_paths=1 retained_and_unpublished_failures=%u invalid_cases=4\n",failures);
	return 0;
}
