/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_UFS_RESET_H
#define LYA_UFS_RESET_H
#include "lya-ufs-sequence.h"

struct lya_ufs_vcc_policy {
	unsigned int manufacturer;
	unsigned int init_retries;
	unsigned int reset_retries;
	unsigned int reset_retry_max;
	int powerdown;
};
struct lya_ufs_vcc_result {
	int attempted;
	int completed;
	int restore_error;
	int hold_error;
	int restore_attempted;
};
int lya_ufs_vcc_cycle(const struct lya_ufs_io *io, void *ctx,
		     const struct lya_ufs_vcc_policy *policy,
		     struct lya_ufs_vcc_result *result);
int lya_ufs_device_reset(const struct lya_ufs_io *io, void *ctx);
#endif
