/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <linux/errno.h>
#include "lya-trustedcore-mailbox.h"
#define CONFIG_TEE_SMP
#define SECURITY_AUTH_ENHANCE
#define CONFIG_TEE_CFC_ABI
#define GFP_KERNEL 0
#define TEEC_SUCCESS 0
#define TEE_PARAM_TYPE_VALUE_INPUT 1
#define GLOBAL_CMD_ID_REGISTER_MAILBOX 0x17
#define tloge(...) ((void)0)
void memzero_explicit(void *p,size_t n) { volatile unsigned char *v=p;while(n--)*v++=0; }
static void *original_allocations[3],*memory;
static unsigned char *descriptor,*queue;
static unsigned int pool_allocs,desc_allocs,pool_frees,desc_frees;
static bool fail_pool,fail_desc;
static unsigned int original_count,registered;
static uint64_t pool_phys,desc_phys;
static unsigned char original_command[105],original_operation[120],original_uuid[17];
static void *kzalloc(size_t n,int flags)
{
    (void)flags;assert(original_count<3);void *p=calloc(1,n);assert(p);
    original_allocations[original_count++]=p;return p;
}
#define kfree free
uint64_t virt_to_phys(const void *p)
{
    if(p==memory)return pool_phys;
    if(p==descriptor)return desc_phys;
    if(p==original_allocations[1])return desc_phys;
    if(p==original_allocations[2])return desc_phys+24;
    assert(0);return 0;
}
/* Original command declaration precedes the peer prototype and registrar. */
#include "legacy-mailbox-types.h"
static int TC_NS_SMC(TC_NS_SMC_CMD *cmd,int flags)
{
    assert(!flags&&original_count==3);
    memcpy(original_command,cmd,sizeof(original_command));
    memcpy(original_operation,original_allocations[2],sizeof(original_operation));
    memcpy(original_uuid,original_allocations[1],sizeof(original_uuid));registered++;return 0;
}
#include "legacy-mailbox-register.h"
static struct lya_tc_mailbox pool;
static struct lya_tc_bootstrap boot;
void mutex_init(struct mutex *m) { m->unused=0; }
void mutex_lock(struct mutex *m) { assert(!m->unused);m->unused=1; }
void mutex_unlock(struct mutex *m) { assert(m->unused);m->unused=0; }
unsigned long __get_free_pages(unsigned int flags,unsigned int order)
{
    (void)flags;assert(order==10);pool_allocs++;if(fail_pool)return 0;
    memset(memory,0,LYA_TC_MAILBOX_BYTES);return (unsigned long)memory;
}
unsigned long get_zeroed_page(unsigned int flags)
{
    (void)flags;desc_allocs++;if(fail_desc)return 0;
    memset(descriptor,0,4096);return (unsigned long)descriptor;
}
void free_pages(unsigned long p,unsigned int order)
{ assert(p==(unsigned long)memory&&order==10);pool_frees++; }
void free_page(unsigned long p) { assert(p==(unsigned long)descriptor);desc_frees++; }
static void prepare(void)
{
    memset(&pool,0,sizeof(pool));memset(&boot,0,sizeof(boot));
    boot.phase=LYA_TC_BOOT_READY;boot.cfc_enabled=true;boot.queue=(void *)queue;boot.queue_phys=0x71000000;
    assert(!lya_tc_mailbox_prepare(&pool,&boot,memory,pool_phys,descriptor,desc_phys));
    assert(lya_tc_mailbox_releasable(&pool));
}
static void ready(void)
{
    prepare();assert(!lya_tc_mailbox_publish(&pool));assert(!lya_tc_mailbox_releasable(&pool));
    assert(!lya_tc_mailbox_finish(&pool,0));assert(!lya_tc_mailbox_releasable(&pool));
}
static void assert_zero(const void *p,unsigned int n)
{ const unsigned char *v=p;for(unsigned int i=0;i<n;i++)assert(!v[i]); }
static uint32_t rng=0x4c59414d;
static uint32_t random32(void) { rng^=rng<<13;rng^=rng>>17;rng^=rng<<5;return rng; }
int main(void)
{
    struct lya_tc_mailbox_handle handles[1024],h,old;
    bool active[1024]={0};unsigned int successful=0,registrations=0;
    memory=aligned_alloc(4096,LYA_TC_MAILBOX_BYTES);descriptor=aligned_alloc(4096,4096);queue=aligned_alloc(4096,4096);
    assert(memory&&descriptor&&queue);
    assert(sizeof(TC_NS_Operation)==sizeof(struct lya_tc_operation));
    assert(offsetof(TC_NS_Operation,sharemem)==offsetof(struct lya_tc_operation,sharemem));
    assert(offsetof(TC_NS_Operation,mb_buffer)==offsetof(struct lya_tc_operation,mb_buffer));
    for(unsigned int n=0;n<16;n++) {
        pool_phys=0x80000000ULL+(uint64_t)n*0x100000000ULL;desc_phys=0x72000000ULL+(uint64_t)n*0x100000000ULL;
        prepare();original_count=0;
        assert(!mailbox_register(memory,LYA_TC_MAILBOX_BYTES));
        assert(!memcmp(original_command,&pool.descriptor->command,105));
        assert(!memcmp(original_operation,&pool.descriptor->operation,120));
        assert(!memcmp(original_uuid,pool.descriptor->uuid,17));registrations++;
    }
    ready();
    /* Full exhaustion, then stale-handle rejection after same-address reuse. */
    for(unsigned int i=0;i<1024;i++)assert(!lya_tc_mailbox_alloc(&pool,1,&handles[i]));
    assert(lya_tc_mailbox_alloc(&pool,1,&h)==-ENOMEM);
    old=handles[0];assert(!lya_tc_mailbox_free(&pool,&old));
    assert(!lya_tc_mailbox_alloc(&pool,4096,&h));assert(h.offset==old.offset&&h.cookie!=old.cookie);
    assert(lya_tc_mailbox_free(&pool,&old)==-ESTALE);
    assert(!lya_tc_mailbox_free(&pool,&h));
    for(unsigned int i=1;i<1024;i++)assert(!lya_tc_mailbox_free(&pool,&handles[i]));
    assert(!lya_tc_mailbox_alloc(&pool,LYA_TC_MAILBOX_BYTES,&h));assert(h.pages==1024&&h.offset==0);
    /* A foreign owner with identical metadata must not accept this handle. */
    struct lya_tc_mailbox *foreign=malloc(sizeof(*foreign));assert(foreign);
    memcpy(foreign,&pool,sizeof(*foreign));
    assert(lya_tc_mailbox_free(foreign,&h)==-ESTALE);free(foreign);
    assert(!lya_tc_mailbox_free(&pool,&h));
    /* Mixed sizes: independent live ranges prove alignment/nonoverlap, and
     * writes to one allocation must not change any other live allocation.
     */
    for(unsigned int step=0;step<4096;step++) {
        unsigned int slot=random32()%128;
        if(active[slot]) {
            unsigned char *p=(unsigned char *)memory+handles[slot].offset;
            for(unsigned int i=0;i<handles[slot].pages*4096;i++)assert(p[i]==(unsigned char)(slot+1));
            if(step&1) {
                assert(!lya_tc_mailbox_submit(&pool,&handles[slot]));
                assert(lya_tc_mailbox_free(&pool,&handles[slot])==-EBUSY);
                assert(!lya_tc_mailbox_complete(&pool,&handles[slot]));
            }
            assert(!lya_tc_mailbox_free(&pool,&handles[slot]));
            assert_zero(p,handles[slot].pages*4096);active[slot]=false;
        } else {
            unsigned int bytes=1+random32()%(64*4096);
            int ret=lya_tc_mailbox_alloc(&pool,bytes,&handles[slot]);
            assert(!ret||ret==-ENOMEM);if(ret)continue;
            h=handles[slot];assert(h.pages*4096>=bytes&&h.pages*4096<2*bytes+4096);
            assert(!(h.pages&(h.pages-1))&&!(h.offset%(h.pages*4096)));
            for(unsigned int j=0;j<128;j++)if(active[j])
                assert(h.offset+h.pages*4096<=handles[j].offset||handles[j].offset+handles[j].pages*4096<=h.offset);
            void *p=NULL;uint64_t phys=0;
            assert(!lya_tc_mailbox_address(&pool,&h,&p,&phys));assert(p==(unsigned char *)memory+h.offset&&phys==pool_phys+h.offset);
            assert_zero(p,h.pages*4096);memset(p,slot+1,h.pages*4096);active[slot]=true;successful++;
        }
    }
    for(unsigned int i=0;i<128;i++)if(active[i])assert(!lya_tc_mailbox_free(&pool,&handles[i]));
    assert_zero(memory,LYA_TC_MAILBOX_BYTES);
    /* Unknown ownership prevents all reuse until reboot. */
    assert(!lya_tc_mailbox_alloc(&pool,4097,&h));assert(!lya_tc_mailbox_submit(&pool,&h));
    assert(lya_tc_mailbox_submit(&pool,&h)==-EBUSY);
    lya_tc_mailbox_poison(&pool);
    assert(lya_tc_mailbox_free(&pool,&h)==-EIO);
    assert(lya_tc_mailbox_complete(&pool,&h)==-EIO);
    assert(!lya_tc_mailbox_releasable(&pool));
    prepare();assert(!lya_tc_mailbox_publish(&pool));assert(lya_tc_mailbox_finish(&pool,-EIO)==-EIO);
    assert(pool.phase==LYA_TC_MAILBOX_POISONED&&!lya_tc_mailbox_releasable(&pool));
    ready();pool.sequence=~0ULL;assert(lya_tc_mailbox_alloc(&pool,1,&h)==-EOVERFLOW);
    assert(lya_tc_mailbox_alloc(&pool,0,&h)==-EINVAL);
    assert(lya_tc_mailbox_alloc(&pool,LYA_TC_MAILBOX_BYTES+1,&h)==-EINVAL);
    memset(&pool,0,sizeof(pool));
    assert(lya_tc_mailbox_prepare(&pool,&boot,memory,pool_phys,descriptor,pool_phys)==-EINVAL);
    assert(lya_tc_mailbox_prepare(&pool,&boot,memory,pool_phys+4096,descriptor,desc_phys)==-EINVAL);
    boot.cfc_enabled=false;
    assert(lya_tc_mailbox_prepare(&pool,&boot,memory,pool_phys,descriptor,desc_phys)==-EACCES);
    assert(!pool.memory&&!pool.descriptor);
    assert(registered==registrations);
    /* Execute the actual native owner against an allocation/physical-map
     * fixture, checking every unpublished cleanup and published discard gate.
     */
    struct lya_tc_mailbox_native *native=calloc(1,sizeof(*native));assert(native);
    assert(!lya_tc_mailbox_native_init(native));
    assert(lya_tc_mailbox_native_prepare(native,&boot)==-EACCES);assert(!pool_allocs);
    boot.cfc_enabled=true;fail_pool=true;
    assert(lya_tc_mailbox_native_prepare(native,&boot)==-ENOMEM);
    assert(pool_allocs==1&&!desc_allocs&&!pool_frees);fail_pool=false;fail_desc=true;
    assert(lya_tc_mailbox_native_prepare(native,&boot)==-ENOMEM);
    assert(pool_allocs==2&&desc_allocs==1&&pool_frees==1&&!desc_frees);fail_desc=false;
    assert(!lya_tc_mailbox_native_prepare(native,&boot));
    memset(memory,0xa5,LYA_TC_MAILBOX_BYTES);memset(descriptor,0xa5,4096);
    assert(!lya_tc_mailbox_native_discard(native));
    assert_zero(memory,LYA_TC_MAILBOX_BYTES);assert_zero(descriptor,4096);
    assert(pool_frees==2&&desc_frees==1&&!native->pool.memory);
    assert(!lya_tc_mailbox_native_prepare(native,&boot));
    assert(!lya_tc_mailbox_publish(&native->pool));
    assert(lya_tc_mailbox_native_discard(native)==-EBUSY);
    assert(lya_tc_mailbox_finish(&native->pool,-EIO)==-EIO);
    assert(lya_tc_mailbox_native_discard(native)==-EBUSY);
    assert(pool_frees==2&&desc_frees==1);free(native);
    /* Synthetic peers are finished; real published pools have no release API. */
    free(memory);free(descriptor);free(queue);
    printf("TRUSTEDCORE_MAILBOX_PASS original_registrations=%u mixed_operations=4096 successful_allocations=%u exhaustion_pages=1024 native_lifetime_cases=6\n",registrations,successful);
    return 0;
}
