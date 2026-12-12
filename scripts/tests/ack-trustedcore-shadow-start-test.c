/* SPDX-License-Identifier: GPL-2.0-only */
#define main smc_regression_main
#include "ack-trustedcore-smc-test.c"
#undef main
#include "legacy-shadow-start.h"
int main(void)
{
    assert(!smc_regression_main());struct lya_tc_smc_io io;assert(!lya_tc_smc_native_init(&io));
    unsigned int cases=0;
    const u64 callers[]={1,77,0xffffffffULL,0x123456789abcdef0ULL};
    const u64 targets[]={0,1,0xfedcba9876543210ULL};
    for(unsigned int ca=0;ca<4;ca++)for(unsigned int t=0;t<3;t++)
    for(unsigned int resumes=0;resumes<4;resumes++)for(unsigned int exit=0;exit<2;exit++) {
        struct peer now,old;make_peer(&now,resumes,exit?LYA_TC_SMC_EXIT_SHADOW:LYA_TC_SMC_EXIT_NORMAL);
        now.replies[resumes].a[0]=0x1122334455667788ULL;old=now;
        smc_cmd_ret_t ref={SMC_EXIT_MAX,0,0};active=&old;
        u64 expected=legacy_shadow_start(targets[t],callers[ca],&ref);
        struct lya_tc_smc_state state={0};struct lya_tc_smc_continuation c={.exit=LYA_TC_SMC_EXIT_UNSET};u64 status;
        active=&now;assert(!lya_tc_smc_shadow_start(&io,&state,callers[ca],targets[t],&c,8,&status));
        assert(!state.poisoned&&status==expected&&c.exit==ref.exit&&c.ta==ref.ta&&c.target==ref.target);
        assert(now.calls==old.calls&&now.frames[0].x[4]==targets[t]);
        for(unsigned int i=0;i<now.calls;i++)assert(!memcmp(now.frames[i].x,old.frames[i].x,5*sizeof(u64)));
        assert(now.isb==now.calls*2&&now.wmb==now.calls*2&&!preempt);cases++;
    }
    for(unsigned int fault=0;fault<4;fault++) {
        struct peer p;make_peer(&p,0,0);active=&p;
        struct lya_tc_smc_state state={0};struct lya_tc_smc_continuation c={.exit=LYA_TC_SMC_EXIT_UNSET};u64 status;
        struct lya_tc_smc_io selected=io;
        int expected=-EIO;
        if(fault==0){p.replies[0].a[1]=0xffff;expected=-EPROTO;}
        if(fault==1)p.replies[0].a[0]=0x8000000000000000ULL|LYA_TC_TSP_CRASH;
        if(fault==2){p.replies[0].a[1]=LYA_TC_SMC_EXIT_PREEMPTED;expected=-ETIMEDOUT;}
        if(fault==3)selected.enter=failed_entry;
        assert(lya_tc_smc_shadow_start(&selected,&state,77,0x123,&c,2,&status)==expected);
        assert(state.poisoned&&!preempt);
        unsigned int calls=p.calls;
        c.exit=LYA_TC_SMC_EXIT_UNSET;assert(lya_tc_smc_shadow_start(&selected,&state,77,0x123,&c,2,&status)==-EIO);
        assert(p.calls==calls);
    }
    struct peer p;make_peer(&p,0,0);active=&p;
    struct lya_tc_smc_state state={0};struct lya_tc_smc_continuation c={0};u64 status;
    assert(lya_tc_smc_shadow_start(&io,&state,77,1,&c,4,&status)==-EINVAL);
    assert(lya_tc_smc_shadow_start(&io,&state,77,1,NULL,4,&status)==-EINVAL&&!p.calls);
    printf("TRUSTEDCORE_SHADOW_START_PASS original_cases=%u fault_paths=4 invalid_paths=2\n",cases);
    return 0;
}
