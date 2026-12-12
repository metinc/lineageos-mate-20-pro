/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_UFS_MPHY_SETUP_H
#define LYA_UFS_MPHY_SETUP_H
struct lya_mphy_setup_options {
	unsigned int rx_cannot_disable;
	unsigned int rx_vco_vref;
	unsigned int rhold;
};
struct lya_mphy_setup_ops {
	int (*set)(void *ctx, unsigned int attr, unsigned int selector, unsigned int value);
	int (*get)(void *ctx, unsigned int attr, unsigned int selector, unsigned int *value);
	int (*cr_write)(void *ctx, unsigned int address, unsigned int value);
	int (*cr_read)(void *ctx, unsigned int address, unsigned int *value);
	int (*upload)(void *ctx);
	int (*wait_hibern8)(void *ctx);
};
/* Internal-MPHY branch only. Caller owns powered resources and serializes the
 * complete transaction; errors leave partial state requiring recovery.
 */
int lya_mphy_setup(const struct lya_mphy_setup_ops *ops, void *ctx,
		   const struct lya_mphy_setup_options *options);
#endif
