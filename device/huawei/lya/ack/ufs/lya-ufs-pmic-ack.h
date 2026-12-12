/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_UFS_PMIC_ACK_H
#define LYA_UFS_PMIC_ACK_H
#include <linux/regmap.h>
struct spmi_device;
/* Borrow the named map of the already-bound active SID9 joint provider.
 * Caller must pin/link the supplier before lookup and for the map lifetime.
 * This performs no I/O, registration or write enable. VCC must be controlled
 * through its exclusive regulator handle, not raw regmap writes to 0x24.
 */
struct regmap *lya_ufs_pmic_map(struct spmi_device *sdev);
#endif
