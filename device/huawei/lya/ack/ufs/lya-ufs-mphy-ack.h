/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_UFS_MPHY_ACK_H
#define LYA_UFS_MPHY_ACK_H
#include <linux/io.h>
#include <linux/mutex.h>
struct ufs_hba;
struct lya_mphy_setup_options;
/* Caller owns the variant lifecycle lock, powered mappings and verified words.
 * Pre-link init only; callers must exclude error recovery and other CR-port
 * users for the whole call. This does not register a driver or acquire resources.
 */
int lya_mphy_ack_upload(struct ufs_hba *hba, void __iomem *sys,
			struct mutex *lifecycle_lock,
			const unsigned short *words, unsigned int count);
int lya_mphy_ack_setup(struct ufs_hba *hba, void __iomem *sys,
                       struct mutex *lifecycle_lock,
                       const unsigned short *words, unsigned int count,
                       const struct lya_mphy_setup_options *options);
#endif
