/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_UFS_VCC_ACK_H
#define LYA_UFS_VCC_ACK_H
#include "lya-ufs-reset.h"
struct regulator;
/* Must be an exclusively acquired, already enabled LDO15 consumer. The
 * pinned regulator core enforces exclusivity in regulator_hardware_enable().
 * The caller holds the UFS lifecycle mutex and has stopped HCI/link/DMA.
 */
int lya_ufs_vcc_ack_cycle(struct regulator *vcc,
		const struct lya_ufs_vcc_policy *policy, struct lya_ufs_vcc_result *result);
#endif
