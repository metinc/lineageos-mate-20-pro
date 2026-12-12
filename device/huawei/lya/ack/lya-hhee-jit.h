/* SPDX-License-Identifier: GPL-2.0-only */
/* Mate20Pro firmware ABI used by Huawei's module loader and ARM64 BPF JIT.
 * Authorize finalized ROX code; never disable HHEE or relax its protections.
 */
#ifndef LYA_HHEE_JIT_H
#define LYA_HHEE_JIT_H

#ifdef CONFIG_HUAWEI_LYA_HHEE_JIT
#ifndef LYA_HHEE_JIT_HOST_TEST
#include <linux/arm-smccc.h>
#include <linux/errno.h>
#include <linux/init.h>
#include <linux/mm.h>
#include <linux/mutex.h>
#include <linux/of.h>
#include <linux/overflow.h>
#include <linux/printk.h>
#include <linux/vmalloc.h>
#endif

#define LYA_HHEE_LKM_UPDATE 0xc6001082UL
#define LYA_HHEE_HVC_TOKEN  0xc6001089UL

static DEFINE_MUTEX(lya_hhee_jit_lock);
static unsigned long lya_hhee_jit_token;
static bool lya_hhee_jit_token_ready;

/* Caller holds lya_hhee_jit_lock. Never consume a token after a failed query. */
static int lya_hhee_jit_get_token_locked(void)
{
	struct arm_smccc_res res;

	if (lya_hhee_jit_token_ready)
		return 0;
	/* Match Huawei's inline HVC call form, with the same x0-x7 ABI. */
	arm_smccc_1_1_hvc(LYA_HHEE_HVC_TOKEN, 0, 0, 0, 0, 0, 0, 0, &res);
	pr_info("LYA_HHEE_JIT token query status=%lx\n", res.a0);
	if ((long)res.a0 == SMCCC_RET_NOT_SUPPORTED)
		return -EOPNOTSUPP;
	/* Huawei's OASES caller requires successful a0 before consuming a1. */
	if (res.a0)
		return -EACCES;
	lya_hhee_jit_token = res.a1;
	lya_hhee_jit_token_ready = true;
	pr_info("LYA_HHEE_JIT token query completed\n");
	return 0;
}

/* Huawei's module_token_init obtains its token at this initcall level. */
static int __init lya_hhee_jit_init(void)
{
	int error;

	if (!of_machine_is_compatible("huawei,lya"))
		return -ENODEV;
	mutex_lock(&lya_hhee_jit_lock);
	error = lya_hhee_jit_get_token_locked();
	mutex_unlock(&lya_hhee_jit_lock);
	pr_info("LYA_HHEE_JIT init token result=%d\n", error);
	return error;
}
device_initcall(lya_hhee_jit_init);

static int lya_hhee_jit_authorize(const void *base, unsigned long size)
{
	unsigned long address = (unsigned long)base, end, rounded_end, start;
	struct arm_smccc_res res;
	int error = 0;

	if (!base || !size)
		return -EINVAL;
	if (check_add_overflow(address, size, &end) ||
	    check_add_overflow(end, PAGE_SIZE - 1, &rounded_end))
		return -EOVERFLOW;
	start = address & PAGE_MASK;
	end = rounded_end & PAGE_MASK;
	if (!is_vmalloc_addr((void *)start) ||
	    !is_vmalloc_addr((void *)(end - 1)))
		return -EINVAL;
	if (!of_machine_is_compatible("huawei,lya"))
		return -ENODEV;

	mutex_lock(&lya_hhee_jit_lock);
	error = lya_hhee_jit_get_token_locked();
	if (error)
		goto out;
	pr_info_ratelimited("LYA_HHEE_JIT request base=%px bytes=%lu\n",
			    (void *)start, end - start);
	arm_smccc_1_1_hvc(LYA_HHEE_LKM_UPDATE, start, end - start,
		      lya_hhee_jit_token, 0, 0, 0, 0, &res);
	if (res.a0) {
		pr_err_ratelimited("LYA_HHEE_JIT text authorization failed: %lx\n",
				   res.a0);
		error = -EACCES;
	} else {
		pr_info_ratelimited("LYA_HHEE_JIT authorized %lu pages\n",
				    (end - start) >> PAGE_SHIFT);
	}
out:
	mutex_unlock(&lya_hhee_jit_lock);
	return error;
}
#else
static inline int lya_hhee_jit_authorize(const void *base, unsigned long size)
{
	(void)base;
	(void)size;
	return 0;
}
#endif
#endif
