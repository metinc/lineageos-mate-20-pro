/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <linux/errno.h>
#include <linux/arm-smccc.h>
#include "lya-trustedcore-dispatch.h"
#include "lya-trustedcore-auth.h"

enum scenario { DONE, PREEMPT, WAIT_REPLY, WAIT_SCHED, WAIT_DEADLINE_REPLY, PENDING, AGENT,
    SS_REUSE_SLOT, SS_SEPARATE_SLOT, SS, MT, TA_ERROR,
    FAIL_ENTRY, FAIL_WAIT, FAIL_AGENT, FAIL_VERIFY, BAD_EVENT, BAD_PID, SHADOW_EMPTY,
    FAIL_PAYLOAD, FAIL_SYNC_OUT, FAIL_SYNC_IN, FAIL_AUTH, ENDLESS_WAIT, ENDLESS_PREEMPT };
static struct environment {
    enum scenario scenario;
    struct lya_tc_dispatch dispatch;
    struct lya_tc_ring ring;
    struct lya_tc_secs secs;
    struct lya_tc_bootstrap boot;
    bool poll_timed_out;
    unsigned int calls,power_calls,power_fail,waits,agents,verifies,auths,cleans,sync_out;
    u32 power_log[64];
} e;
static unsigned int preemption;
void model_preempt_disable(void) { assert(!preemption);preemption=1; }
void model_preempt_enable(void) { assert(preemption==1);preemption=0; }
void model_relax(void) { }
void model_barrier(int n) { (void)n; }
unsigned int model_get_cpu(void) { return 0; }
void model_put_cpu(void) { }
static bool cpu_locked;
void model_cpus_read_lock(void) { assert(!cpu_locked); cpu_locked = true; }
void model_cpus_read_unlock(void) { assert(cpu_locked); cpu_locked = false; }
static bool model_cpu0_online = true;
bool model_cpu_online(unsigned int n) { return !n && model_cpu0_online; }
long work_on_cpu(unsigned int cpu, long (*run)(void *), void *arg)
{
	assert(cpu_locked && model_cpu_online(cpu));
	return run(arg);
}
void mutex_init(struct mutex *m) { m->held=0; }
void mutex_lock(struct mutex *m) { assert(!m->held);m->held=1; }
void mutex_unlock(struct mutex *m) { assert(m->held);m->held=0; }
void model_smc(unsigned long a,unsigned long b,unsigned long c,unsigned long d,
    unsigned long f,unsigned long g,unsigned long h,unsigned long i,struct arm_smccc_res *r)
{ (void)a;(void)b;(void)c;(void)d;(void)f;(void)g;(void)h;(void)i;(void)r;assert(0); }
u32 crc32_le(u32 crc,const void *data,size_t n)
{
    const unsigned char *b=data;
    while(n--) { crc^=*b++;for(unsigned int j=0;j<8;j++)crc=(crc>>1)^((0U-(crc&1))&0xedb88320U); }
    return crc;
}
static int timestamp(void *ctx,struct lya_tc_command *cmd)
{ (void)ctx;(void)cmd;assert(!preemption);return e.scenario==FAIL_AUTH?-EIO:0; }
static int checksum(void *ctx,struct lya_tc_command *cmd)
{ (void)ctx;assert(!preemption);e.auths++;return lya_tc_prepare_invoke_wire(cmd,0x1234,0x5678); }
static int power(void *ctx,u32 command)
{
    (void)ctx;assert(!preemption&&e.power_calls<64);
    e.power_log[e.power_calls++]=command;
    return e.power_fail&&e.power_fail==e.power_calls?-EIO:0;
}
static void reply(unsigned int index)
{
    struct lya_tc_queue *q=e.ring.queue;
    assert(!q->smc_lock&&(q->in_bitmap&(1ULL<<index))&&!(q->doing_bitmap&(1ULL<<index)));
    struct lya_tc_command cmd=q->in[index];
    lya_tc_scramble_operation(&cmd,0x5678);
    cmd.ret_val=0;
    if(e.calls==1&&e.scenario==PENDING)cmd.ret_val=LYA_TC_PENDING;
    if(e.calls==1&&(e.scenario==AGENT||e.scenario==FAIL_AGENT)) { cmd.ret_val=LYA_TC_PENDING2;cmd.agent_id=19; }
    if(e.calls==1&&(e.scenario==SS_REUSE_SLOT||e.scenario==SS_SEPARATE_SLOT)) {
        cmd.ret_val=LYA_TC_PENDING2;cmd.agent_id=19;cmd.cmd_id=LYA_TC_SS_AGENT_MSG;
    }
    if(e.scenario==SS)cmd.cmd_id=LYA_TC_SS_AGENT_MSG;
    if(e.scenario==MT)cmd.cmd_id=LYA_TC_MT_AGENT_MSG;
    if(e.scenario==TA_ERROR)cmd.ret_val=0xffff0000U;
    if(e.scenario==BAD_EVENT)cmd.event_nr++;
    if(e.scenario==BAD_PID)cmd.ca_pid++;
    cmd.chksum=lya_tc_command_crc(&cmd)^0x1234;
    if(e.scenario==FAIL_VERIFY)cmd.chksum^=1;
    memcpy(&q->out[index],&cmd,sizeof(cmd));q->doing_bitmap|=1ULL<<index;q->out_bitmap|=1ULL<<index;
}
static int enter(void *ctx,const struct lya_tc_smc_frame *frame,struct lya_tc_smc_reply *result)
{
    (void)ctx;assert(!preemption&&e.secs.users==1&&e.secs.power_held&&e.secs.clock_held);
    assert(frame->x[0]==LYA_TC_TSP_REQUEST&&frame->x[2]==77);e.calls++;
    if(e.scenario==FAIL_ENTRY)return -EIO;
    *result=(struct lya_tc_smc_reply) {.a={0xb2000009,LYA_TC_SMC_EXIT_NORMAL,0x123,0x456}};
    if(e.scenario==ENDLESS_PREEMPT||(e.scenario==PREEMPT&&e.calls==1)) {
        result->a[1]=LYA_TC_SMC_EXIT_PREEMPTED;return 0;
    }
    if(e.scenario==PREEMPT&&e.calls==2)assert(frame->x[1]==LYA_TC_SMC_SCHEDTO&&frame->x[3]==0x123&&frame->x[4]==0x456);
    if(e.scenario==WAIT_SCHED&&e.calls==2)assert(frame->x[1]==LYA_TC_SMC_SCHEDTO&&frame->x[4]==0x456);
    if(e.scenario==SHADOW_EMPTY) { result->a[1]=LYA_TC_SMC_EXIT_SHADOW;return 0; }
    if(e.scenario==ENDLESS_WAIT||e.scenario==FAIL_WAIT)return 0;
    if (e.scenario == WAIT_DEADLINE_REPLY)
        return 0;
    if(e.calls==1&&(e.scenario==WAIT_REPLY||e.scenario==WAIT_SCHED))return 0;
    if(e.calls==2&&(e.scenario==SS_REUSE_SLOT||e.scenario==SS_SEPARATE_SLOT)) {
        struct lya_tc_queue *q=e.ring.queue;
        unsigned int caller=e.dispatch.index;
        unsigned int agent_slot=caller+(e.scenario==SS_SEPARATE_SLOT);

        assert(!caller&&(q->in_bitmap&(1ULL<<agent_slot)));
        assert(q->in[agent_slot].cmd_id==LYA_TC_SS_AGENT_MSG);
        assert(q->in[agent_slot].agent_id==19&&q->in[agent_slot].event_nr==agent_slot);
        if(agent_slot!=caller)
            q->in_bitmap&=~(1ULL<<agent_slot);
        q->doing_bitmap&=~(1ULL<<caller);
        q->in[caller].cmd_id=e.dispatch.request.cmd_id;
        q->in[caller].agent_id=0;
    }
    reply(e.dispatch.index);return 0;
}
static int clean(void *ctx,const struct lya_tc_command *cmd)
{ (void)ctx;(void)cmd;assert(!preemption);e.cleans++;return e.scenario==FAIL_PAYLOAD?-EIO:0; }
static int sync_queue(void *ctx,bool outgoing)
{
    (void)ctx;assert(!preemption);
    if(outgoing)e.sync_out++;
    return (outgoing&&e.scenario==FAIL_SYNC_OUT)||(!outgoing&&e.scenario==FAIL_SYNC_IN)?-EIO:0;
}
static int verify(void *ctx,const struct lya_tc_command *request,const struct lya_tc_command *response)
{
    (void)ctx;assert(!preemption);e.verifies++;
    assert(request->dev_file_id==response->dev_file_id);
    return lya_tc_verify_invoke_wire(response,0x1234)?0:-EKEYREJECTED;
}
static int wait_for_reply(void *ctx,unsigned int index)
{
    (void)ctx;assert(!preemption&&!e.secs.users);e.waits++;
    if(e.scenario==FAIL_WAIT)return -ETIMEDOUT;
    if (e.scenario == WAIT_DEADLINE_REPLY) {
        reply(index);
        return -ETIMEDOUT;
    }
    if(e.scenario==WAIT_REPLY)reply(index);
    return e.poll_timed_out?-EAGAIN:0;
}
static int agent(void *ctx,const struct lya_tc_command *cmd)
{
    (void)ctx;assert(!preemption&&cmd->ret_val==LYA_TC_PENDING2&&!e.secs.users);
    e.agents++;
    if(e.scenario==SS_REUSE_SLOT) {
        u64 mask=1ULL<<e.dispatch.index;

        e.ring.queue->in_bitmap&=~mask;
        e.ring.queue->doing_bitmap&=~mask;
    }
    return e.scenario==FAIL_AGENT?-EIO:0;
}
static void setup(enum scenario scenario)
{
    memset(&e,0,sizeof(e));e.scenario=scenario;
    e.boot.queue=aligned_alloc(4096,4096);assert(e.boot.queue);memset(e.boot.queue,0,4096);
    e.boot.phase=LYA_TC_BOOT_READY;e.boot.cfc_enabled=true;
    const struct lya_tc_ring_auth auth={.timestamp=timestamp,.checksum=checksum};
    const struct lya_tc_secs_io pio={.command=power};
    const struct lya_tc_smc_io sio={.enter=enter};
    const struct lya_tc_dispatch_io dio={.payload_clean=clean,.queue_sync=sync_queue,.reply_verify=verify,.wait=wait_for_reply,.agent=agent};
    assert(!lya_tc_ring_init(&e.ring,&e.boot,&auth,32));assert(!lya_tc_secs_init(&e.secs,&pio));
    assert(!lya_tc_dispatch_init(&e.dispatch,&e.ring,&e.secs,&sio,&dio));
}
static int run(void)
{
    const struct lya_tc_command cmd={.cmd_id=0x123,.dev_file_id=45,.context_id=67,.pid=9,.real_pid=9};
    return lya_tc_dispatch_start(&e.dispatch,&cmd,77,4,4);
}
static void cleanup(void) { assert(!preemption);free(e.boot.queue); }
int main(void)
{
    unsigned int success=0,faults=0;
    for(enum scenario s=DONE;s<=TA_ERROR;s++) {
        setup(s);int ret=run();
        if(s==PENDING) {
            assert(ret==-EINPROGRESS&&e.dispatch.phase==LYA_TC_DISPATCH_PENDING);
            assert(e.ring.queue->in_bitmap&&e.ring.queue->doing_bitmap&&!e.ring.queue->out_bitmap);
            assert(e.auths==1);ret=lya_tc_dispatch_resume(&e.dispatch,4,4);assert(e.auths==2);
        }
        assert(!ret&&e.dispatch.phase==LYA_TC_DISPATCH_DONE&&!e.ring.poisoned&&!e.dispatch.power_held);
        assert(!e.ring.queue->in_bitmap&&!e.ring.queue->doing_bitmap&&!e.ring.queue->out_bitmap);
        assert(!e.secs.users&&!e.secs.power_held&&!e.secs.clock_held);
        if(s==AGENT||s==SS_REUSE_SLOT||s==SS_SEPARATE_SLOT)
            assert(e.agents==1&&e.calls==2&&e.auths==2);
        if(s==PREEMPT)assert(e.calls==2&&e.power_calls==4);
        if(s==WAIT_REPLY)assert(e.waits==1&&e.calls==1);
        if (s == WAIT_DEADLINE_REPLY)
            assert(e.waits == 1 && e.calls == 1 && e.verifies == 1);
        if(s==WAIT_SCHED)assert(e.waits==1&&e.calls==2);
        const u32 expected[]={LYA_TC_SECS_POWER_UP,LYA_TC_SECS_CLOCK_ENABLE,LYA_TC_SECS_CLOCK_DISABLE,LYA_TC_SECS_POWER_DOWN};
        assert(!(e.power_calls%4));for(unsigned int i=0;i<e.power_calls;i++)assert(e.power_log[i]==expected[i%4]);
        assert(lya_tc_dispatch_resume(&e.dispatch,4,4)==-EBUSY);success++;cleanup();
    }
    for(enum scenario s=WAIT_REPLY;s<=WAIT_SCHED;s++) {
        setup(s);
        e.poll_timed_out=true;
        assert(!run()&&e.dispatch.phase==LYA_TC_DISPATCH_DONE&&!e.ring.poisoned);
        assert(e.waits==1&&e.calls==(s==WAIT_REPLY?1U:2U)&&e.verifies==1);
        assert(!e.ring.queue->in_bitmap&&!e.ring.queue->doing_bitmap&&!e.ring.queue->out_bitmap);
        cleanup();
    }
    for(enum scenario s=FAIL_ENTRY;s<=ENDLESS_PREEMPT;s++) {
        setup(s);int ret=run();assert(ret<0);
        if(s==FAIL_PAYLOAD||s==FAIL_AUTH) {
            assert(e.dispatch.phase==LYA_TC_DISPATCH_FAILED&&!e.dispatch.published&&!e.ring.poisoned);
            assert(!e.ring.queue->in_bitmap&&!e.power_calls&&!e.calls);
        } else {
            assert(e.dispatch.phase==LYA_TC_DISPATCH_POISONED&&e.dispatch.published&&e.ring.poisoned);
            assert(e.dispatch.smc.poisoned);
        }
        if(s==FAIL_ENTRY||s==ENDLESS_PREEMPT)assert(e.secs.users==1&&e.power_calls==2&&e.dispatch.power_held);
        if(s==FAIL_SYNC_OUT)assert(!e.power_calls&&!e.calls);
        if(s==BAD_EVENT||s==BAD_PID)assert(!e.verifies);
        if (s == FAIL_WAIT)
            assert(ret == -ETIMEDOUT && e.calls == 1 && !e.verifies && e.ring.queue->in_bitmap);
        if(s==ENDLESS_WAIT)assert(ret==-ETIMEDOUT&&e.calls==4&&e.waits==4);
        assert(lya_tc_dispatch_resume(&e.dispatch,4,4)==-EBUSY);faults++;cleanup();
    }
    for(unsigned int fail=1;fail<=4;fail++) {
        setup(DONE);e.power_fail=fail;assert(run()==-EIO);
        assert(e.power_calls==fail&&e.secs.poisoned&&e.ring.poisoned&&e.dispatch.phase==LYA_TC_DISPATCH_POISONED);
        faults++;cleanup();
    }
    /* Modified SS/MT copies cannot release a reserved slot. */
    setup(DONE);struct lya_tc_command cmd={.cmd_id=LYA_TC_SS_AGENT_MSG,.ca_pid=77};
    int index=lya_tc_ring_enqueue(&e.ring,&cmd);assert(index>=0);
    e.dispatch.index=(unsigned int)index;reply((unsigned int)index);
    struct lya_tc_command out;enum lya_tc_ring_usage usage;
    assert(!lya_tc_ring_copy_out(&e.ring,(unsigned int)index,&out,&usage)&&usage==LYA_TC_RING_RESERVE);
    out.uid^=1;assert(lya_tc_ring_release_terminal(&e.ring,(unsigned int)index,&out)==-EPROTO);
    assert(e.ring.poisoned&&e.ring.queue->in_bitmap);cleanup();faults++;
    printf("TRUSTEDCORE_DISPATCH_PASS complete_paths=%u fault_paths=%u production_components=4\n",success,faults);
    return 0;
}
