/* SPDX-License-Identifier: GPL-2.0-only */
/* Reuse the independently checked synthetic AES/original-framing backend. */
#define main crypto_regression_main
#include "ack-trustedcore-crypto-test.c"
#undef main
#include <stdlib.h>
#include "lya-trustedcore-session.h"
#define CIPHER_KEY_BYTESIZE 32
#define SCRAMBLING_NUMBER 3
#define MAGIC_SIZE 16
#define MAGIC_STRING "Trusted-magic"
#define ALIGN_UP(n,a) (((n)+(a)-1)&~((a)-1))
#define GFP_KERNEL 0
#define crc32 crc32_le
static int strncpy_s(void *dst,size_t cap,const char *src,size_t n)
{ if(strlen(src)+1>cap||strlen(src)+1>n)return -EINVAL;memcpy(dst,src,strlen(src)+1);return 0; }
static void *kzalloc(size_t n,int flags) { (void)flags;return calloc(1,n); }
#define kfree free
uint32_t crc32_le(uint32_t crc,const unsigned char *bytes,size_t n)
{
    while(n--) { crc^=*bytes++;for(unsigned int j=0;j<8;j++)crc=(crc>>1)^((0U-(crc&1))&0xedb88320U); }
    return crc;
}
#pragma GCC diagnostic push
/* Vendor magic is int8_t[16], passed to strncmp's char pointer unchanged. */
#pragma GCC diagnostic ignored "-Wpointer-sign"
#include "legacy-session.h"
#pragma GCC diagnostic pop

