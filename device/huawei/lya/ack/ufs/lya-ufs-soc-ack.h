/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_UFS_SOC_ACK_H
#define LYA_UFS_SOC_ACK_H
#include <linux/io.h>
#include <linux/clk.h>
#include <linux/mutex.h>
#include <linux/regmap.h>
#include "lya-ufs-reset.h"

/* Variant-owned resources: callers must reserve clocks, PMIC supply and UFS
 * SYSCTRL, keep them powered, and exclude suspend/EH/shared-register writers.
 * The lifecycle mutex serializes this context; it does not acquire resources.
 */
struct lya_ufs_soc_ack {
	struct regulator *vcc;
	void __iomem *sys;
	struct clk *subsystem_clock;
	struct regmap *pmic;
	struct mutex *lifecycle_lock;
	struct lya_ufs_vcc_policy vcc_policy;
	struct lya_ufs_vcc_result vcc_result;
	bool faulted;
	bool subsystem_clock_held;
};
int lya_ufs_soc_ack_init(struct lya_ufs_soc_ack *soc);
int lya_ufs_soc_ack_device_reset(struct lya_ufs_soc_ack *soc);
/* Caller must first stop the HCI/link/DMA and exclude all other operations. */
int lya_ufs_soc_ack_clocks_release(struct lya_ufs_soc_ack *soc);
#endif
