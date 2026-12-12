/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <pthread.h>
#include <sched.h>
#include <linux/errno.h>
#include "lya-trustedcore-agent.h"
#define CONFIG_TEE_SMP
#define SECURITY_AUTH_ENHANCE
#define CONFIG_TEE_CFC_ABI
#define GLOBAL_CMD_ID_REGISTER_AGENT 6
#define GLOBAL_CMD_ID_UNREGISTER_AGENT 7
#define SZ_4K 4096
#define TEE_PARAM_TYPE_VALUE_INPUT 1
#include "legacy-mailbox-types.h"
struct mb_cmd_pack { unsigned char uuid[17];TC_NS_Operation operation; };
#include "legacy-agent-wire.h"
void memzero_explicit(void *p,size_t n) { volatile unsigned char *b=p;while(n--)*b++=0; }
static struct lya_tc_agents *service;
static struct lya_tc_mailbox_native *pool;
static struct lya_tc_mailbox_handle buffer;
static void *page,*descriptor;
static struct lya_tc_bootstrap boot;
static unsigned int submits,faults,bytes=8192;
static int fail_submit,fail_verify;
static int authorize(void *ctx,__u64 owner,__u32 id,enum lya_tc_agent_action op)
{ (void)ctx;(void)id;(void)op;return owner==99?-EACCES:0; }
static int verify_request(void *ctx,__u64 owner,__u32 id,const struct lya_tc_command *cmd)
{ (void)ctx;assert(owner==1&&id==cmd->agent_id);return fail_verify?-EKEYREJECTED:0; }
static int sync_buffer(void *ctx,const struct lya_tc_mailbox_handle *h,bool outgoing)
{
    (void)ctx;(void)outgoing;void *p;__u64 physical;
    mutex_lock(&pool->lock);int ret=lya_tc_mailbox_address(&pool->pool,h,&p,&physical);mutex_unlock(&pool->lock);
    return ret;
}
static int submit(void *ctx,const struct lya_tc_command *cmd)
{
    (void)ctx;submits++;__u64 dp=((__u64)cmd->uuid_h_phys<<32)|cmd->uuid_phys;
    struct lya_tc_mailbox_descriptor *d=(void *)((char *)pool->pool.memory+(dp-pool->pool.physical));
    __u64 bp=((__u64)d->operation.params[0].value.b<<32)|d->operation.params[0].value.a;
    struct mb_cmd_pack reference={0};TC_NS_SMC_CMD wire;
    legacy_agent_wire(&reference,&wire,bp,dp,bytes,cmd->agent_id,cmd->cmd_id==7);
    assert(!memcmp(&wire,cmd,sizeof(wire)));
    assert(!memcmp(&reference.operation,&d->operation,120)&&!memcmp(reference.uuid,d->uuid,17));
    return fail_submit?-EIO:0;
}
static void fault(void *ctx,int error) { (void)ctx;assert(error);faults++; }
static void setup(unsigned int high)
{
    service=calloc(1,sizeof(*service));pool=calloc(1,sizeof(*pool));assert(service&&pool);
    pool->initialized=true;mutex_init(&pool->lock);
    pool->pool.memory=0;page=aligned_alloc(4096,4096);descriptor=aligned_alloc(4096,4096);void *memory=aligned_alloc(4096,LYA_TC_MAILBOX_BYTES);assert(page&&descriptor&&memory);
    boot=(struct lya_tc_bootstrap){.phase=LYA_TC_BOOT_READY,.queue=page,.queue_phys=0x71000000,.cfc_enabled=true};
    assert(!lya_tc_mailbox_prepare(&pool->pool,&boot,memory,0x80000000ULL+((__u64)high<<32),descriptor,0x72000000));
    assert(!lya_tc_mailbox_publish(&pool->pool)&&!lya_tc_mailbox_finish(&pool->pool,0));
    const struct lya_tc_agent_io io={.authorize=authorize,.verify_request=verify_request,.sync=sync_buffer,.submit=submit,.fault=fault};
    assert(!lya_tc_agents_init(service,pool,&io));assert(!lya_tc_mailbox_alloc(&pool->pool,bytes,&buffer));
    memset((char *)memory+buffer.offset,0x5a,bytes);submits=faults=0;fail_submit=fail_verify=0;
}
static void cleanup(void)
{
    for(unsigned int i=0;i<LYA_TC_AGENT_MAX;i++) {
        struct lya_tc_agent *a=&service->agents[i];assert(!a->rpc_users&&!a->waiting);
        pthread_mutex_destroy(&a->lock.value);pthread_mutex_destroy(&a->work_lock.value);
        pthread_cond_destroy(&a->request_wq.condition);pthread_mutex_destroy(&a->request_wq.lock);
        pthread_cond_destroy(&a->response_wq.condition);pthread_mutex_destroy(&a->response_wq.lock);
    }
    pthread_mutex_destroy(&service->lock.value);pthread_mutex_destroy(&pool->lock.value);
    free(pool->pool.memory);free(pool);free(service);free(page);free(descriptor);
}
static void *daemon(void *opaque)
{
    unsigned int count=*(unsigned int *)opaque;
    for(unsigned int i=0;i<count;i++) {
        __u64 ticket;assert(!lya_tc_agent_wait(service,1,42,2000,&ticket));
        assert(lya_tc_agent_respond(service,2,42,ticket)==-EACCES);
        assert(lya_tc_agent_respond(service,1,42,ticket+1)==-ESTALE);
        assert(!lya_tc_agent_respond(service,1,42,ticket));
        assert(lya_tc_agent_respond(service,1,42,ticket)==-ESTALE);
    }
    return NULL;
}
static void *client(void *opaque)
{
    unsigned int count=*(unsigned int *)opaque;const struct lya_tc_command cmd={.agent_id=42,.ret_val=0xffff2001};
    for(unsigned int i=0;i<count;i++)assert(!lya_tc_agent_process(service,&cmd,2000));
    return NULL;
}
int main(void)
{
    unsigned int wire_cases=0;
    for(unsigned int high=0;high<16;high++) {
        setup(high);assert(!lya_tc_agent_register(service,1,42,&buffer,bytes));
        assert(pool->pool.firmware_owned[buffer.offset/4096]);
        assert(lya_tc_agent_register(service,2,42,&buffer,bytes)==-EEXIST);
        assert(lya_tc_agent_unregister(service,2,42)==-EACCES&&!faults);
        assert(!lya_tc_agent_unregister(service,1,42));assert(!pool->pool.firmware_owned[buffer.offset/4096]);
        assert(!lya_tc_mailbox_free(&pool->pool,&buffer));assert(submits==2);wire_cases+=2;cleanup();
    }
    setup(0);assert(lya_tc_agent_register(service,99,42,&buffer,bytes)==-EACCES&&!submits);
    assert(!lya_tc_agent_register(service,1,LYA_TC_AGENT_FS,&buffer,bytes));
    assert(lya_tc_agent_unregister(service,1,LYA_TC_AGENT_FS)==-EPERM&&submits==1&&!faults);cleanup();
    setup(0);assert(!lya_tc_agent_register(service,1,42,&buffer,bytes));
    unsigned int count=64;pthread_t agent;assert(!pthread_create(&agent,NULL,daemon,&count));client(&count);assert(!pthread_join(agent,NULL));
    assert(service->agents[0].sequence==64&&!service->agents[0].rpc_users&&!faults);cleanup();
    setup(0);assert(!lya_tc_agent_register(service,1,42,&buffer,bytes));
    unsigned int total=64,per=8;pthread_t callers[8];assert(!pthread_create(&agent,NULL,daemon,&total));
    for(unsigned int i=0;i<8;i++)assert(!pthread_create(&callers[i],NULL,client,&per));
    for(unsigned int i=0;i<8;i++)assert(!pthread_join(callers[i],NULL));
    assert(!pthread_join(agent,NULL));
    assert(service->agents[0].sequence==64&&!faults);cleanup();
    setup(0);struct lya_tc_mailbox_handle fill[1024];unsigned int used=0;
    while(!lya_tc_mailbox_alloc(&pool->pool,4096,&fill[used]))used++;
    assert(used==1022);assert(lya_tc_agent_register(service,1,42,&buffer,bytes)==-ENOMEM&&!service->poisoned&&!submits);
    assert(!lya_tc_mailbox_free(&pool->pool,&fill[0]));assert(!lya_tc_agent_register(service,1,42,&buffer,bytes));
    assert(!lya_tc_mailbox_alloc(&pool->pool,4096,&fill[0]));
    assert(lya_tc_agent_unregister(service,1,42)==-ENOMEM&&!service->poisoned);
    assert(!lya_tc_mailbox_free(&pool->pool,&fill[0]));assert(!lya_tc_agent_unregister(service,1,42));cleanup();
    for(unsigned int mode=0;mode<3;mode++) {
        setup(0);
        if(mode==0){fail_submit=1;assert(lya_tc_agent_register(service,1,42,&buffer,bytes)==-EIO);}
        else {
            assert(!lya_tc_agent_register(service,1,42,&buffer,bytes));fail_verify=mode==1;
            const struct lya_tc_command cmd={.agent_id=42,.ret_val=0xffff2001};
            assert(lya_tc_agent_process(service,&cmd,1)==(mode==1?-EKEYREJECTED:-ETIMEDOUT));
        }
        assert(service->poisoned&&pool->pool.phase==LYA_TC_MAILBOX_POISONED&&faults==1);
        assert(pool->pool.firmware_owned[buffer.offset/4096]);__u64 ticket;
        assert(lya_tc_agent_wait(service,1,42,1,&ticket)==-EIO);
        lya_tc_agents_poison(service,-EIO);assert(faults==1);cleanup();
    }
    printf("TRUSTEDCORE_AGENT_PASS wire_cases=%u sequential_requests=64 concurrent_requests=64 callers=8 rollback_cases=2 fault_cases=3\n",wire_cases);
    return 0;
}
