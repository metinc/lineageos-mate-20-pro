/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_UFS_LINK_ACK_H
#define LYA_UFS_LINK_ACK_H
#include "lya-ufs-soc-ack.h"
#include "lya-ufs-mphy-setup.h"
struct ufs_hba;
struct lya_ufs_link_ack {
	struct ufs_hba *hba;
	struct lya_ufs_soc_ack *soc;
	const unsigned short *firmware;
	unsigned int firmware_words;
	struct lya_mphy_setup_options phy_options;
	unsigned int tx_equalizer;
	bool broken_clk_gate_bypass;
	bool auto_h8;
	bool gear4_refclk;
};
/* Caller owns the common lifecycle lock and powered resources in every stage.
 * Failed stages latch soc->faulted; full variant recovery is still required.
 */
int lya_ufs_link_ack_pre(struct lya_ufs_link_ack *link);
int lya_ufs_link_ack_post(struct lya_ufs_link_ack *link);
int lya_ufs_link_ack_refclk(struct lya_ufs_link_ack *link);
int lya_ufs_link_ack_hs_pre(struct lya_ufs_link_ack *link);
#endif
