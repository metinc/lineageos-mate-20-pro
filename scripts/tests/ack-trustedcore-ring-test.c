/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <limits.h>
#include <pthread.h>
#include <sched.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <linux/errno.h>
#include "lya-trustedcore-ring.h"

/* CPU0 model: no task switch inside preempt-disabled shared-word critical
 * sections. Secure peer operations explicitly use the same shared word.
 * This is not a secure-world/cache-coherence hardware simulation.
 */
static pthread_mutex_t cpu0=PTHREAD_MUTEX_INITIALIZER;
static _Thread_local unsigned int preemption;
struct spy {
	unsigned char *page;
	unsigned int timestamp,checksum,isb,wmb;
	int fail_timestamp,fail_checksum;
	bool jam_cleanup,corrupt_unlock,early_publish;
};
static _Thread_local struct spy *active;
void model_preempt_disable(void) { assert(!preemption);assert(!pthread_mutex_lock(&cpu0));++preemption; }
void model_preempt_enable(void) { assert(preemption==1);--preemption;assert(!pthread_mutex_unlock(&cpu0)); }
void model_relax(void) { assert(preemption==1);__atomic_signal_fence(__ATOMIC_SEQ_CST); }
void model_barrier(int instruction)
{
	assert(preemption==1);
	if(!active) return;
	if(instruction) active->isb++; else active->wmb++;
	if(active->corrupt_unlock) { uint32_t bad=2;memcpy(active->page+24,&bad,4); }
}
static u64 word64(struct spy *s, unsigned int offset)
{ u64 value;memcpy(&value,s->page+offset,8);return value; }
static int timestamp(void *ctx, struct lya_tc_command *cmd)
{
	struct spy *s=ctx;assert(!preemption);
	/* Inspect our reservation without racing a different CPU0 task. */
	model_preempt_disable();u64 bit=1ULL<<cmd->event_nr;
	assert((word64(s,0)&bit) && (word64(s,8)&bit) && !(word64(s,16)&bit));
	model_preempt_enable();
	__atomic_fetch_add(&s->timestamp,1,__ATOMIC_RELAXED);
	if(s->early_publish) { model_preempt_disable();u64 doing=word64(s,8)&~bit;memcpy(s->page+8,&doing,8);model_preempt_enable(); }
	if(s->jam_cleanup) { model_preempt_disable();uint32_t busy=1;memcpy(s->page+24,&busy,4);model_preempt_enable(); }
	if(s->fail_timestamp) return -1;
	cmd->pid+=0x1234;sched_yield();return 0;
}
static int checksum(void *ctx, struct lya_tc_command *cmd)
{
	struct spy *s=ctx;assert(!preemption);
	__atomic_fetch_add(&s->checksum,1,__ATOMIC_RELAXED);
	if(s->fail_checksum) return -1;
	cmd->chksum=cmd->pid^cmd->event_nr^0xabcdef01U;return 0;
}

/* Compatibility environment for the original queue helpers. */
#define EOK 0
#define tloge(...) ((void)0)
#define isb() model_barrier(1)
#define wmb() model_barrier(0)
#define preempt_disable() model_preempt_disable()
#define preempt_enable() model_preempt_enable()
#define cmpxchg(p,a,b) model_cmpxchg(p,a,b)
static uint32_t model_cmpxchg(uint32_t *p, uint32_t old, uint32_t new)
{ __atomic_compare_exchange_n(p,&old,new,0,__ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE);return old; }
#define MAX_SMC_CMD 19
#define DECLARE_BITMAP(name,bits) unsigned long name[1]
#define test_bit(i,p) ((*(p) >> (i)) & 1UL)
#define set_bit(i,p) (*(p) |= 1UL<<(i))
#define clear_bit(i,p) (*(p) &= ~(1UL<<(i)))
#define TEEC_PENDING LYA_TC_PENDING
#define TEEC_PENDING2 LYA_TC_PENDING2
#define SS_AGENT_MSG LYA_TC_SS_AGENT_MSG
#define MT_AGENT_MSG LYA_TC_MT_AGENT_MSG
#define SHADOW_AGENT_FLAG LYA_TC_SHADOW_AGENT_FLAG
typedef uint32_t smc_buf_lock_t;
typedef struct lya_tc_command TC_NS_SMC_CMD;
static int memcpy_s(void *d, size_t capacity, const void *s, size_t bytes)
{ assert(capacity>=bytes);memcpy(d,s,bytes);return 0; }
static int update_timestamp(TC_NS_SMC_CMD *cmd) { return timestamp(active,cmd); }
static int update_chksum(TC_NS_SMC_CMD *cmd) { return checksum(active,cmd); }
static void show_cmd_bitmap(void) { }
#include "legacy-ring.h"

