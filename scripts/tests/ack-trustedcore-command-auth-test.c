/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <stdio.h>
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include <stdlib.h>
#include <errno.h>
#include "lya-trustedcore-command-auth.h"
#include "legacy-mailbox-types.h"
#define EOK 0
#define TEEC_SUCCESS 0
#define TEEC_ERROR_BAD_PARAMETERS 0xffff0006U
#define TEEC_ERROR_GENERIC 0xffff0000U
#define SECUREC_MEM_MAX_LEN 0x7fffffff
#define TOKEN_BUFFER_LEN 42
#define TIMESTAMP_BUFFER_INDEX 32
#define TIMESTAMP_LEN_DEFAULT 8
#define SCRAMBLING_KEY_LEN 4
#define SCRAMBLING_CMDCRC 2
#define SCRAMBLING_OPERATION 1
#define CHKSUM_LENGTH 101
#define SYNC_INDEX 41
#define UN_SYNCED 0x55
#define IS_SYNCED 0xaa
#define INC 1
#define DEC 0
#define GLOBAL_CMD_ID_OPEN_SESSION 2
#define GLOBAL_CMD_ID_CLOSE_SESSION 3
#define GLOBAL_CMD_ID_KILL_TASK 0x10
#define tloge(...) ((void)0)
#define tlogd(...) ((void)0)
typedef uint64_t phys_addr_t;
struct session_secure_info { uint32_t scrambling[3]; };
typedef struct { struct session_secure_info secure_info; } TC_NS_Session;
static TC_NS_Session legacy_session;
static uint8_t uuid[17],old_token[42],new_token[42];
static bool session_present=true;
static void *phys_to_virt(uint64_t p) { return p==0x100001000ULL?uuid:p==0x200002000ULL?old_token:NULL; }
static TC_NS_Session *tc_find_session2(uint32_t file,uint32_t context,const unsigned char *id)
{ return session_present&&file==7&&context==19&&!memcmp(id,uuid+1,16)?&legacy_session:NULL; }
static void put_session_struct(TC_NS_Session *s) { assert(s==&legacy_session); }
uint32_t crc32_le(uint32_t crc,const unsigned char *bytes,size_t n)
{
    while(n--) { crc^=*bytes++;for(unsigned int j=0;j<8;j++)crc=(crc>>1)^((0U-(crc&1))&0xedb88320U); }
    return crc;
}
#define crc32 crc32_le
void memzero_explicit(void *p,size_t n) { volatile unsigned char *q=p;while(n--)*q++=0; }
#include "legacy-auth.h"
static uint32_t rng=0x12ad98U;
static uint32_t random32(void) { rng^=rng<<13;rng^=rng>>17;rng^=rng<<5;return rng; }
int main(void)
{
    struct lya_tc_session session={.phase=LYA_TC_SESSION_KEYS_READY};
    struct lya_tc_auth auth={.session=&session,.uuid=uuid,.token=new_token,.uuid_phys=0x100001000ULL,
        .token_phys=0x200002000ULL,.dev_file_id=7,.context_id=19,.uuid_bytes=17,.token_bytes=42};
    unsigned int wire=0,counters=0,corruption=0,guards=0;
    for(unsigned int trial=0;trial<1024;trial++) {
        struct lya_tc_command c;
        unsigned char *p=(void *)&c;for(size_t i=0;i<sizeof(c);i++)p[i]=random32();
        for(unsigned int i=0;i<3;i++)legacy_session.secure_info.scrambling[i]=session.info.scrambling[i]=random32();
        for(unsigned int i=0;i<17;i++)uuid[i]=random32();
        uuid[0]=(trial%7==0);
        for(unsigned int i=0;i<42;i++)old_token[i]=new_token[i]=random32();
        /* Include unsigned wrap and zero/no-operation addressing. */
        if(trial<2)for(unsigned int i=0;i<8;i++)old_token[32+i]=new_token[32+i]=
            (trial?0xff:0)^((unsigned char *)session.info.scrambling)[i%4];
        c.uuid_phys=0x1000;c.uuid_h_phys=1;c.token_phys=0x2000;c.token_h_phys=2;
        c.dev_file_id=7;c.context_id=19;c.agent_id=trial%11==0?42:0;c.ret_val=trial%13==0?0xffff2001U:0;
        c.cmd_id=trial%17==0?0x2dcb+trial%3:trial%19==0?3:trial%23==0?0x10:trial%29==0?2:0x81;
        if(trial%2==0)c.operation_phys=c.operation_h_phys=0;
        TC_NS_SMC_CMD legacy;memcpy(&legacy,&c,sizeof(c));
        assert(!update_timestamp(&legacy));assert(!lya_tc_auth_timestamp(&auth,&c));
        assert(!memcmp(old_token,new_token,42));counters++;
        assert(!update_chksum(&legacy));assert(!lya_tc_auth_checksum(&auth,&c));
        assert(!memcmp(&legacy,&c,sizeof(c)));wire++;
        /* Model a firmware response: checksum covers returned, unmasked bytes. */
        c.ret_val=0;c.chksum=crc32_le(0,(void *)&c,101)^session.info.scrambling[2];
        memcpy(&legacy,&c,sizeof(c));assert(!verify_chksum(&legacy));assert(!lya_tc_auth_verify(&auth,&c));
        if(!uuid[0]&&!c.agent_id&&c.cmd_id==0x81&&trial<32) {
            for(unsigned int byte=24;byte<105;byte++)for(unsigned int bit=0;bit<8;bit++) {
                /* Address/session fields are independently bounded, ret_val changes
                 * belong to the dispatcher's non-success path, not verify_chksum. */
                if(byte>=52&&byte<56)continue;
                struct lya_tc_command bad=c;((unsigned char *)&bad)[byte]^=1U<<bit;
                TC_NS_SMC_CMD old;memcpy(&old,&bad,sizeof(old));
                assert(verify_chksum(&old)!=0);assert(lya_tc_auth_verify(&auth,&bad)!=0);corruption++;
            }
        }
        if(!c.agent_id&&c.ret_val==0) {
            for(unsigned int flag=0;flag<3;flag++) {
                old_token[41]=new_token[41]=flag==0?UN_SYNCED:flag==1?IS_SYNCED:0;
                unsigned char before[42];memcpy(before,new_token,42);
                int old=sync_timestamp(&legacy,old_token,uuid+1,uuid[0]==1);
                int now=lya_tc_auth_sync(&auth,&c);
                assert(!memcmp(old_token,new_token,42));
                if(uuid[0]==1&&c.cmd_id==2)assert(!old&&!now);
                else if(flag==0)assert(!old&&!now);
                else if(flag==1)assert(old&&!now); /* Vendor ignored this error. */
                else assert(old&&now&&!memcmp(before,new_token,42));
                counters++;
            }
        }
    }
    struct lya_tc_command c={.uuid_phys=0x1000,.uuid_h_phys=1,.token_phys=0x2000,.token_h_phys=2,
        .dev_file_id=7,.context_id=19,.cmd_id=0x81};uuid[0]=0;memset(new_token,0,42);
    assert(lya_tc_auth_timestamp(&auth,&c)==-EBADMSG);guards++;
    new_token[0]=1;struct lya_tc_command snapshot=c;
    c.context_id++;assert(lya_tc_auth_checksum(&auth,&c)==-EACCES);guards++;c=snapshot;
    c.uuid_h_phys++;assert(lya_tc_auth_timestamp(&auth,&c)==-EACCES);guards++;c=snapshot;
    c.token_h_phys++;assert(lya_tc_auth_timestamp(&auth,&c)==-EACCES);guards++;c=snapshot;
    session.phase=LYA_TC_SESSION_NEW;assert(lya_tc_auth_checksum(&auth,&c)==-EACCES);guards++;
    session.phase=LYA_TC_SESSION_KEYS_READY;auth.token_bytes--;
    assert(lya_tc_auth_timestamp(&auth,&c)==-EACCES);guards++;auth.token_bytes++;
    auth.uuid_bytes--;assert(lya_tc_auth_checksum(&auth,&c)==-EINVAL);guards++;auth.uuid_bytes++;
    c.ret_val=1;assert(lya_tc_auth_verify(&auth,&c)==-EINVAL);guards++;c.ret_val=0;
    /* Original early agent filters really must not dereference UUID/token. */
    auth.uuid=NULL;auth.token=NULL;c.agent_id=1;
    assert(!lya_tc_auth_timestamp(&auth,&c)&&!lya_tc_auth_checksum(&auth,&c));guards++;
    printf("TRUSTEDCORE_AUTH_PASS wire_cases=%u counter_cases=%u corruptions=%u guards=%u\n",wire,counters,corruption,guards);
    return 0;
}
