/* SPDX-License-Identifier: GPL-2.0-only */
/* Synthetic keys only. No fixture or output is obtained from the phone. */
#include <assert.h>
#include <linux/errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "lya-trustedcore-bootstrap.h"
#include "bootstrap-fixtures.h"

uint32_t crc32_le(uint32_t crc, const void *data, size_t size)
{
	const uint8_t *p = data;
	while (size--) {
		crc ^= *p++;
		for (unsigned int bit = 0; bit < 8; ++bit)
			crc = (crc >> 1) ^ ((crc & 1) ? 0xedb88320U : 0);
	}
	return crc;
}
void memzero_explicit(void *p, size_t size)
{
	volatile unsigned char *v = p;
	while (size--) *v++ = 0;
}

/* Compatibility shims for the unchanged Huawei helper bodies. */
#define GFP_KERNEL 0
#define tloge(...) ((void)0)
#define DMA_TO_DEVICE 1
#define crc32 crc32_le
typedef uint64_t u64;
typedef struct lya_tc_queue TC_NS_SMC_QUEUE;
static struct session_crypto_info *g_session_root_key;
static TC_NS_SMC_QUEUE *cmd_data;
static unsigned int *cfc_seqlock;
static bool cfc_is_enabled;
static uint64_t code_phys, rules_phys;
char __cfc_area_start[LYA_TC_CFC_CODE_BYTES] __attribute__((aligned(4096)));
char __cfc_rules_start[LYA_TC_CFC_RULE_BYTES] __attribute__((aligned(4096)));
extern char __cfc_area_stop[], __cfc_rules_stop[];
__asm__(".global __cfc_area_stop\n.set __cfc_area_stop, __cfc_area_start + 524288\n"
        ".global __cfc_rules_stop\n.set __cfc_rules_stop, __cfc_rules_start + 784\n");
static uint64_t virt_to_phys(const void *p)
{
	uintptr_t v = (uintptr_t)p, start = (uintptr_t)__cfc_area_start;
	if (v >= start && v <= start + LYA_TC_CFC_CODE_BYTES) return code_phys + v - start;
	start = (uintptr_t)__cfc_rules_start;
	assert(v >= start && v <= start + LYA_TC_CFC_RULE_BYTES);
	return rules_phys + v - start;
}
static void __dma_map_area(void *p, size_t bytes, int direction)
{ assert(p == __cfc_area_start && bytes == LYA_TC_CFC_CODE_BYTES && direction == DMA_TO_DEVICE); }
static void *kzalloc(size_t size, int flags) { (void)flags; return calloc(1,size); }
static void kfree(void *p) { free(p); }
static int memcpy_s(void *dest, size_t capacity, const void *src, size_t bytes)
{ assert(bytes <= capacity); memcpy(dest,src,bytes); return 0; }
static int memset_s(void *dest, size_t capacity, int value, size_t bytes)
{ assert(bytes <= capacity); memset(dest,value,bytes); return 0; }
#include "legacy-bootstrap.h"
_Static_assert(sizeof(struct session_crypto_info)==sizeof(struct lya_tc_root_crypto), "Original root crypto size");
_Static_assert(__builtin_offsetof(struct session_crypto_info,iv)==__builtin_offsetof(struct lya_tc_root_crypto,iv), "Original IV offset");

