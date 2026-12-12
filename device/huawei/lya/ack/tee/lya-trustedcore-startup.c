// SPDX-License-Identifier: GPL-2.0-only
#include <linux/errno.h>
#include <linux/string.h>
#include "lya-trustedcore-startup.h"

#define STARTUP_TEXT __attribute__((section(".cfc.text")))

static STARTUP_TEXT bool lya_tc_startup_layout_valid(const struct lya_tc_startup_layout *l)
{
	u64 code = (unsigned long)l->code, rules = (unsigned long)l->rules;
	u64 ce, re;

	if (!code || !rules || (code & (LYA_TC_CFC_CODE_BYTES - 1)) || (rules & 4095) ||
	    l->physical.code_bytes != LYA_TC_CFC_CODE_BYTES ||
	    l->physical.rules_bytes != LYA_TC_CFC_RULE_BYTES ||
	    code > ~0ULL - LYA_TC_CFC_CODE_BYTES || rules > ~0ULL - LYA_TC_CFC_RULE_BYTES)
		return false;
	ce = code + LYA_TC_CFC_CODE_BYTES;
	re = rules + LYA_TC_CFC_RULE_BYTES;
	return l->audit_begin >= code && l->audit_end <= ce && l->audit_end > l->audit_begin &&
		!(code < re && rules < ce);
}

STARTUP_TEXT int lya_tc_startup_run(struct lya_tc_startup *s,
		const struct lya_tc_startup_ops *io, unsigned int budget)
{
	struct lya_tc_startup_layout layout = { 0 };
	void *page;
	u64 physical = 0;
	int ret, clean_ret;

	if (!s || !io || !budget || !io->describe || !io->ready || !io->alloc_page ||
	    !io->free_page || !io->clean || !io->invalidate || !io->complete || !io->smc.enter)
		return -EINVAL;
	if (s->smc.poisoned || s->boot.phase == LYA_TC_BOOT_POISONED)
		return -EIO;
	if (s->boot.phase == LYA_TC_BOOT_READY)
		return -EALREADY;
	if (s->boot.phase != LYA_TC_BOOT_NEW || s->boot.queue)
		return -EBUSY;
	ret = io->describe(io->context, &layout);
	if (ret)
		return ret;
	if (!lya_tc_startup_layout_valid(&layout))
		return -ENODATA;
	ret = io->ready(io->context);
	if (ret)
		return ret;
	page = io->alloc_page(io->context, &physical);
	if (!page)
		return -ENOMEM;
	ret = lya_tc_bootstrap_prepare(&s->boot, page, physical,
			LYA_TC_QUEUE_ALLOCATION_SIZE, &layout.physical);
	if (ret)
		goto unpublished;
	ret = io->clean(io->context, layout.code, LYA_TC_CFC_CODE_BYTES);
	if (ret)
		goto unpublished;
	ret = io->clean(io->context, layout.rules, LYA_TC_CFC_RULE_BYTES);
	if (ret)
		goto unpublished;
	ret = io->clean(io->context, page, LYA_TC_QUEUE_ALLOCATION_SIZE);
	if (ret)
		goto unpublished;
	ret = lya_tc_bootstrap_publish(&s->boot, 0);
	if (ret)
		goto unpublished;
	/* From here onward firmware may retain or access the physical page.
	 * Even a failed entry does not prove that it is safe to reclaim it.
	 */
	ret = lya_tc_smc_config_call(&io->smc, &s->smc, physical, budget, &s->wire_status);
	if (ret)
		goto retained;
	ret = io->invalidate(io->context, page, LYA_TC_QUEUE_ALLOCATION_SIZE);
	if (ret)
		goto retained;
	ret = lya_tc_bootstrap_consume(&s->boot);
	/* consume wipes both shared arrays on success AND validation failure.
	 * Publish those wipes before any runtime client can use this queue.
	 */
	clean_ret = io->clean(io->context, page, LYA_TC_QUEUE_ALLOCATION_SIZE);
	if (!ret)
		ret = clean_ret;
	if (ret)
		goto retained;
	ret = io->complete(io->context, &s->boot);
	if (ret)
		goto retained;
	return 0;
unpublished:
	memzero_explicit(page, LYA_TC_QUEUE_ALLOCATION_SIZE);
	io->free_page(io->context, page);
	memzero_explicit(&s->boot, sizeof(s->boot));
	return ret;
retained:
	/* Never touch an uncertain live shared page. The private root copy is
	 * ours to erase even if the response arrived before a later failure.
	 */
	memzero_explicit(&s->boot.root, sizeof(s->boot.root));
	s->boot.cfc_enabled = false;
	s->boot.phase = LYA_TC_BOOT_POISONED;
	s->smc.poisoned = true;
	return ret;
}
