#include <assert.h>
#include <stdint.h>
#include <stdlib.h>
#include "lya-hisp200-memory.h"

struct mock { unsigned int allocs, frees, cleans, fail_at; };
static int alloc_table(void *arg, struct lya_dss_table_page *p)
{
	struct mock *m = arg;
	if (m->fail_at && m->allocs + 1 == m->fail_at)
		return -ENOMEM;
	p->cpu = calloc(1, LYA_DSS_PAGE_SIZE);
	if (!p->cpu) return -ENOMEM;
	p->phys = 0x100000 + (u64)++m->allocs * LYA_DSS_PAGE_SIZE;
	return 0;
}
static void free_table(void *arg, struct lya_dss_table_page *p)
{
	struct mock *m = arg;
	free(p->cpu);
	m->frees++;
}
static void clean(void *arg, const void *p, unsigned int bytes)
{
	struct mock *m = arg;
	assert(p && (bytes == 8 || bytes == LYA_DSS_PAGE_SIZE));
	m->cleans++;
}

static u64 lookup(const struct lya_dss_table *t, u64 da)
{
	const struct lya_dss_table_page *leaf = &t->leaf[da >> 30][(da >> 21) & 511];

	return leaf->cpu ? leaf->cpu[(da >> 12) & 511] : 0;
}

static void test_isp(struct lya_dss_table *t, const struct lya_dss_table_ops *ops)
{
	const u64 text_pa = 0x81000000, data_pa = 0x82000000, remap_pa = 0x83000000;

	assert(HISP200_RO_EXEC == 0x0000000000000ff3ULL);
	assert(HISP200_RW_CACHE == 0x0060000000000f73ULL);
	assert(HISP200_RW_NC == 0x0060000000000f77ULL);
	assert(!lya_dss_table_init(t, ops));
	assert(lya_lpae_table_map(t, HISP200_TEXT_DA, text_pa, HISP200_TEXT_BYTES,
				 HISP200_RO_EXEC | (1ULL << 12)) == -EINVAL);
	assert(!lookup(t, HISP200_TEXT_DA));
	assert(!lya_lpae_table_map(t, HISP200_TEXT_DA, text_pa, HISP200_TEXT_BYTES,
				  HISP200_RO_EXEC));
	assert(!lya_lpae_table_map(t, HISP200_DATA_DA, data_pa, HISP200_DATA_BYTES,
				  HISP200_RW_CACHE));
	assert(!lya_lpae_table_map(t, HISP200_BOOTWARE_DA, remap_pa, HISP200_BOOTWARE_BYTES,
				  HISP200_RO_EXEC));
	assert(!lya_lpae_table_map(t, HISP200_SHARED_DA, remap_pa + HISP200_BOOTWARE_BYTES,
				  LYA_DSS_PAGE_SIZE, HISP200_RW_NC));
	assert(lookup(t, HISP200_TEXT_DA) == (text_pa | HISP200_RO_EXEC));
	assert(lookup(t, HISP200_DATA_DA - LYA_DSS_PAGE_SIZE) ==
	       ((text_pa + HISP200_TEXT_BYTES - LYA_DSS_PAGE_SIZE) | HISP200_RO_EXEC));
	assert(lookup(t, HISP200_DATA_DA) == (data_pa | HISP200_RW_CACHE));
	assert(!lookup(t, HISP200_DATA_DA + HISP200_DATA_BYTES));
	assert(lookup(t, HISP200_BOOTWARE_DA) == (remap_pa | HISP200_RO_EXEC));
	assert(!lookup(t, HISP200_BOOTWARE_DA + HISP200_BOOTWARE_BYTES));
	assert(lookup(t, HISP200_SHARED_DA) ==
	       ((remap_pa + HISP200_BOOTWARE_BYTES) | HISP200_RW_NC));
	assert(!lya_dss_table_discard(t));
}

int main(void)
{
	struct mock m = {0};
	struct lya_dss_table *t = calloc(1, sizeof(*t));
	struct lya_dss_table_ops ops = { &m, alloc_table, free_table, clean };
	/* Huawei EMUI 9 prot=0: NS, inner-shareable, AF, PXN, UXN and index 0. */
	assert(LYA_DSS_PAGE_FLAGS == 0x0060000000000723ULL);
	assert(LYA_DSS_TABLE_FLAGS == 0x8000000000000003ULL);
	assert(t && !lya_dss_table_init(t, &ops));
	assert(lya_dss_table_map(t, 0x1000, 0x2000, 4096) == -ERANGE);
	assert(lya_dss_table_map(t, 0x8000, 0x2001, 4096) == -ERANGE);
	assert(lya_dss_table_map(t, 0xfffff000ULL, 0x2000, 8192) == -ERANGE);
	assert(lya_dss_table_map(t, 0x8000, (1ULL << 40) - 4096, 8192) == -ERANGE);
	/* Cross the 1 GiB root boundary and the 2 MiB leaf boundary. */
	assert(!lya_dss_table_map(t, 0x3ffff000, 0x100000000ULL, 8192));
	assert(t->root.cpu[0] == (t->middle[0].phys | LYA_DSS_TABLE_FLAGS));
	assert(t->root.cpu[1] == (t->middle[1].phys | LYA_DSS_TABLE_FLAGS));
	assert(t->leaf[0][511].cpu[511] == (0x100000000ULL | LYA_DSS_PAGE_FLAGS));
	assert(t->leaf[1][0].cpu[0] == (0x100001000ULL | LYA_DSS_PAGE_FLAGS));
	assert(lya_dss_table_map(t, 0x3ffff000, 0x300000, 4096) == -EEXIST);
	assert(t->failed && lya_dss_table_map(t, 0x8000, 0x300000, 4096) == -EINVAL);
	assert(!lya_dss_table_discard(t) && m.frees == m.allocs);
	/* Failure part-way through a mapping forbids publication and frees pages. */
	m = (struct mock){ .fail_at = 3 };
	assert(!lya_dss_table_init(t, &ops));
	assert(lya_dss_table_map(t, 0x8000, 0x300000, 4096) == -ENOMEM);
	assert(t->failed && !lya_dss_table_discard(t) && m.frees == m.allocs);
	m = (struct mock){0};
	assert(!lya_dss_table_init(t, &ops));
	t->published = true;
	assert(lya_dss_table_discard(t) == -EINVAL);
	assert(lya_dss_table_map(t, 0x8000, 0x300000, 4096) == -EINVAL);
	t->published = false;
	assert(!lya_dss_table_discard(t) && m.frees == m.allocs);
	test_isp(t, &ops);
	assert(m.frees == m.allocs);
	free(t);
	return 0;
}