_Alignas(4096) static unsigned char page[4096], original_page[4096];
static struct lya_tc_bootstrap state;
static void zero_state(void) { memset(page,0,sizeof(page)); memset(&state,0,sizeof(state)); }
static struct lya_tc_bootstrap_regions regions(void)
{
	return (struct lya_tc_bootstrap_regions){rules_phys,784,code_phys,524288};
}
static void prepared(void)
{
	zero_state();struct lya_tc_bootstrap_regions r=regions();
	assert(lya_tc_bootstrap_prepare(&state,page,0x10000000,sizeof(page),&r)==0);
}
static void published(void)
{
	prepared();assert(lya_tc_bootstrap_publish(&state,0)==0);
}
static void reply(const struct lya_tc_root_crypto *root, uint32_t flag)
{
	memset(state.queue->in,0xa5,sizeof(state.queue->in));
	memset(state.queue->out,0x5a,sizeof(state.queue->out));
	uint32_t crc=crc32_le(0,root,sizeof(*root));
	memcpy(state.queue->in,&crc,4);
	memcpy((unsigned char *)state.queue->in+4,root,sizeof(*root));
	memcpy(state.queue->out,&flag,4);
	memcpy(original_page,page,4096);cmd_data=(void *)original_page;
}
static int all_zero(const void *p, size_t size)
{ const unsigned char *b=p;while(size--) if(*b++) return 0;return 1; }
static void consumed(int expected)
{
	assert(lya_tc_bootstrap_consume(&state)==expected);
	assert(all_zero(state.queue->in,sizeof(state.queue->in)));
	assert(all_zero(state.queue->out,sizeof(state.queue->out)));
	assert(!lya_tc_bootstrap_page_releasable(&state));
	assert(lya_tc_bootstrap_consume(&state)==-EBUSY);
	if (expected) assert(state.phase==LYA_TC_BOOT_POISONED && !state.cfc_enabled && all_zero(&state.root,sizeof(state.root)));
	else assert(state.phase==LYA_TC_BOOT_READY && state.cfc_enabled);
}
int main(void)
{
	unsigned int fixtures=0,corruptions=0,flags=0,invalid=0;
	code_phys=0x20000000;rules_phys=0x60000000;
	for (unsigned int fixture=0;fixture<64;++fixture) {
		struct lya_tc_root_crypto root = fixture_data[fixture].root;
		assert(crc32_le(0,&root,sizeof(root))==fixture_data[fixture].crc);
		code_phys=0x20000000ULL+fixture*524288;rules_phys=0x60000000ULL+fixture*4096;
		prepared();memset(original_page,0,4096);cmd_data=(void *)original_page;
		smc_set_cfc_info();assert(!memcmp(page,original_page,4096));
		assert(cfc_seqlock==(void *)__cfc_rules_start);
		assert(lya_tc_bootstrap_page_releasable(&state));
		assert(lya_tc_bootstrap_publish(&state,1)==-EXDEV && state.phase==LYA_TC_BOOT_PREPARED);
		assert(lya_tc_bootstrap_publish(&state,0)==0);
		assert(lya_tc_bootstrap_publish(&state,0)==-EBUSY);
		reply(&root,LYA_TC_CFC_ENABLED);assert(get_session_root_key()==0);cfc_is_enabled=false;smc_get_cfc_info();assert(cfc_is_enabled);
		consumed(0);assert(!memcmp(&state.root,g_session_root_key,sizeof(root)));
		free(g_session_root_key);g_session_root_key=NULL;++fixtures;
		for (unsigned int bit=0;bit<(4+48)*8;++bit) {
			published();reply(&root,LYA_TC_CFC_ENABLED);
			((unsigned char *)state.queue->in)[bit/8]^=1U<<(bit%8);
			memcpy(original_page,page,4096);assert(get_session_root_key()==-EFAULT);
			assert(g_session_root_key==NULL);consumed(-EBADMSG);++corruptions;
		}
		for (unsigned int flag=0;flag<3;++flag) {
			published();reply(&root,flag==0?LYA_TC_CFC_DISABLED:flag==1?0:0xffffffff);
			consumed(flag==0?-EACCES:-EPROTO);++flags;
		}
	}
	struct lya_tc_bootstrap_regions r=regions();
	for (unsigned int test=0;test<12;++test) {
		zero_state();struct lya_tc_bootstrap_regions bad=r;uint64_t phys=0x10000000;unsigned int size=4096;
		if(test==0) size=4095;
		if(test==1) phys=0;
		if(test==2) phys++;
		if(test==3) bad.rules_bytes=0;
		if(test==4) bad.rules_bytes=783;
		if(test==5) bad.code_bytes--;
		if(test==6) bad.code_phys++;
		if(test==7) bad.rules_phys++;
		if(test==8) bad.rules_phys=phys;
		if(test==9) bad.rules_phys=bad.code_phys;
		if(test==10) bad.code_phys=0xfffffffffff80000ULL;
		if(test==11) page[4095]=1;
		assert(lya_tc_bootstrap_prepare(&state,page,phys,size,&bad)<0);
		assert(state.phase==LYA_TC_BOOT_NEW && !state.queue);++invalid;
	}
	zero_state();assert(lya_tc_bootstrap_prepare(NULL,page,0x10000000,4096,&r)==-EINVAL);++invalid;
	assert(lya_tc_bootstrap_prepare(&state,page+1,0x10000000,4096,&r)==-EINVAL);++invalid;
	assert(lya_tc_bootstrap_prepare(&state,page,0x10000000,4096,NULL)==-EINVAL);++invalid;
	assert(lya_tc_bootstrap_publish(&state,0)==-EINVAL);++invalid;
	assert(lya_tc_bootstrap_consume(&state)==-EINVAL);++invalid;
	assert(!lya_tc_bootstrap_page_releasable(NULL));++invalid;
	prepared();assert(lya_tc_bootstrap_prepare(&state,page,0x10000000,4096,&r)==-EBUSY);++invalid;
	assert(lya_tc_bootstrap_consume(&state)==-EBUSY);++invalid;
	printf("TRUSTEDCORE_BOOTSTRAP_PASS fixtures=%u corruptions=%u flags=%u invalid=%u\n",fixtures,corruptions,flags,invalid);
	return 0;
}
