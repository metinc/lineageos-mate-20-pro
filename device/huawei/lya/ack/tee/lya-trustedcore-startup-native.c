// SPDX-License-Identifier: GPL-2.0-only
#include <linux/errno.h>
#include <linux/gfp.h>
#include <linux/mm.h>
#include <linux/string.h>
#include <asm/cacheflush.h>
#include <asm/memory.h>
#include "lya-trustedcore-startup.h"
#include "lya-trustedcore-cfc.h"
#include "lya-trustedcore-cpu0.h"

#define STARTUP_TEXT __attribute__((section(".cfc.text")))
static DEFINE_MUTEX(lya_tc_startup_global_lock);
static struct lya_tc_startup_native *lya_tc_startup_published_owner;

extern char __cfc_area_start[], __cfc_area_stop[], __cfc_rules_start[], __cfc_rules_stop[];
extern char __cfc_audit_start[], __cfc_audit_stop[];

static STARTUP_TEXT int lya_tc_startup_describe(void *context, struct lya_tc_startup_layout *l)
{
	(void)context;
	if ((unsigned long)__cfc_audit_stop <= (unsigned long)__cfc_audit_start ||
	    (unsigned long)__cfc_rules_stop - (unsigned long)__cfc_rules_start != LYA_TC_CFC_RULE_BYTES)
		return -ENODATA;
	*l = (struct lya_tc_startup_layout) {
		.code = __cfc_area_start, .rules = __cfc_rules_start,
		.audit_begin = (unsigned long)__cfc_audit_start, .audit_end = (unsigned long)__cfc_audit_stop,
		.physical = {
			.code_phys = __pa_symbol(__cfc_area_start),
			.code_bytes = (unsigned long)__cfc_area_stop - (unsigned long)__cfc_area_start,
			.rules_phys = __pa_symbol(__cfc_rules_start),
			.rules_bytes = (unsigned long)__cfc_rules_stop - (unsigned long)__cfc_rules_start,
		},
	};
	return 0;
}
static STARTUP_TEXT int lya_tc_startup_ready(void *context)
{
	(void)context;
	return lya_tc_cfc_startup_ready();
}
static STARTUP_TEXT void *lya_tc_startup_alloc(void *context, u64 *physical)
{
	void *page;

	(void)context;
	BUILD_BUG_ON(PAGE_SIZE != LYA_TC_QUEUE_ALLOCATION_SIZE);
	page = (void *)__get_free_page(GFP_KERNEL | __GFP_ZERO);
	if (page)
		*physical = virt_to_phys(page);
	return page;
}
static STARTUP_TEXT void lya_tc_startup_free(void *context, void *page)
{
	(void)context;
	free_page((unsigned long)page);
}
static STARTUP_TEXT int lya_tc_startup_clean(void *context, const void *p, unsigned int bytes)
{
	(void)context;
	dcache_clean_poc((unsigned long)p, (unsigned long)p + bytes);
	return 0;
}
static STARTUP_TEXT int lya_tc_startup_invalidate(void *context, void *p, unsigned int bytes)
{
	(void)context;
	dcache_inval_poc((unsigned long)p, (unsigned long)p + bytes);
	return 0;
}
static STARTUP_TEXT int lya_tc_startup_complete(void *context, const struct lya_tc_bootstrap *b)
{
	(void)context;
	return lya_tc_cfc_bind_bootstrap(b);
}
struct lya_tc_startup_work { struct lya_tc_startup_native *owner;unsigned int budget; };
static STARTUP_TEXT long lya_tc_startup_worker(void *argument)
{
	struct lya_tc_startup_work *w = argument;
	struct lya_tc_startup_ops io = {
		.describe = lya_tc_startup_describe, .ready = lya_tc_startup_ready,
		.alloc_page = lya_tc_startup_alloc, .free_page = lya_tc_startup_free,
		.clean = lya_tc_startup_clean, .invalidate = lya_tc_startup_invalidate,
		.complete = lya_tc_startup_complete,
	};

	lya_tc_smc_native_init(&io.smc);
	return lya_tc_startup_run(&w->owner->state, &io, w->budget);
}
STARTUP_TEXT int lya_tc_startup_native_init(struct lya_tc_startup_native *s)
{
	if (!s)
		return -EINVAL;
	if (s->initialized)
		return -EBUSY;
	mutex_init(&s->lock);
	WRITE_ONCE(s->initialized, true);
	return 0;
}
STARTUP_TEXT int lya_tc_startup_native_run(struct lya_tc_startup_native *s, unsigned int budget)
{
	struct lya_tc_startup_work work = { s, budget };
	long ret;

	if (!s || !READ_ONCE(s->initialized) || !budget)
		return -EINVAL;
	mutex_lock(&lya_tc_startup_global_lock);
	if (lya_tc_startup_published_owner && lya_tc_startup_published_owner != s) {
		mutex_unlock(&lya_tc_startup_global_lock);
		return -EBUSY;
	}
	mutex_lock(&s->lock);
	ret = lya_tc_run_on_cpu0(lya_tc_startup_worker, &work);
	if (s->state.boot.phase == LYA_TC_BOOT_PUBLISHED || s->state.boot.phase == LYA_TC_BOOT_READY ||
	    s->state.boot.phase == LYA_TC_BOOT_POISONED)
		lya_tc_startup_published_owner = s;
	mutex_unlock(&s->lock);
	mutex_unlock(&lya_tc_startup_global_lock);
	return ret;
}
