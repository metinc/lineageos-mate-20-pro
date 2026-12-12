// SPDX-License-Identifier: GPL-2.0-only
#include <linux/errno.h>
#include <linux/gfp.h>
#include <linux/mm.h>
#include <linux/string.h>
#include <asm/memory.h>
#include "lya-trustedcore-mailbox.h"

#define MB_TEXT __attribute__((section(".cfc.text")))

MB_TEXT int lya_tc_mailbox_native_init(struct lya_tc_mailbox_native *n)
{
	if (!n)
		return -EINVAL;
	if (n->initialized)
		return -EBUSY;
	mutex_init(&n->lock);
	n->initialized = true;
	return 0;
}
MB_TEXT int lya_tc_mailbox_native_prepare(struct lya_tc_mailbox_native *n,
		const struct lya_tc_bootstrap *boot)
{
	unsigned long memory = 0, descriptor = 0;
	int ret;

	BUILD_BUG_ON(PAGE_SIZE != 4096);
	if (!n || !n->initialized || !boot)
		return -EINVAL;
	mutex_lock(&n->lock);
	if (n->pool.phase != LYA_TC_MAILBOX_NEW || n->pool.memory) {
		ret = -EBUSY;
		goto out;
	}
	if (boot->phase != LYA_TC_BOOT_READY || !boot->cfc_enabled) {
		ret = -EACCES;
		goto out;
	}
	memory = __get_free_pages(GFP_KERNEL | __GFP_ZERO, 10);
	if (!memory) {
		ret = -ENOMEM;
		goto out;
	}
	descriptor = get_zeroed_page(GFP_KERNEL);
	if (!descriptor) {
		ret = -ENOMEM;
		goto free_unpublished;
	}
	ret = lya_tc_mailbox_prepare(&n->pool, boot, (void *)memory, virt_to_phys((void *)memory),
				     (void *)descriptor, virt_to_phys((void *)descriptor));
	if (!ret)
		goto out;
free_unpublished:
	if (descriptor)
		free_page(descriptor);
	free_pages(memory, 10);
out:
	mutex_unlock(&n->lock);
	return ret;
}
MB_TEXT int lya_tc_mailbox_native_discard(struct lya_tc_mailbox_native *n)
{
	int ret = 0;

	if (!n || !n->initialized)
		return -EINVAL;
	mutex_lock(&n->lock);
	if (!lya_tc_mailbox_releasable(&n->pool)) {
		ret = -EBUSY;
		goto out;
	}
	if (n->pool.descriptor) {
		memzero_explicit(n->pool.descriptor, PAGE_SIZE);
		free_page((unsigned long)n->pool.descriptor);
	}
	if (n->pool.memory) {
		memzero_explicit(n->pool.memory, LYA_TC_MAILBOX_BYTES);
		free_pages((unsigned long)n->pool.memory, 10);
	}
	memzero_explicit(&n->pool, sizeof(n->pool));
out:
	mutex_unlock(&n->lock);
	return ret;
}
