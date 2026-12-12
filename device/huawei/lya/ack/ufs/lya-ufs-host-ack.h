/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_UFS_HOST_ACK_H
#define LYA_UFS_HOST_ACK_H
#include <ufs/ufshcd.h>
#include "lya-ufs-soc-ack.h"

enum lya_ufs_host_phase {
	LYA_UFS_HOST_COLD,
	LYA_UFS_HOST_SOC_READY,
	LYA_UFS_HOST_HCE_PRE,
	LYA_UFS_HOST_HCE_READY,
	LYA_UFS_HOST_FAILED,
};

/* Variant owns mappings, inherited powered resources, supply and lifecycle
 * exclusion before init. No platform driver or resource acquisition here.
 * Init refuses an active inherited HCI; it does not silently reset its DMA.
 * One initial boot only: EH/reset/resume require a separate recovery design.
 */
struct lya_ufs_host_ack {
	struct ufs_hba *hba;
	struct lya_ufs_soc_ack *soc;
	enum lya_ufs_host_phase phase;
};
int lya_ufs_host_ack_init(struct lya_ufs_host_ack *host);
int lya_ufs_host_ack_hce_notify(struct lya_ufs_host_ack *host,
			       enum ufs_notify_change_status status);
#endif