_Alignas(4096) static unsigned char page[4096],original_page[4096];
static struct lya_tc_ring ring;
static struct spy current,old;
static void init(void)
{
	assert(!preemption);memset(page,0,4096);memset(original_page,0,4096);memset(&ring,0,sizeof(ring));
	current=(struct spy){.page=page};old=(struct spy){.page=original_page};
	struct lya_tc_bootstrap boot={.queue=(void *)page,.phase=LYA_TC_BOOT_READY,.cfc_enabled=true};
	struct lya_tc_ring_auth auth={&current,timestamp,checksum};
	assert(lya_tc_ring_init(&ring,&boot,&auth,16)==0);
	cmd_data=(void *)original_page;active=&current;
}
static void same(void)
{
	assert(!preemption && !ring.poisoned && !memcmp(page,original_page,4096));
	assert(current.timestamp==old.timestamp && current.checksum==old.checksum);
	assert(current.isb==old.isb && current.wmb==old.wmb);
}
static void original_submit(const struct lya_tc_command *cmd, int expected)
{ TC_NS_SMC_CMD c=*cmd;active=&old;assert(occupy_free_smc_in_entry(&c)==expected);active=&current; }
static void peer_reply(unsigned int i, uint32_t cmd_id, uint32_t result)
{
	/* Called only after enqueue authenticated and released doing. */
	struct lya_tc_queue *q=ring.queue;u64 bit=1ULL<<i;
	model_preempt_disable();uint32_t *word=(void *)(page+24);assert(model_cmpxchg(word,0,1)==0);
	assert((q->in_bitmap&bit) && !(q->doing_bitmap&bit));
	q->doing_bitmap|=bit;memcpy(&q->out[i],&q->in[i],sizeof(q->out[i]));
	q->out[i].cmd_id=cmd_id;q->out[i].ret_val=result;q->out_bitmap|=bit;
	assert(model_cmpxchg(word,1,0)==1);model_preempt_enable();
}
static void *producer(void *argument)
{
	unsigned int id=(unsigned int)(uintptr_t)argument;active=NULL;
	for(unsigned int n=0;n<128;++n) {
		struct lya_tc_command cmd={.cmd_id=41,.pid=n,.ca_pid=id*1000+n},copy;
		int i;
		do { i=lya_tc_ring_enqueue(&ring,&cmd);if(i==-ENOSPC) sched_yield(); } while(i==-ENOSPC);
		assert(i>=0 && i<19);peer_reply((unsigned int)i,41,0);
		enum lya_tc_ring_usage use=LYA_TC_RING_RESERVE;
		assert(lya_tc_ring_copy_out(&ring,(unsigned int)i,&copy,&use)==0 && use==LYA_TC_RING_CLEAR);
		assert(copy.ca_pid==cmd.ca_pid && copy.pid==cmd.pid+0x1234 && copy.event_nr==(unsigned int)i);
	}
	assert(!preemption);return NULL;
}
int main(void)
{
	unsigned int cases=0;
	/* Exact normal, pending and agent-return priority for every slot. */
	for(unsigned int slot=0;slot<19;++slot) for(unsigned int kind=0;kind<9;++kind) {
		init();u64 occupied=(1ULL<<slot)-1;
		ring.queue->in_bitmap=occupied;cmd_data->in_bitmap[0]=occupied;
		struct lya_tc_command cmd={.cmd_id=41,.pid=0x100,.event_nr=UINT_MAX},copy,legacy_copy;
		assert(lya_tc_ring_enqueue(&ring,&cmd)==(int)slot);original_submit(&cmd,(int)slot);same();
		uint32_t result=(kind==1 || kind==7)?LYA_TC_PENDING:(kind==2 || kind==6)?LYA_TC_PENDING2:(kind==5 || kind==8)?0xffff0000:0;
		uint32_t cmd_id=(kind==3 || kind==6 || kind==8)?LYA_TC_SS_AGENT_MSG:(kind==4 || kind==7)?LYA_TC_MT_AGENT_MSG:41;
		peer_reply(slot,cmd_id,result);memcpy(original_page,page,4096);
		enum lya_tc_ring_usage use;enum cmd_reuse old_use;
		active=&old;assert(copy_smc_out_entry(slot,&legacy_copy,&old_use)==0);active=&current;
		assert(lya_tc_ring_copy_out(&ring,slot,&copy,&use)==0);
		assert((int)use==(int)old_use && !memcmp(&copy,&legacy_copy,sizeof(copy)));same();
		if(use!=LYA_TC_RING_CLEAR) {
			active=&old;assert(reuse_smc_in_entry(slot)==0);active=&current;
			assert(lya_tc_ring_reuse(&ring,slot)==0);same();
		}
		++cases;
	}
	/* An asynchronous shadow reply must survive other enqueues and retain
	 * original shadow-agent matching/clearing semantics. */
	for(unsigned int slot=0;slot<19;++slot) {
		init();struct lya_tc_command a,b;
		ring.queue->out_bitmap=1ULL<<slot;ring.queue->out[slot].cmd_id=LYA_TC_SHADOW_AGENT_FLAG|57;
		ring.queue->out[slot].ret_val=LYA_TC_PENDING2;memcpy(original_page,page,4096);
		active=&old;assert(copy_shadow_task_agent_cmd(&a)==0);active=&current;
		assert(lya_tc_ring_copy_shadow_agent(&ring,&b)==0 && !memcmp(&a,&b,sizeof(a)));same();++cases;
	}
	for(unsigned int fail=0;fail<2;++fail) {
		init();struct lya_tc_command cmd={.cmd_id=41};
		current.fail_timestamp=old.fail_timestamp=fail==0;current.fail_checksum=old.fail_checksum=fail==1;
		assert(lya_tc_ring_enqueue(&ring,&cmd)==-EKEYREJECTED);original_submit(&cmd,-1);same();++cases;
	}
	for(unsigned int fail=0;fail<2;++fail) {
		init();struct lya_tc_command cmd={.cmd_id=41},copy,old_copy;
		assert(lya_tc_ring_enqueue(&ring,&cmd)==0);original_submit(&cmd,0);
		peer_reply(0,41,LYA_TC_PENDING2);memcpy(original_page,page,4096);
		enum lya_tc_ring_usage use;enum cmd_reuse old_use;
		assert(lya_tc_ring_copy_out(&ring,0,&copy,&use)==0);
		active=&old;assert(copy_smc_out_entry(0,&old_copy,&old_use)==0);active=&current;
		current.fail_timestamp=old.fail_timestamp=fail==0;current.fail_checksum=old.fail_checksum=fail==1;
		assert(lya_tc_ring_reuse(&ring,0)==-EKEYREJECTED);
		active=&old;assert(reuse_smc_in_entry(0)==-1);active=&current;same();++cases;
	}
	init();ring.queue->in_bitmap=(1ULL<<19)-1;memcpy(original_page,page,4096);
	struct lya_tc_command cmd={.cmd_id=41},copy;enum lya_tc_ring_usage use;
	assert(lya_tc_ring_enqueue(&ring,&cmd)==-ENOSPC);original_submit(&cmd,-1);same();++cases;
	init();assert(lya_tc_ring_copy_out(&ring,0,&copy,&use)==-EAGAIN && !ring.poisoned);++cases;
	assert(lya_tc_ring_reuse(&ring,0)==-EINVAL && !ring.poisoned);++cases;
	assert(lya_tc_ring_enqueue(&ring,NULL)==-EINVAL);assert(lya_tc_ring_copy_out(&ring,19,&copy,&use)==-EINVAL);
	assert(lya_tc_ring_reuse(&ring,UINT_MAX)==-EINVAL);assert(lya_tc_ring_copy_out(&ring,0,NULL,&use)==-EINVAL);++cases;
	init();ring.queue->out_bitmap=1;
	ring.queue->out[0].cmd_id=LYA_TC_SHADOW_AGENT_FLAG|57;ring.queue->out[0].ret_val=LYA_TC_PENDING2;
	struct lya_tc_command shadow=ring.queue->out[0];
	assert(lya_tc_ring_enqueue(&ring,&cmd)==1);
	assert(ring.queue->out_bitmap==1 && !memcmp(&shadow,&ring.queue->out[0],sizeof(shadow)));
	assert(lya_tc_ring_copy_shadow_agent(&ring,&copy)==0 && !memcmp(&shadow,&copy,sizeof(shadow)));
	assert(ring.queue->in_bitmap==2 && !ring.queue->out_bitmap && !ring.poisoned);++cases;
	/* Missing auth/boot readiness never exposes the shared queue. */
	struct lya_tc_ring empty={0};struct lya_tc_bootstrap boot={.queue=(void *)page};
	struct lya_tc_ring_auth auth={&current,timestamp,checksum};
	assert(lya_tc_ring_init(&empty,&boot,&auth,16)==-EACCES && !empty.queue);
	boot.phase=LYA_TC_BOOT_READY;boot.cfc_enabled=true;auth.checksum=NULL;
	assert(lya_tc_ring_init(&empty,&boot,&auth,16)==-EINVAL && !empty.queue);++cases;
	/* Contended/broken wire lock and post-auth corruption retain reservation
	 * and poison future calls, restoring local preemption in every case. */
	for(unsigned int failure=0;failure<4;++failure) {
		init();
		if(failure==0) { uint32_t busy=1;memcpy(page+24,&busy,4); }
		if(failure==1) current.corrupt_unlock=true;
		if(failure==2) { current.fail_timestamp=1;current.jam_cleanup=true; }
		if(failure==3) current.early_publish=true;
		assert(lya_tc_ring_enqueue(&ring,&cmd)<0 && ring.poisoned && !preemption);
		if(failure==1 || failure==2) assert((ring.queue->in_bitmap&1) && (ring.queue->doing_bitmap&1));
		assert(lya_tc_ring_enqueue(&ring,&cmd)==-EIO);++cases;
	}
	/* CPU0 native adapter, 8 callers, 1024 round trips, independent peer. */
	init();active=NULL;pthread_t threads[8];
	for(unsigned int i=0;i<8;++i) assert(!pthread_create(&threads[i],NULL,producer,(void *)(uintptr_t)i));
	for(unsigned int i=0;i<8;++i) assert(!pthread_join(threads[i],NULL));
	assert(!ring.poisoned && !ring.queue->in_bitmap && !ring.queue->doing_bitmap && !ring.queue->out_bitmap && !ring.queue->smc_lock);
	assert(current.timestamp==1024 && current.checksum==1024);
	printf("TRUSTEDCORE_RING_PASS serial_cases=%u concurrent_roundtrips=1024 callers=8\n",cases);
	return 0;
}
