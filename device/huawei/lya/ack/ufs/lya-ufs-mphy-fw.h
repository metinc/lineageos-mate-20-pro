/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_UFS_MPHY_FW_H
#define LYA_UFS_MPHY_FW_H

/* Callback contract and the unintegrated ACK adapter are described in README.md. */
struct lya_mphy_fw_ops {
	int (*wait_sram_ready)(void *ctx);
	int (*begin_transfer)(void *ctx);
	int (*write_word)(void *ctx, unsigned int address, unsigned int value);
	int (*end_transfer)(void *ctx);
	int (*mark_loaded)(void *ctx);
};
int lya_mphy_load_fw(const struct lya_mphy_fw_ops *ops, void *ctx,
		     const unsigned short *words, unsigned int count);
#endif