static const struct lya_tc_crypto_io session_io={.random=random_cb,.cbc=cbc_cb};
static int zero_random(void *ctx,void *out,unsigned int bytes)
{ (void)ctx;memset(out,0,bytes);return 0; }
static void setup(struct lya_tc_session *s,struct lya_tc_bootstrap *boot,unsigned char *request)
{
    memset(s,0,sizeof(*s));memset(boot,0,sizeof(*boot));
    boot->phase=LYA_TC_BOOT_READY;boot->cfc_enabled=true;
    for(unsigned int i=0;i<32;i++)boot->root.key[i]=(unsigned char)(i*31+5);
    assert(!lya_tc_session_get_request(s,&session_io,request,LYA_TC_SESSION_WIRE_BYTES));
    assert(s->phase==LYA_TC_SESSION_WAITING&&s->info.challenge_word);
    for(unsigned int i=0;i<LYA_TC_SESSION_WIRE_BYTES;i++)
        if(i<24||i>=28)assert(!request[i]);
    assert(!memcmp(request+24,&s->info.challenge_word,4));
}
static void encrypt_reply(struct lya_tc_bootstrap *boot,unsigned char *plain,unsigned char *cipher)
{
    assert(!crypto_session_aescbc_key256(plain,96,cipher,112,boot->root.key,NULL,ENCRYPT));
}
int main(void)
{
    struct lya_tc_session s;
    struct lya_tc_bootstrap boot;
    unsigned char request[112],reply[112],plain[96],legacy[112],actual[112];
    struct session_secure_params original;
    unsigned int successful=0,corruptions=0;
    assert(!crypto_regression_main());
    assert(sizeof(struct session_crypto_info)==sizeof(struct lya_tc_root_crypto));
    assert(sizeof(struct encryption_head)==sizeof(struct lya_tc_encryption_head));
    assert(sizeof(struct session_secure_params)==sizeof(struct lya_tc_session_params));
    assert(sizeof(struct session_secure_info)==sizeof(struct lya_tc_session_info));
    assert(offsetof(struct session_secure_params,payload)==offsetof(struct lya_tc_session_params,payload));
    for(unsigned int seed=0;seed<64;seed++) {
        setup(&s,&boot,request);memset(&original,0,sizeof(original));
        unsigned char *payload=(unsigned char *)&original.payload;
        for(unsigned int i=0;i<sizeof(original.payload);i++)payload[i]=(unsigned char)(seed*17+i*7);
        assert(!set_encryption_head(&original.head,payload,sizeof(original.payload)));
        assert(is_valid_encryption_head(&original.head,payload,sizeof(original.payload)));
        memset(plain,0,sizeof(plain));memcpy(plain,&original,sizeof(original));
        assert(!crypto_aescbc_cms_padding(plain,sizeof(plain),sizeof(original)));
        encrypt_reply(&boot,plain,reply);
        assert(!lya_tc_session_get_response(&s,&session_io,&boot,reply,sizeof(reply)));
        assert(s.phase==LYA_TC_SESSION_KEYS_READY);
        assert(!memcmp(s.info.scrambling,original.payload.tee2ree.scrambling,12));
        assert(!memcmp(&s.info.crypto_info,&original.payload.tee2ree.crypto_info,48));
        memcpy(&g_cur_session_secure_info,&s.info,sizeof(s.info));
        assert(!generate_encrypted_session_secure_params(legacy,sizeof(legacy)));
        assert(!lya_tc_session_open_params(&s,&session_io,actual,sizeof(actual)));
        assert(!memcmp(legacy,actual,sizeof(actual)));successful++;
        assert(!crypto_session_aescbc_key256(actual,112,plain,96,s.info.crypto_info.key,NULL,DECRYPT));
        struct session_secure_params decoded;memcpy(&decoded,plain,sizeof(decoded));
        assert(is_valid_encryption_head(&decoded.head,(void *)&decoded.payload,sizeof(decoded.payload)));
        assert(decoded.payload.ree2tee.challenge_word==s.info.challenge_word);
        for(unsigned int i=sizeof(decoded);i<sizeof(plain);i++)assert(plain[i]==12);
        lya_tc_session_clear(&s);for(unsigned int i=0;i<sizeof(s);i++)assert(!((unsigned char *)&s)[i]);
    }
    /* Compare every flipped bit of the original 84-byte plaintext record.
     * Only the two unused magic bytes are accepted by the original validator.
     */
    for(unsigned int bit=0;bit<84*8;bit++) {
        setup(&s,&boot,request);memset(&original,0,sizeof(original));
        for(unsigned int i=0;i<sizeof(original.payload);i++)((unsigned char *)&original.payload)[i]=(unsigned char)(i+23);
        assert(!set_encryption_head(&original.head,(void *)&original.payload,sizeof(original.payload)));
        ((unsigned char *)&original)[bit/8]^=1U<<(bit%8);
        bool valid=is_valid_encryption_head(&original.head,(void *)&original.payload,sizeof(original.payload));
        memset(plain,0,sizeof(plain));memcpy(plain,&original,sizeof(original));encrypt_reply(&boot,plain,reply);
        int ret=lya_tc_session_get_response(&s,&session_io,&boot,reply,sizeof(reply));
        assert((ret==0)==valid);
        if(!valid) { assert(ret==-EBADMSG&&s.phase==LYA_TC_SESSION_POISONED);
            for(unsigned int i=0;i<sizeof(s.info);i++)assert(!((unsigned char *)&s.info)[i]); }
        corruptions++;
    }
    setup(&s,&boot,request);boot.cfc_enabled=false;
    assert(lya_tc_session_get_response(&s,&session_io,&boot,reply,sizeof(reply))==-EACCES);
    assert(s.phase==LYA_TC_SESSION_POISONED);
    assert(lya_tc_session_get_request(&s,&session_io,request,sizeof(request))==-EBUSY);
    assert(lya_tc_session_open_params(&s,&session_io,actual,sizeof(actual))==-EACCES);
    setup(&s,&boot,request);cipher_error=-EIO;
    assert(lya_tc_session_get_response(&s,&session_io,&boot,reply,sizeof(reply))==-EIO);
    assert(s.phase==LYA_TC_SESSION_POISONED);cipher_error=0;
    lya_tc_session_clear(&s);random_error=-EIO;memset(request,0x9a,sizeof(request));
    assert(lya_tc_session_get_request(&s,&session_io,request,sizeof(request))==-EIO);
    assert(s.phase==LYA_TC_SESSION_NEW);for(unsigned int i=0;i<sizeof(request);i++)assert(request[i]==0x9a);
    random_error=0;
    struct lya_tc_crypto_io zero_io=session_io;zero_io.random=zero_random;
    assert(lya_tc_session_get_request(&s,&zero_io,request,sizeof(request))==-EFAULT);
    assert(s.phase==LYA_TC_SESSION_NEW);
    for(unsigned int i=0;i<sizeof(request);i++)assert(request[i]==0x9a);
    setup(&s,&boot,request);memset(&original,0,sizeof(original));
    assert(!set_encryption_head(&original.head,(void *)&original.payload,sizeof(original.payload)));
    memset(plain,0,sizeof(plain));memcpy(plain,&original,sizeof(original));encrypt_reply(&boot,plain,reply);
    assert(!lya_tc_session_get_response(&s,&session_io,&boot,reply,sizeof(reply)));
    struct lya_tc_session saved=s;
    memset(actual,0x9a,sizeof(actual));random_error=-EIO;
    assert(lya_tc_session_open_params(&s,&session_io,actual,sizeof(actual))==-EIO);
    assert(!memcmp(&saved,&s,sizeof(s)));
    for(unsigned int i=0;i<sizeof(actual);i++)assert(actual[i]==0x9a);
    random_error=0;
    printf("TRUSTEDCORE_SESSION_PASS original_open_cases=%u response_bit_cases=%u failure_cases=7\n",successful,corruptions);
    return 0;
}
