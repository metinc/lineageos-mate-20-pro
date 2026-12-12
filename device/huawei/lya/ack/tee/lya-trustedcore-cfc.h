/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_TRUSTEDCORE_CFC_H
#define LYA_TRUSTEDCORE_CFC_H

#include <linux/types.h>

struct lya_tc_bootstrap;

struct lya_tc_cfc_guard {
	unsigned long irq_flags;
	bool held;
};

/* A zero-initialized guard is held only across the tiny CFC marker sequence.
 * Never allocate, schedule, copy userspace memory or invoke TEE while held.
 * The future TrustedCore caller must additionally implement the firmware
 * seqlock/retry and authenticated session protocol from the original driver.
 */
int lya_tc_cfc_ready(void);
int lya_tc_cfc_startup_ready(void);
/* Bind only a validated boot-lifetime response, after shared-copy cleanup. */
int lya_tc_cfc_bind_bootstrap(const struct lya_tc_bootstrap *);
int lya_tc_cfc_begin(struct lya_tc_cfc_guard *guard, u64 begin, u64 end);
int lya_tc_cfc_end(struct lya_tc_cfc_guard *guard);
/* Record one protected client marker in process context. The sequence retry
 * is serialized and only the callback runs inside the trace window.
 */
int lya_tc_cfc_record(void (*marker)(u32, u32), u32 value);

#endif
