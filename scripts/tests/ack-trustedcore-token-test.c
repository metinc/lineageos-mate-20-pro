/* SPDX-License-Identifier: GPL-2.0-only */
#define main auth_regression_main
#include "ack-trustedcore-command-auth-test.c"
#undef main
#include "lya-trustedcore-token.h"
#define TOKEN_SAVE_LEN 24
#define TIMESTAMP_SAVE_INDEX 16
#define KERNAL_API_INDEX 40
#define KERNAL_API_LEN 2
struct client_context { unsigned char uuid[16];void *teec_token;uint32_t cmd_id; };
typedef struct client_context TC_NS_ClientContext;
typedef struct { uint8_t *token_buffer; } TC_NS_Token;
typedef struct { uint8_t kernel_api;bool login_setup; } TC_NS_DEV_File;
_Static_assert(__builtin_offsetof(TC_NS_DEV_File,login_setup)==1,"Vendor adjacent login byte");
typedef int errno_t;
static unsigned char old_wire[42],old_client[24],new_client[24];
static int fail_read,fail_write,faults;
static struct { uint32_t tgid; } task={.tgid=1234};
#define current (&task)
static uint64_t virt_to_phys(void *p) { assert(p==old_wire);return 0x200002000ULL; }
static int memcpy_s(void *dst,size_t cap,const void *src,size_t n)
{ if(n>cap)return -EINVAL;memcpy(dst,src,n);return 0; }
static int memmove_s(void *dst,size_t cap,const void *src,size_t n)
{ if(n>cap)return -EINVAL;memmove(dst,src,n);return 0; }
static int memset_s(void *dst,size_t cap,int value,size_t n)
{ if(n>cap)return -EINVAL;memset(dst,value,n);return 0; }
static int copy_from_client(void *to,const void *from,size_t n,uint8_t api)
{ assert(api<=1&&n==24);if(fail_read)return -EFAULT;memcpy(to,from,n);return 0; }
static int copy_to_client(void *to,const void *from,size_t n,uint8_t api)
{ assert(api<=1&&n==24);if(fail_write)return -EFAULT;memcpy(to,from,n);return 0; }
#include "legacy-token.h"
static int read_client(void *ctx,__u8 *out,unsigned int n)
{ (void)ctx;assert(n==24);if(fail_read)return -EFAULT;memcpy(out,new_client,n);return 0; }
static int write_client(void *ctx,const __u8 *in,unsigned int n)
{ (void)ctx;assert(n==24);if(fail_write)return -EFAULT;memcpy(new_client,in,n);return 0; }
static void fault(void *ctx,int error)
{
    struct lya_tc_token *s=ctx;assert(error);
    assert(!pthread_mutex_trylock(&s->lock.value));pthread_mutex_unlock(&s->lock.value);faults++;
}
static void init(struct lya_tc_token *s)
{
    struct lya_tc_token_io io={.context=s,.read_client=read_client,.write_client=write_client,.fault=fault};
    assert(!lya_tc_token_init(s,&io));
}
static void cleanup(struct lya_tc_token *s) { assert(!pthread_mutex_destroy(&s->lock.value)); }
int main(void)
{
    assert(!auth_regression_main());
    struct lya_tc_session session={.phase=LYA_TC_SESSION_KEYS_READY,.info.scrambling={0x12345678,0xdeadbeef,0x89234567}};
    memcpy(legacy_session.secure_info.scrambling,session.info.scrambling,12);
    struct lya_tc_auth a={.session=&session,.uuid=uuid,.token=new_token,.uuid_phys=0x100001000ULL,
        .token_phys=0x200002000ULL,.dev_file_id=7,.context_id=19,.uuid_bytes=17,.token_bytes=42};
    unsigned int cases=0,resumes=0,guards=0;
    for(unsigned int trial=0;trial<64;trial++)for(unsigned int mode=0;mode<3;mode++) {
        struct lya_tc_token s={0};init(&s);
        for(unsigned int i=0;i<42;i++)s.persistent[i]=old_token[i]=random32();
        memcpy(old_client,old_token,16);memcpy(old_client+16,old_token+32,8);memcpy(new_client,old_client,24);
        memset(old_wire,0xa5,42);memset(new_token,0xa5,42);memset(uuid,0,17);uuid[0]=mode!=0;
        TC_NS_ClientContext context={.teec_token=old_client,.cmd_id=mode==1?2:mode==2?3:0x81};
        memcpy(context.uuid,uuid+1,16);TC_NS_Token token={.token_buffer=old_token};
        TC_NS_DEV_File file={.kernel_api=trial&1,.login_setup=(trial>>1)&1};
        struct lya_tc_command c={.uuid_phys=0x1000,.uuid_h_phys=1,.token_phys=0x2000,.token_h_phys=2,
            .dev_file_id=7,.context_id=19,.cmd_id=context.cmd_id};TC_NS_SMC_CMD old;
        memcpy(&old,&c,sizeof(old));
        assert(!fill_token_info(&old,&context,&token,&file,mode!=0,old_wire,42));
        assert(!lya_tc_token_prepare(&s,&a,&c,1234,file.kernel_api,file.login_setup));
        assert(!memcmp(&old,&c,sizeof(old))&&!memcmp(old_token,s.persistent,42)&&!memcmp(old_wire,new_token,42));
        assert(lya_tc_token_prepare(&s,&a,&c,1234,0,0)==-EBUSY);
        assert(!lya_tc_token_publish(&s));assert(lya_tc_token_abort(&s)==-EBUSY);
        for(unsigned int step=0;step<2;step++) {
            for(unsigned int i=0;i<42;i++)old_wire[i]=new_token[i]=random32();
            old_wire[41]=new_token[41]=trial&1?IS_SYNCED:UN_SYNCED;
            c.ret_val=step==0&&trial%2==0?0xffff2000U:0;
            if(mode==1)c.context_id=23;
            c.chksum=crc32_le(0,(void *)&c,101)^session.info.scrambling[2];memcpy(&old,&c,sizeof(old));
            assert(!post_process_token(&old,&context,&token,old_wire,42,file.kernel_api,mode!=0));
            assert(!lya_tc_token_receive(&s,&c));
            assert(!memcmp(old_token,s.persistent,42)&&!memcmp(old_wire,new_token,42)&&!memcmp(old_client,new_client,24));
            cases++;
            if(!c.ret_val)break;
            /* Original pending append does not import the client timestamp. */
            old_client[16]^=1;new_client[16]^=1;
            assert(!append_teec_token(&context,&token,&file,mode!=0,old_wire,42));
            assert(!lya_tc_token_resume(&s));
            assert(!memcmp(old_token,s.persistent,42)&&!memcmp(old_wire,new_token,42));
            assert(!lya_tc_token_publish(&s));resumes++;
        }
        assert(s.phase==LYA_TC_TOKEN_IDLE);cleanup(&s);
    }
    memset(uuid,0,17);memset(new_client,0,24);
    struct lya_tc_command c={.uuid_phys=0x1000,.uuid_h_phys=1,.token_phys=0x2000,.token_h_phys=2,
        .dev_file_id=7,.context_id=19,.cmd_id=0x81};
    struct lya_tc_token s={0};init(&s);
    new_client[16]=1;assert(lya_tc_token_prepare(&s,&a,&c,1234,0,0)==-ESTALE);guards++;
    new_client[16]=0;fail_read=1;assert(lya_tc_token_prepare(&s,&a,&c,1234,0,0)==-EFAULT);guards++;fail_read=0;
    assert(s.phase==LYA_TC_TOKEN_IDLE&&!s.persistent[0]);
    assert(!lya_tc_token_prepare(&s,&a,&c,1234,0,1));assert(!lya_tc_token_abort(&s));
    assert(s.phase==LYA_TC_TOKEN_IDLE&&!s.persistent[41]);guards++;
    assert(!lya_tc_token_prepare(&s,&a,&c,1234,0,1)&&!lya_tc_token_publish(&s));
    assert(lya_tc_token_abort(&s)==-EBUSY);guards++;
    new_token[41]=0;c.ret_val=0xffff2000U;assert(lya_tc_token_receive(&s,&c)==-EBADMSG);guards++;
    assert(s.phase==LYA_TC_TOKEN_POISONED&&faults==1);
    assert(lya_tc_token_resume(&s)==-EIO);assert(lya_tc_token_receive(&s,&c)==-EIO&&faults==1);guards++;cleanup(&s);
    for(unsigned int bad=0;bad<3;bad++) {
        memset(&s,0,sizeof(s));init(&s);memset(new_client,0,24);c.ret_val=0;c.context_id=19;
        assert(!lya_tc_token_prepare(&s,&a,&c,1234,0,1)&&!lya_tc_token_publish(&s));
        new_token[41]=IS_SYNCED;
        if(bad==0)c.context_id++;
        if(bad==1)c.token_h_phys++;
        c.chksum=crc32_le(0,(void *)&c,101)^session.info.scrambling[2];
        if(bad==2)fail_write=1;
        assert(lya_tc_token_receive(&s,&c)<0&&s.phase==LYA_TC_TOKEN_POISONED);guards++;
        fail_write=0;c.token_h_phys=2;cleanup(&s);
    }
    memset(&s,0,sizeof(s));init(&s);memset(new_client,0,24);c.context_id=19;c.ret_val=0;
    assert(!lya_tc_token_prepare(&s,&a,&c,1234,0,1)&&!lya_tc_token_publish(&s));
    new_token[41]=IS_SYNCED;c.chksum=crc32_le(0,(void *)&c,101)^session.info.scrambling[2];
    assert(!lya_tc_token_receive(&s,&c));
    a.context_id=c.context_id=20;
    assert(lya_tc_token_prepare(&s,&a,&c,1234,0,1)==-EACCES);guards++;a.context_id=c.context_id=19;
    a.dev_file_id=c.dev_file_id=8;
    assert(lya_tc_token_prepare(&s,&a,&c,1234,0,1)==-EACCES);guards++;a.dev_file_id=c.dev_file_id=7;
    uuid[1]=1;assert(lya_tc_token_prepare(&s,&a,&c,1234,0,1)==-EACCES);guards++;uuid[1]=0;
    struct lya_tc_session other=session;a.session=&other;
    assert(lya_tc_token_prepare(&s,&a,&c,1234,0,1)==-EACCES);guards++;a.session=&session;
    cleanup(&s);
    assert(faults==4);
    printf("TRUSTEDCORE_TOKEN_PASS transfers=%u pending_resumes=%u guards=%u faults=%d\n",cases,resumes,guards,faults);
    return 0;
}
