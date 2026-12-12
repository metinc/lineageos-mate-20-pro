/* SPDX-License-Identifier: GPL-2.0-only */
#define main dispatch_regression_main
#include "ack-trustedcore-dispatch-test.c"
#undef main
#define main wait_regression_main
#include "ack-trustedcore-wait-test.c"
#undef main
#include <linux/kthread.h>
#include <linux/sched.h>
#include <linux/err.h>
#include "lya-trustedcore-shadow.h"
bool model_force_timeout;
static bool stop_requested,fail_create;
static struct task_struct *task_fixture;
static void *job_allocation;
void *kzalloc(size_t n,unsigned int flags) { (void)flags;assert(!job_allocation);job_allocation=calloc(1,n);return job_allocation; }
void kfree_sensitive(void *p) { assert(p==job_allocation);free(p);job_allocation=NULL; }
struct task_struct *kthread_create(int (*fn)(void *),void *arg,const char *name,...)
{
    assert(!task_fixture&&!strcmp(name,"lya-tc-shadow"));if(fail_create)return ERR_PTR(-ENOMEM);
    task_fixture=calloc(1,sizeof(*task_fixture));assert(task_fixture);task_fixture->fn=fn;task_fixture->arg=arg;task_fixture->pid=77;return task_fixture;
}
void kthread_bind(struct task_struct *t,unsigned int cpu) { assert(t==task_fixture&&cpu==0);t->bound=true; }
bool kthread_should_stop(void) { return stop_requested; }
int kthread_stop(struct task_struct *t) { assert(t==task_fixture);stop_requested=true;assert(!t->fn(t->arg));stop_requested=false;free(t);task_fixture=NULL;return 0; }
int wake_up_process(struct task_struct *t) { assert(t==task_fixture&&t->bound&&!cpu_locked);t->runnable=true;return 1; }
void cond_resched(void) { assert(!cpu_locked&&!preemption); }
enum mode { M_DONE,M_FIQ,M_EXIT,M_WAKE,M_PROBE,M_RESET,M_AGENT,M_ENTRY_FAIL,M_VERIFY_FAIL,M_AGENT_FAIL,M_RING_FULL,M_SYNC_FAIL };
static struct lya_tc_shadow shadow;
static struct lya_tc_wait_registry *registry;
static struct { enum mode mode;unsigned int calls,power_calls,power_fail,syncs,agents,verified,faults;u32 caller,power_log[1024];struct lya_tc_smc_frame frames[256]; } sh;
static int shadow_power(void *ctx,u32 command)
{ (void)ctx;assert(sh.power_calls<1024);sh.power_log[sh.power_calls++]=command;return sh.power_fail&&sh.power_calls==sh.power_fail?-EIO:0; }
static int shadow_enter(void *ctx,const struct lya_tc_smc_frame *f,struct lya_tc_smc_reply *reply)
{
    (void)ctx;assert(!cpu_locked&&!preemption&&e.secs.users==1&&sh.calls<256);sh.frames[sh.calls++]=*f;
    assert(f->x[0]==LYA_TC_TSP_REQUEST&&f->x[2]==sh.caller);
    if(sh.mode==M_ENTRY_FAIL)return -EIO;
    *reply=(struct lya_tc_smc_reply){.a={0xb2000009,LYA_TC_SMC_EXIT_NORMAL,0x1234,0x5678}};
    if(sh.mode==M_FIQ) { if(sh.calls==1)reply->a[1]=LYA_TC_SMC_EXIT_PREEMPTED;else reply->a[1]=LYA_TC_SMC_EXIT_NORMAL;return 0; }
    if(sh.mode==M_DONE)reply->a[1]=LYA_TC_SMC_EXIT_SHADOW;
    if(sh.mode==M_EXIT)assert(!lya_tc_wait_wake(registry,77,LYA_TC_WAIT_SHADOW_EXIT));
    if(sh.mode==M_WAKE) { if(sh.calls==1)assert(!lya_tc_wait_wake(registry,77,LYA_TC_WAIT_WAKE));else reply->a[1]=LYA_TC_SMC_EXIT_SHADOW; }
    if(sh.mode==M_PROBE&&sh.calls==102) { assert(f->x[1]==LYA_TC_SMC_PROBE_ALIVE);reply->a[1]=LYA_TC_SMC_EXIT_SHADOW; }
    if(sh.mode==M_RESET) {
        if(sh.calls==4)reply->a[1]=LYA_TC_SMC_EXIT_PREEMPTED;
        if(sh.calls==6)reply->a[1]=LYA_TC_SMC_EXIT_SHADOW;
    }
    if(sh.mode>=M_AGENT&&sh.mode<=M_RING_FULL&&sh.mode!=M_ENTRY_FAIL) {
        if(sh.calls==1) {
            struct lya_tc_command cmd={.cmd_id=LYA_TC_SHADOW_AGENT_FLAG|0x55,.ret_val=LYA_TC_PENDING2,.agent_id=19,.event_nr=0};
            e.ring.queue->out[0]=cmd;e.ring.queue->out_bitmap=1;
        } else { assert(f->x[1]==LYA_TC_SMC_NORMAL&&!f->x[3]&&!f->x[4]&&e.ring.queue->in_bitmap);e.ring.queue->in_bitmap=0;e.ring.queue->doing_bitmap=0;reply->a[1]=LYA_TC_SMC_EXIT_SHADOW; }
    }
    return 0;
}
static int shadow_sync(void *ctx,bool outgoing)
{ (void)ctx;sh.syncs++;return sh.mode==M_SYNC_FAIL&&!outgoing?-EAGAIN:0; }
static int shadow_verify(void *ctx,const struct lya_tc_command *cmd)
{ (void)ctx;assert((cmd->cmd_id&LYA_TC_SHADOW_AGENT_FLAG)&&cmd->ret_val==LYA_TC_PENDING2);sh.verified++;return sh.mode==M_VERIFY_FAIL?-EKEYREJECTED:0; }
static int shadow_agent(void *ctx,struct lya_tc_command *cmd)
{ (void)ctx;(void)cmd;sh.agents++;if(sh.mode==M_RING_FULL)e.ring.queue->in_bitmap=(1ULL<<19)-1;return sh.mode==M_AGENT_FAIL?-EIO:0; }
static void shadow_fault(void *ctx,int error) { (void)ctx;assert(error);sh.faults++; }
static const struct lya_tc_smc_io shadow_smc={.enter=shadow_enter};
static const struct lya_tc_shadow_io shadow_io={.queue_sync=shadow_sync,.verify_agent=shadow_verify,.agent=shadow_agent,.fault=shadow_fault};
static void prepare_env(enum mode m)
{
    setup(DONE);memset(&shadow,0,sizeof(shadow));memset(&sh,0,sizeof(sh));sh.mode=m;sh.caller=77;
    memset(&e.secs,0,sizeof(e.secs));const struct lya_tc_secs_io io={.command=shadow_power};assert(!lya_tc_secs_init(&e.secs,&io));
    registry=new_registry();model_force_timeout=true;model_cpu0_online=true;fail_create=false;
}
static void init_state(bool fiq) { assert(!lya_tc_shadow_init(&shadow,&e.ring,&e.secs,registry,&shadow_smc,&shadow_io,77,0x987654321ULL,fiq)); }
static void cleanup_env(void)
{
    assert(!cpu_locked&&!preemption);if(task_fixture){free(task_fixture);task_fixture=NULL;}
    if(job_allocation){free(job_allocation);job_allocation=NULL;} /* Synthetic stopped peer only. */
    destroy_registry(registry);cleanup();
}
int main(void)
{
    assert(!dispatch_regression_main());assert(!wait_regression_main());
    unsigned int complete=0,faults=0,guards=0;
    for(enum mode m=M_DONE;m<=M_AGENT;m++) {
        prepare_env(m);init_state(m==M_FIQ);unsigned int steps=0;int ret;
        do { ret=lya_tc_shadow_step(&shadow,8);assert(++steps<200);if(m==M_RESET&&sh.calls==5)assert(shadow.idled==1); } while(ret==-EINPROGRESS);
        assert(!ret&&shadow.phase==LYA_TC_SHADOW_DONE&&!shadow.power_held&&!shadow.attached&&!e.secs.users&&!sh.faults);
        assert(sh.frames[0].x[4]==0x987654321ULL);
        if(m==M_FIQ)assert(sh.frames[0].x[1]==LYA_TC_SMC_START_FIQSHD&&sh.calls==2&&sh.power_calls==4);
        else assert(sh.frames[0].x[1]==LYA_TC_SMC_START_SHADOW);
        if(m==M_AGENT)assert(sh.agents==1&&sh.verified==1&&shadow.agent_replies==1&&sh.power_calls==4);
        if(m==M_PROBE)assert(sh.calls==102&&sh.power_calls==408);
        if(m==M_RESET)assert(sh.calls==6&&sh.power_calls==20);
        if(m==M_WAKE)assert(sh.frames[1].x[1]==LYA_TC_SMC_SCHEDTO&&!sh.frames[1].x[3]&&!sh.frames[1].x[4]);
        const u32 expected[]={LYA_TC_SECS_POWER_UP,LYA_TC_SECS_CLOCK_ENABLE,LYA_TC_SECS_CLOCK_DISABLE,LYA_TC_SECS_POWER_DOWN};
        for(unsigned int i=0;i<sh.power_calls;i++)assert(sh.power_log[i]==expected[i%4]);
        assert(lya_tc_shadow_step(&shadow,8)==-EALREADY);complete++;cleanup_env();
    }
    for(enum mode m=M_ENTRY_FAIL;m<=M_SYNC_FAIL;m++) {
        prepare_env(m);init_state(false);assert(lya_tc_shadow_step(&shadow,8)<0);
        assert(shadow.phase==LYA_TC_SHADOW_POISONED&&e.ring.poisoned&&registry->poisoned&&sh.faults==1);
        assert(shadow.power_held&&e.secs.users==1);unsigned int calls=sh.calls;
        assert(lya_tc_shadow_step(&shadow,8)==-EIO&&sh.calls==calls);faults++;cleanup_env();
    }
    for(unsigned int i=1;i<=4;i++) { prepare_env(M_DONE);init_state(false);sh.power_fail=i;
        assert(lya_tc_shadow_step(&shadow,8)==-EIO&&shadow.phase==LYA_TC_SHADOW_POISONED&&sh.power_calls==i);faults++;cleanup_env(); }
    for(unsigned int mode=0;mode<3;mode++) {
        bool entry_fails = mode == 1;
        u64 target = mode == 2 ? 0 : 0x987654321ULL;
        prepare_env(entry_fails ? M_ENTRY_FAIL : M_WAKE);struct lya_tc_shadow_service service={0};
        assert(!lya_tc_shadow_service_init(&service,&e.ring,&e.secs,registry,&shadow_smc,&shadow_io));
        assert(!lya_tc_shadow_queue(&service,target));
        assert(task_fixture&&task_fixture->runnable&&service.active==1&&!sh.calls);
        assert(!lya_tc_shadow_exit(&service,0));
        assert(lya_tc_shadow_exit(&service,78)==-ENOENT);
        assert(!lya_tc_shadow_exit(&service,77));
        int ret=task_fixture->fn(task_fixture->arg);
        assert(sh.frames[0].x[1] == LYA_TC_SMC_START_SHADOW && sh.frames[0].x[4] == target);
        if(entry_fails)assert(ret==-EIO&&service.poisoned&&service.active==1&&job_allocation);
        else assert(!ret&&!service.active&&list_empty(&service.jobs)&&!job_allocation&&sh.calls==1&&
                    lya_tc_shadow_exit(&service,77)==-ENOENT);
        cleanup_env();
    }
    const enum mode fiq_cases[] = {M_FIQ, M_DONE, M_ENTRY_FAIL};
    for (unsigned int i = 0; i < sizeof(fiq_cases) / sizeof(*fiq_cases); i++) {
        struct lya_tc_shadow_service service = {0};
        enum mode mode = fiq_cases[i];
        u64 target = mode == M_DONE ? 0 : 0x987654321ULL;

        prepare_env(mode);
        sh.caller = 83;
        assert(!lya_tc_shadow_service_init(&service, &e.ring, &e.secs, registry,
                                           &shadow_smc, &shadow_io));
        int ret = lya_tc_shadow_run_fiq(&service, sh.caller, target);

        assert(!task_fixture && !job_allocation && !service.active && list_empty(&service.jobs));
        assert(lya_tc_shadow_exit(&service, sh.caller) == -ENOENT);
        assert(sh.frames[0].x[1] == LYA_TC_SMC_START_FIQSHD && sh.frames[0].x[4] == target);
        assert(sh.calls == (mode == M_FIQ ? 2 : 1));
        if (mode == M_FIQ)
            assert(sh.frames[1].x[1] == LYA_TC_SMC_SCHEDTO &&
                   sh.frames[1].x[3] == 0x1234 && sh.frames[1].x[4] == 0x5678);
        if (mode == M_ENTRY_FAIL) {
            assert(ret == -EIO && service.poisoned && sh.faults == 1 && e.secs.users == 1);
            assert(lya_tc_shadow_run_fiq(&service, sh.caller, target) == -EIO && sh.calls == 1);
        } else {
            assert(!ret && !service.poisoned && !sh.faults && !e.secs.users);
        }
        cleanup_env();
    }
    for(unsigned int mode=0;mode<5;mode++) {
        prepare_env(M_DONE);struct lya_tc_shadow_service service={0};
        assert(!lya_tc_shadow_service_init(&service,&e.ring,&e.secs,registry,&shadow_smc,&shadow_io));
        int expected=-EINVAL;
        if(mode==1){model_cpu0_online=false;expected=-ENODEV;}
        if(mode==2){fail_create=true;expected=-ENOMEM;}
        if(mode==3){service.active=19;expected=-ENOSPC;}
        if(mode==4){struct lya_tc_wait_handle duplicate;assert(!lya_tc_wait_attach(registry,77,&duplicate));expected=-EEXIST;}
        assert(lya_tc_shadow_queue(mode==0?NULL:&service,0x987654321ULL)==expected);
        assert(!sh.calls&&!job_allocation&&!task_fixture);guards++;cleanup_env();
    }
    printf("TRUSTEDCORE_SHADOW_PASS lifecycle_paths=%u fault_paths=%u native_jobs=3 fiq_calls=3 queue_guards=%u\n",complete,faults,guards);
    return 0;
}
