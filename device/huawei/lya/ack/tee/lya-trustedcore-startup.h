/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_TRUSTEDCORE_STARTUP_H
#define LYA_TRUSTEDCORE_STARTUP_H

#include <linux/mutex.h>
#include "lya-trustedcore-bootstrap.h"
#include "lya-trustedcore-smc.h"

struct lya_tc_startup_layout {
	struct lya_tc_bootstrap_regions physical;
	const void *code, *rules;
	unsigned long audit_begin, audit_end;
};
struct lya_tc_startup_ops {
	void *context;
	int (*describe)(void *, struct lya_tc_startup_layout *);
	int (*ready)(void *);
	void *(*alloc_page)(void *, u64 *physical);
	void (*free_page)(void *, void *);
	int (*clean)(void *, const void *, unsigned int);
	int (*invalidate)(void *, void *, unsigned int);
	/* Called only after response validation and wiping/cleaning its shared
	 * copies. A successful completion publishes the CFC bootstrap binding.
	 */
	int (*complete)(void *, const struct lya_tc_bootstrap *);
	struct lya_tc_smc_io smc;
};
struct lya_tc_startup {
	struct lya_tc_bootstrap boot;
	struct lya_tc_smc_state smc;
	u64 wire_status;
};
/* CPU0, serialized, zero-initialized, boot-lifetime object. No logging or
 * userspace access to boot.root or queue contents. Releasing memory is allowed
 * only on pre-publication errors; all later failures pin the page until reboot.
 */
int lya_tc_startup_run(struct lya_tc_startup *, const struct lya_tc_startup_ops *,
		       unsigned int budget);

struct lya_tc_startup_native {
	struct mutex lock;
	struct lya_tc_startup state;
	bool initialized;
};
/* No automatic activation. Current images with empty real marker/rules areas
 * fail before allocation, cache maintenance or SMC. The object must outlive
 * firmware registration and must never be stack-allocated for a real attempt.
 */
int lya_tc_startup_native_init(struct lya_tc_startup_native *);
int lya_tc_startup_native_run(struct lya_tc_startup_native *, unsigned int budget);

#endif
