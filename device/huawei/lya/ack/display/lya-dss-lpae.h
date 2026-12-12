/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_DSS_LPAE_H
#define LYA_DSS_LPAE_H
#include <linux/errno.h>
#include <linux/string.h>
#include <linux/types.h>

/* Private three-level Huawei LPAE tables. The caller supplies table pages
 * and cache cleaning, and owns the mapped memory and hardware lifetime.
 */
#define LYA_DSS_PAGE_SIZE 4096U
#define LYA_DSS_ENTRIES 512U
#define LYA_DSS_ROOT_ENTRIES 4U
#define LYA_DSS_PHYS_LIMIT (1ULL << 40)
#define LYA_DSS_IOVA_LIMIT (1ULL << 32)
#define LYA_DSS_TABLE_FLAGS ((1ULL << 63) | 3ULL)
#define LYA_LPAE_PAGE_BASE ((3ULL << 8) | (1ULL << 10) | (1ULL << 5) | 3ULL)
#define LYA_LPAE_PAGE_XN ((1ULL << 54) | (1ULL << 53))
#define LYA_LPAE_PAGE_USER_NG ((1ULL << 6) | (1ULL << 11))
#define LYA_LPAE_PAGE_RO (1ULL << 7)
#define LYA_LPAE_PAGE_ATTR_MASK (7ULL << 2)
#define LYA_DSS_PAGE_FLAGS (LYA_LPAE_PAGE_BASE | LYA_LPAE_PAGE_XN)

struct lya_dss_table_page {
	u64 *cpu;
	u64 phys;
};
struct lya_dss_table_ops {
	void *context;
	int (*alloc)(void *context, struct lya_dss_table_page *page);
	void (*free)(void *context, struct lya_dss_table_page *page);
	void (*clean)(void *context, const void *start, unsigned int bytes);
};
struct lya_dss_table {
	struct lya_dss_table_ops ops;
	struct lya_dss_table_page root;
	struct lya_dss_table_page middle[LYA_DSS_ROOT_ENTRIES];
	struct lya_dss_table_page leaf[LYA_DSS_ROOT_ENTRIES][LYA_DSS_ENTRIES];
	bool failed;
	bool published;
};

#ifdef __KERNEL__
struct sg_table;
struct lya_dss_table *lya_dss_table_create(void);
int lya_dss_table_map_sg(struct lya_dss_table *table, struct sg_table *sgt,
			 u64 iova, size_t bytes);
struct lya_dss_table *lya_dss_table_from_sg(struct sg_table *sgt, u64 iova, size_t bytes);
int lya_dss_table_free_unpublished(struct lya_dss_table *table);
#endif

static inline int lya_dss_table_page_alloc(struct lya_dss_table *t,
					   struct lya_dss_table_page *p)
{
	int ret = t->ops.alloc(t->ops.context, p);

	if (ret)
		return ret;
	if (!p->cpu || !p->phys || (p->phys & (LYA_DSS_PAGE_SIZE - 1)) ||
	    p->phys >= LYA_DSS_PHYS_LIMIT) {
		t->ops.free(t->ops.context, p);
		memset(p, 0, sizeof(*p));
		return -ERANGE;
	}
	memset(p->cpu, 0, LYA_DSS_PAGE_SIZE);
	t->ops.clean(t->ops.context, p->cpu, LYA_DSS_PAGE_SIZE);
	return 0;
}

static inline int lya_dss_table_init(struct lya_dss_table *t,
				     const struct lya_dss_table_ops *ops)
{
	int ret;

	if (!t || !ops || !ops->alloc || !ops->free || !ops->clean)
		return -EINVAL;
	memset(t, 0, sizeof(*t));
	t->ops = *ops;
	ret = lya_dss_table_page_alloc(t, &t->root);
	if (ret)
		t->failed = true;
	return ret;
}

static inline int lya_lpae_table_map(struct lya_dss_table *t, u64 iova,
				    u64 phys, u64 size, u64 flags)
{
	const u64 optional_flags = LYA_LPAE_PAGE_XN | LYA_LPAE_PAGE_USER_NG |
				   LYA_LPAE_PAGE_RO | LYA_LPAE_PAGE_ATTR_MASK;
	u64 end, addr;
	int ret = 0;

	if (!t || !t->root.cpu || t->failed || t->published)
		return -EINVAL;
	if ((flags & ~optional_flags) != LYA_LPAE_PAGE_BASE)
		return -EINVAL;
	if (!size || ((iova | phys | size) & (LYA_DSS_PAGE_SIZE - 1)) ||
	    iova < 0x8000 || iova >= LYA_DSS_IOVA_LIMIT ||
	    size > LYA_DSS_IOVA_LIMIT - iova || phys >= LYA_DSS_PHYS_LIMIT ||
	    size > LYA_DSS_PHYS_LIMIT - phys)
		return -ERANGE;
	end = iova + size;
	for (addr = iova; addr < end; addr += LYA_DSS_PAGE_SIZE, phys += LYA_DSS_PAGE_SIZE) {
		unsigned int gi = (addr >> 30) & 3, mi = (addr >> 21) & 511;
		unsigned int pi = (addr >> 12) & 511;
		struct lya_dss_table_page *mid = &t->middle[gi];
		struct lya_dss_table_page *leaf = &t->leaf[gi][mi];

		if (!mid->cpu) {
			ret = lya_dss_table_page_alloc(t, mid);
			if (ret) goto fail;
			t->root.cpu[gi] = mid->phys | LYA_DSS_TABLE_FLAGS;
			t->ops.clean(t->ops.context, &t->root.cpu[gi], sizeof(u64));
		}
		if (!leaf->cpu) {
			ret = lya_dss_table_page_alloc(t, leaf);
			if (ret) goto fail;
			mid->cpu[mi] = leaf->phys | LYA_DSS_TABLE_FLAGS;
			t->ops.clean(t->ops.context, &mid->cpu[mi], sizeof(u64));
		}
		if (leaf->cpu[pi]) {
			ret = -EEXIST;
			goto fail;
		}
		leaf->cpu[pi] = phys | flags;
		t->ops.clean(t->ops.context, &leaf->cpu[pi], sizeof(u64));
	}
	return 0;
fail:
	/* Never publish a partially built table. The caller can discard it. */
	t->failed = true;
	return ret;
}

static inline int lya_dss_table_map(struct lya_dss_table *t, u64 iova,
				    u64 phys, u64 size)
{
	return lya_lpae_table_map(t, iova, phys, size, LYA_DSS_PAGE_FLAGS);
}

static inline int lya_dss_table_discard(struct lya_dss_table *t)
{
	unsigned int i, j;

	if (!t || t->published || !t->ops.free)
		return -EINVAL;
	for (i = 0; i < LYA_DSS_ROOT_ENTRIES; i++) {
		for (j = 0; j < LYA_DSS_ENTRIES; j++)
			if (t->leaf[i][j].cpu)
				t->ops.free(t->ops.context, &t->leaf[i][j]);
		if (t->middle[i].cpu)
			t->ops.free(t->ops.context, &t->middle[i]);
	}
	if (t->root.cpu)
		t->ops.free(t->ops.context, &t->root);
	memset(t, 0, sizeof(*t));
	return 0;
}
#endif
