/* SPDX-License-Identifier: GPL-2.0-only */
#define main mailbox_regression_main
#include "ack-trustedcore-mailbox-test.c"
#undef main
#include "lya-trustedcore-notify.h"
#include <linux/atomic.h>
#include <asm/barrier.h>
#define PAGE_SIZE 4096
#define GLOBAL_CMD_ID_REGISTER_NOTIFY_MEMORY 8
#define TEEC_ERROR_GENERIC 0xffff0000U
#define SZ_4K 4096
#define tlogd(...) ((void)0)
#define TCDEBUG(...) ((void)0)
#define EOK 0
#define noinline __attribute__((noinline))
#define NOTIFY_DATA_ENTRY_WAKEUP 3
#define NOTIFY_DATA_ENTRY_SHADOW 4
#define NOTIFY_DATA_ENTRY_FIQSHD 5
#define NOTIFY_DATA_ENTRY_SHADOW_EXIT 6
static unsigned char *notify_original_page;
static void *notify_pack;
static struct lya_tc_notify *active_notify;
static bool change_control;
void model_notify_barrier(void)
{
    if(change_control) { active_notify->page->entry[2].control^=1;change_control=false; }
}
static int memcpy_s(void *d,size_t cap,const void *s,size_t n)
{ if(n>cap)return -EINVAL;memcpy(d,s,n);return 0; }
struct mb_cmd_pack { unsigned char uuid[17];TC_NS_Operation operation; };
static struct mb_cmd_pack *mailbox_alloc_cmd_pack(void)
{ notify_pack=calloc(1,4096);assert(notify_pack);return notify_pack; }
static void mailbox_free(void *p) { assert(p==notify_pack);free(p); }
static uint64_t notify_phys(const void *p)
{
    if(p==notify_original_page)return pool_phys;
    if(p==notify_pack)return desc_phys;
    assert(p==(unsigned char *)notify_pack+24);return desc_phys+24;
}
static int notify_smc(TC_NS_SMC_CMD *cmd,int flags)
{
    assert(!flags);struct mb_cmd_pack *p=notify_pack;
    memcpy(original_command,cmd,105);memcpy(original_operation,&p->operation,120);memcpy(original_uuid,p->uuid,17);
    return 0;
}
#define virt_to_phys notify_phys
#define TC_NS_SMC notify_smc
#include "legacy-notify.h"
#undef TC_NS_SMC
#undef virt_to_phys
static struct lya_tc_notify n;
static void setup(void)
{
    memset(&n,0,sizeof(n));
    assert(!lya_tc_notify_prepare(&n,memory,pool_phys,descriptor,desc_phys));
    assert(lya_tc_notify_releasable(&n));
    assert(!lya_tc_notify_publish(&n));assert(!lya_tc_notify_releasable(&n));
    assert(!lya_tc_notify_activate(&n,0));
    memset(notify_original_page,0,4096);g_notify_data=(void *)notify_original_page;active_notify=&n;
}
int main(void)
{
    unsigned int events=0;
    assert(!mailbox_regression_main());
    memory=aligned_alloc(4096,4096);descriptor=aligned_alloc(4096,4096);notify_original_page=aligned_alloc(4096,4096);
    assert(memory&&descriptor&&notify_original_page);
    assert(sizeof(struct notify_data_entry)==sizeof(struct lya_tc_notify_entry));
    assert(sizeof(struct notify_context_timer)==sizeof(struct lya_tc_notify_timer));
    assert(offsetof(struct notify_data_entry,context)==offsetof(struct lya_tc_notify_entry,context));
    assert(sizeof(struct notify_data_struct)==sizeof(struct lya_tc_notify_page));
    assert(NOTIFY_DATA_ENTRY_COUNT==LYA_TC_NOTIFY_COUNT);
    for(unsigned int high=0;high<16;high++) {
        pool_phys=0x73000000ULL+((uint64_t)high<<32);desc_phys=0x74000000ULL+((uint64_t)high<<32);
        setup();assert(!TC_NS_register_notify_data_memery());
        assert(!memcmp(original_command,&n.descriptor->command,105));
        assert(!memcmp(original_operation,&n.descriptor->operation,120));
        assert(!memcmp(original_uuid,n.descriptor->uuid,17));
    }
    for(unsigned int index=2;index<72;index++)for(unsigned int type=3;type<=6;type++) {
        setup();struct notify_data_entry *e=&g_notify_data->entry[index];
        e->entry_type=type;e->filled=1;
        for(unsigned int i=0;i<sizeof(e->context);i++)((unsigned char *)&e->context)[i]=(unsigned char)(index*17+i);
        g_notify_data->meta.context.meta.recv_s=0xffffffff;g_notify_data->meta.context.meta.recv_w=0xffffffff;
        memcpy(n.page,notify_original_page,4096);
        struct notify_data_entry copy;
        assert(!get_notify_data_entry(&copy));assert(!lya_tc_notify_take(&n,0));
        assert(!memcmp(&copy,&n.pending,sizeof(copy)));assert(n.pending_valid);
        assert(!memcmp(notify_original_page,n.page,4096));
        assert(lya_tc_notify_take(&n,0)==-EBUSY);assert(!lya_tc_notify_handled(&n));
        assert_zero(&n.pending,sizeof(n.pending));assert(lya_tc_notify_take(&n,0)==-EAGAIN);events++;
    }
    for(unsigned int type=1;type<=2;type++) {
        setup();n.page->entry[type-1].control=LYA_TC_NOTIFY_FILLED|type;
        n.page->entry[type-1].context.timer.session_id=99;
        assert(lya_tc_notify_take(&n,0)==-EAGAIN);assert(!lya_tc_notify_take(&n,type));
        assert(n.pending.context.timer.session_id==99);assert(!lya_tc_notify_handled(&n));
    }
    for(unsigned int mask=1;mask<=3;mask++) {
        setup();unsigned int bits=((mask&1)?1U<<LYA_TC_NOTIFY_WAKEUP:0)|((mask&2)?1U<<LYA_TC_NOTIFY_FIQ:0);
        n.page->meta.context.stats.missed=bits;
        assert(!lya_tc_notify_take_missed(&n)&&n.missed==bits&&!n.page->meta.context.stats.missed);
        assert(lya_tc_notify_take(&n,0)==-EBUSY);
        if(mask&1)assert(!lya_tc_notify_handled_missed(&n,1U<<LYA_TC_NOTIFY_WAKEUP));
        if(mask&2)assert(!lya_tc_notify_handled_missed(&n,1U<<LYA_TC_NOTIFY_FIQ));
        assert(!n.missed&&lya_tc_notify_take_missed(&n)==-EAGAIN);
    }
    setup();n.page->meta.context.stats.missed=0x80000000;
    assert(!lya_tc_notify_take_missed(&n));assert(lya_tc_notify_handled_missed(&n,0x80000000)==-EINVAL);
    lya_tc_notify_poison(&n);assert(n.missed==0x80000000&&!lya_tc_notify_releasable(&n));
    for(unsigned int type=0;type<=8;type++)if(type<3||type>6) {
        setup();g_notify_data->entry[2].filled=1;g_notify_data->entry[2].entry_type=type;
        memcpy(n.page,notify_original_page,4096);struct notify_data_entry copy;
        assert(get_notify_data_entry(&copy)==-1);assert(lya_tc_notify_take(&n,0)==-EPROTO);
        assert(!memcmp(n.page,notify_original_page,4096)&&n.phase==LYA_TC_NOTIFY_POISONED);
    }
    setup();n.page->entry[2].control=LYA_TC_NOTIFY_FILLED|LYA_TC_NOTIFY_WAKEUP;change_control=true;
    assert(lya_tc_notify_take(&n,0)==-EPROTO);assert(n.pending_valid&&n.phase==LYA_TC_NOTIFY_POISONED);
    assert(n.page->entry[2].control&LYA_TC_NOTIFY_FILLED);
    setup();n.page->entry[2].control=LYA_TC_NOTIFY_FILLED|LYA_TC_NOTIFY_WAKEUP;
    assert(!lya_tc_notify_take(&n,0));struct lya_tc_notify_entry saved=n.pending;
    lya_tc_notify_poison(&n);assert(lya_tc_notify_handled(&n)==-EINVAL);
    assert(!memcmp(&saved,&n.pending,sizeof(saved))&&n.pending_valid&&!lya_tc_notify_releasable(&n));
    free(memory);free(descriptor);free(notify_original_page);
    printf("TRUSTEDCORE_NOTIFY_PASS original_registrations=16 original_events=%u fixed_slots=2 missed_masks=4 ownership_faults=7\n",events);
    return 0;
}
