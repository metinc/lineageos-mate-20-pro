// SPDX-License-Identifier: GPL-2.0-only
/* Build an unpublished Huawei-format DSS table for a DMA-BUF scatterlist. */
#include <linux/err.h>
#include <linux/gfp.h>
#include <linux/mm.h>
#include <linux/scatterlist.h>
#include <linux/slab.h>
#include <linux/vmalloc.h>
#include <asm/cacheflush.h>
#include "lya-dss-lpae.h"

static int lya_dss_alloc_page(void *unused, struct lya_dss_table_page *p)
{
	struct page *page = alloc_page(GFP_KERNEL | GFP_DMA32 | __GFP_ZERO);

	if (!page)
		return -ENOMEM;
	p->cpu = page_address(page);
	if (!p->cpu) {
		__free_page(page);
		return -ENOMEM;
	}
	p->phys = page_to_phys(page);
	return 0;
}

static void lya_dss_free_page(void *unused, struct lya_dss_table_page *p)
{
	__free_page(virt_to_page(p->cpu));
}

static void lya_dss_clean_table(void *unused, const void *ptr, unsigned int bytes)
{
	dcache_clean_poc((unsigned long)ptr, (unsigned long)ptr + bytes);
}

struct lya_dss_table *lya_dss_table_create(void)
{
	struct lya_dss_table_ops ops = {
		.alloc = lya_dss_alloc_page,
		.free = lya_dss_free_page,
		.clean = lya_dss_clean_table,
	};
	struct lya_dss_table *table;
	int ret;

	table = kvzalloc(sizeof(*table), GFP_KERNEL);
	if (!table)
		return ERR_PTR(-ENOMEM);
	ret = lya_dss_table_init(table, &ops);
	if (ret) {
		kvfree(table);
		return ERR_PTR(ret);
	}
	return table;
}

/* Multiple retained DMA-BUF attachments may be mapped at distinct IOVAs in
 * one private table. The caller must retain each attachment and sg_table until
 * the address space can be retired. Any failed request poisons the whole
 * candidate; a partially assembled table must never be published.
 */
int lya_dss_table_map_sg(struct lya_dss_table *table, struct sg_table *sgt,
			 u64 iova, size_t bytes)
{
	struct scatterlist *sg;
	u64 mapped = 0;
	unsigned int i;
	int ret;

	if (!table || !table->root.cpu || table->failed || table->published)
		return -EINVAL;
	if (!sgt || !sgt->sgl || !bytes || (bytes & (LYA_DSS_PAGE_SIZE - 1)) ||
	    iova < 0x8000 || iova >= LYA_DSS_IOVA_LIMIT ||
	    bytes > LYA_DSS_IOVA_LIMIT - iova || (iova & (LYA_DSS_PAGE_SIZE - 1))) {
		ret = -EINVAL;
		goto fail;
	}
	for_each_sgtable_sg(sgt, sg, i) {
		u64 len = min_t(u64, sg->length, bytes - mapped);

		if (!len)
			break;
		if (!sg_page(sg) || (sg->offset & (LYA_DSS_PAGE_SIZE - 1)) ||
		    (len & (LYA_DSS_PAGE_SIZE - 1))) {
			ret = -EINVAL;
			goto fail;
		}
		ret = lya_dss_table_map(table, iova + mapped, sg_phys(sg), len);
		if (ret)
			goto fail;
		mapped += len;
		if (mapped == bytes)
			return 0;
	}
	ret = -ENOSPC;
fail:
	table->failed = true;
	return ret;
}

struct lya_dss_table *lya_dss_table_from_sg(struct sg_table *sgt, u64 iova,
					    size_t bytes)
{
	struct lya_dss_table *table = lya_dss_table_create();
	int ret;

	if (IS_ERR(table))
		return table;
	ret = lya_dss_table_map_sg(table, sgt, iova, bytes);
	if (ret) {
		lya_dss_table_discard(table);
		kvfree(table);
		return ERR_PTR(ret);
	}
	return table;
}

/* No destruction is permitted after a table is made visible to the DSS until
 * a future implementation proves that DMA has stopped and invalidates TLBs.
 */
int lya_dss_table_free_unpublished(struct lya_dss_table *table)
{
	int ret = lya_dss_table_discard(table);

	if (!ret)
		kvfree(table);
	return ret;
}
