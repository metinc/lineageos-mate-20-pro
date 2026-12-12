/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <openssl/evp.h>
#include <linux/errno.h>
#include "lya-trustedcore-crypto.h"

#define IV_BYTESIZE 16
#define CIPHER_BLOCK_BYTESIZE 16
#define ENCRYPT 1
#define DECRYPT 0
#define EOK 0
#define tloge(...) ((void)0)
static int random_error, cipher_error;
static unsigned int calls;
void memzero_explicit(void *p, size_t n) { volatile unsigned char *b=p;while(n--)*b++=0; }
static int __generate_random_data(void *p, unsigned int n)
{
    if(random_error)return random_error;
    for(unsigned int i=0;i<n;i++)((unsigned char *)p)[i]=(unsigned char)(i*19+7);
    return 0;
}
static int memset_s(void *p,size_t cap,int c,size_t n)
{ if(n>cap)return -EINVAL;memset(p,c,n);return 0; }
static int __crypto_aescbc_key256(uint8_t *out,const uint8_t *in,const uint8_t *iv,
                                 const uint8_t *key,int32_t bytes,uint32_t encrypt)
{
    EVP_CIPHER_CTX *ctx;
    int n=0, tail=0;
    calls++;
    if(cipher_error)return cipher_error;
    ctx=EVP_CIPHER_CTX_new();assert(ctx);
    assert(EVP_CipherInit_ex(ctx,EVP_aes_256_cbc(),NULL,key,iv,encrypt)==1);
    assert(EVP_CIPHER_CTX_set_padding(ctx,0)==1);
    assert(EVP_CipherUpdate(ctx,out,&n,in,bytes)==1);
    assert(EVP_CipherFinal_ex(ctx,out+n,&tail)==1);
    assert(n+tail==bytes);EVP_CIPHER_CTX_free(ctx);return 0;
}
#include "legacy-crypto.h"
static int random_cb(void *ctx,void *p,unsigned int n)
{ (void)ctx;return __generate_random_data(p,n); }
static int cbc_cb(void *ctx,void *out,const void *in,unsigned int n,
                  const unsigned char *key,const unsigned char *iv,bool encrypt)
{ (void)ctx;return __crypto_aescbc_key256(out,in,iv,key,(int)n,encrypt); }
int main(void)
{
    const struct lya_tc_crypto_io io={.random=random_cb,.cbc=cbc_cb};
    unsigned char key[32],iv[16],plain[512],legacy[528],actual[528],a[528],b[528];
    unsigned int compared=0,paddings=0;
    for(unsigned int j=0;j<32;j++)key[j]=(unsigned char)j;
    for(unsigned int j=0;j<16;j++)iv[j]=(unsigned char)(j*7);
    for(unsigned int n=16;n<=512;n+=16)for(unsigned int seed=0;seed<8;seed++) {
        for(unsigned int j=0;j<n;j++)plain[j]=(unsigned char)(j*31+seed*13);
        for(unsigned int explicit=0;explicit<2;explicit++) {
            unsigned int wire=n+(explicit?0:16);
            unsigned char *v=explicit?iv:NULL;
            memset(legacy,0,sizeof(legacy));memset(actual,0,sizeof(actual));
            assert(!crypto_session_aescbc_key256(plain,n,legacy,wire,key,v,ENCRYPT));
            assert(!lya_tc_crypto_session(&io,plain,n,actual,wire,key,v,true));
            assert(!memcmp(legacy,actual,sizeof(actual)));
            assert(!crypto_session_aescbc_key256(legacy,wire,a,n,key,v,DECRYPT));
            assert(!lya_tc_crypto_session(&io,actual,wire,b,n,key,v,false));
            assert(!memcmp(a,b,n)&&!memcmp(b,plain,n));
            memcpy(a,plain,n);memcpy(b,plain,n);
            assert(!crypto_session_aescbc_key256(a,n,a,wire,key,v,ENCRYPT));
            assert(!lya_tc_crypto_session(&io,b,n,b,wire,key,v,true));
            assert(!memcmp(a,b,wire));
            assert(!crypto_session_aescbc_key256(a,wire,a,n,key,v,DECRYPT));
            assert(!lya_tc_crypto_session(&io,b,wire,b,n,key,v,false));
            assert(!memcmp(a,b,n)&&!memcmp(b,plain,n));compared+=4;
        }
    }
    /* NIST SP800-38A F.2.5 AES-256 CBC first block; literal public vector. */
    {
        const unsigned char nk[]={0x60,0x3d,0xeb,0x10,0x15,0xca,0x71,0xbe,0x2b,0x73,0xae,0xf0,0x85,0x7d,0x77,0x81,
          0x1f,0x35,0x2c,0x07,0x3b,0x61,0x08,0xd7,0x2d,0x98,0x10,0xa3,0x09,0x14,0xdf,0xf4};
        const unsigned char np[]={0x6b,0xc1,0xbe,0xe2,0x2e,0x40,0x9f,0x96,0xe9,0x3d,0x7e,0x11,0x73,0x93,0x17,0x2a};
        const unsigned char nc[]={0xf5,0x8c,0x4c,0x04,0xd6,0xe5,0xf1,0xba,0x77,0x9e,0xab,0xfb,0x5f,0x7b,0xfb,0xd6};
        for(unsigned int i=0;i<16;i++)iv[i]=(unsigned char)i;
        assert(!lya_tc_crypto_session(&io,np,16,actual,16,nk,iv,true));
        assert(!memcmp(actual,nc,16));
        assert(!lya_tc_crypto_session(&io,nc,16,actual,16,nk,iv,false));assert(!memcmp(actual,np,16));
    }
    for(unsigned int n=16;n<=512;n+=16)for(unsigned int payload=0;payload<=n+1;payload++) {
        memset(a,0xa5,sizeof(a));memset(b,0xa5,sizeof(b));
        assert(crypto_aescbc_cms_padding(a,n,payload)==lya_tc_crypto_pad(b,n,payload));
        assert(!memcmp(a,b,sizeof(a)));paddings++;
    }
    calls=0;
    assert(lya_tc_crypto_session(&io,plain,0,actual,16,key,iv,true)==-EINVAL);
    assert(lya_tc_crypto_session(&io,plain,17,actual,17,key,iv,true)==-EINVAL);
    assert(lya_tc_crypto_session(&io,plain,16,actual,16,key,NULL,true)==-EINVAL);
    assert(lya_tc_crypto_session(&io,plain,16,plain+1,16,key,iv,true)==-EINVAL);
    assert(lya_tc_crypto_session(&io,plain,LYA_TC_CRYPTO_MAX_BYTES+16,actual,16,key,iv,true)==-EINVAL);
    assert(!calls);
    memset(actual,0x9a,sizeof(actual));memcpy(a,actual,sizeof(a));
    random_error=-EIO;assert(lya_tc_crypto_session(&io,plain,16,actual,32,key,NULL,true)==-EIO);
    assert(!calls&&!memcmp(a,actual,sizeof(a)));random_error=0;
    cipher_error=-EIO;assert(lya_tc_crypto_session(&io,plain,16,actual,32,key,NULL,true)==-EIO);
    assert(calls==1&&!memcmp(a,actual,sizeof(a)));cipher_error=0;
    printf("TRUSTEDCORE_CRYPTO_PASS original_cases=%u padding_cases=%u nist_cases=2 invalid_cases=5 failures=2\n",compared,paddings);
    return 0;
}
