/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_UFS_MPHY_DME_H
#define LYA_UFS_MPHY_DME_H
/* The caller must serialize the complete five-command operation against other
 * UIC users. set() receives a raw MIB attribute, selector zero, and a byte value.
 * A positive UIC result is normalized to -EREMOTEIO; negative errors propagate.
 */
struct lya_mphy_dme_ops {
	int (*set)(void *ctx, unsigned int attribute, unsigned int value);
	int (*get)(void *ctx, unsigned int attribute, unsigned int *value);
};
int lya_mphy_dme_write_word(const struct lya_mphy_dme_ops *ops, void *ctx,
			    unsigned int address, unsigned int value);
int lya_mphy_dme_read_word(const struct lya_mphy_dme_ops *ops, void *ctx,
                           unsigned int address, unsigned int *value);
#endif
