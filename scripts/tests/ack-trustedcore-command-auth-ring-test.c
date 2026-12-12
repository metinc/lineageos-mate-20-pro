/* SPDX-License-Identifier: GPL-2.0-only */
#define main auth_regression_main
#include "ack-trustedcore-command-auth-test.c"
#undef main
#include "lya-trustedcore-ring.h"
static unsigned int preempt;
void model_preempt_disable(void) { assert(!preempt);preempt++; }
void model_preempt_enable(void) { assert(preempt==1);preempt--; }
void model_relax(void) {}
void model_barrier(int instruction) { (void)instruction; }
int main(void)
{
    assert(!auth_regression_main());
    struct lya_tc_session session={.phase=LYA_TC_SESSION_KEYS_READY,.info.scrambling={0x12345678,0xdeadbeef,0x89234567}};
    memcpy(legacy_session.secure_info.scrambling,session.info.scrambling,12);
    struct lya_tc_auth auth={.session=&session,.uuid=uuid,.token=new_token,.uuid_phys=0x100001000ULL,
        .token_phys=0x200002000ULL,.dev_file_id=7,.context_id=19,.uuid_bytes=17,.token_bytes=42};
    memset(uuid,0,17);memset(new_token,0,42);memset(old_token,0,42);new_token[0]=old_token[0]=1;
    struct lya_tc_queue *q=aligned_alloc(4096,4096);assert(q);memset(q,0,4096);
    struct lya_tc_bootstrap boot={.phase=LYA_TC_BOOT_READY,.cfc_enabled=true,.queue=q};
    struct lya_tc_ring_auth callbacks={.context=&auth,.timestamp=lya_tc_auth_timestamp,.checksum=lya_tc_auth_checksum};
    struct lya_tc_ring ring={0};assert(!lya_tc_ring_init(&ring,&boot,&callbacks,100));
    unsigned int cases=0,resumes=0;
    for(unsigned int i=0;i<19;i++)for(unsigned int pending=0;pending<2;pending++) {
        q->in_bitmap=q->doing_bitmap=(1ULL<<i)-1;q->out_bitmap=0;
        struct lya_tc_command c={.uuid_phys=0x1000,.uuid_h_phys=1,.token_phys=0x2000,.token_h_phys=2,
            .dev_file_id=7,.context_id=19,.cmd_id=0x81,.event_nr=999,.pid=74,.real_pid=75,.operation_phys=0x1234};
        struct lya_tc_command expected=c;expected.event_nr=i;
        TC_NS_SMC_CMD old;memcpy(&old,&expected,sizeof(old));
        assert(!update_timestamp(&old)&&!update_chksum(&old));
        assert(lya_tc_ring_enqueue(&ring,&c)==(int)i);
        assert(!memcmp(&q->in[i],&old,sizeof(old))&&!memcmp(old_token,new_token,42));
        assert(!preempt&&!q->smc_lock&&!(q->doing_bitmap&(1ULL<<i)));cases++;
        c.event_nr=i;c.ret_val=pending?LYA_TC_PENDING2:LYA_TC_PENDING;
        q->out[i]=c;q->doing_bitmap|=1ULL<<i;q->out_bitmap|=1ULL<<i;
        struct lya_tc_command copy;enum lya_tc_ring_usage usage;
        assert(!lya_tc_ring_copy_out(&ring,i,&copy,&usage)&&usage==LYA_TC_RING_RESEND);
        memcpy(&old,&copy,sizeof(old));assert(!update_timestamp(&old)&&!update_chksum(&old));
        assert(!lya_tc_ring_reuse(&ring,i));
        assert(!memcmp(&q->in[i],&old,sizeof(old))&&!memcmp(old_token,new_token,42));resumes++;
        c.ret_val=0;c.chksum=crc32_le(0,(void *)&c,101)^session.info.scrambling[2];
        q->out[i]=c;q->doing_bitmap|=1ULL<<i;q->out_bitmap|=1ULL<<i;
        assert(!lya_tc_ring_copy_out(&ring,i,&copy,&usage)&&usage==LYA_TC_RING_CLEAR);
        assert(copy.event_nr==i&&!lya_tc_auth_verify(&auth,&copy));
        new_token[41]=old_token[41]=IS_SYNCED;
        assert(!lya_tc_auth_sync(&auth,&copy));
        assert(q->in_bitmap==(1ULL<<i)-1&&!preempt&&!q->smc_lock);
    }
    free(q);
    printf("TRUSTEDCORE_AUTH_RING_PASS ring_cases=%u pending_resumes=%u\n",cases,resumes);
    return 0;
}
