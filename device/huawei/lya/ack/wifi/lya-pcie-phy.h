/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_PCIE_PHY_H
#define LYA_PCIE_PHY_H

#include <linux/io.h>
#include <linux/types.h>

/*
 * Only call after PCIe PHY/APB clocks, reset and root-port natural configuration
 * have been prepared. The caller must tear down the PHY on any failure.
 */
struct lya_pcie_phy {
	void __iomem *apb;
	void __iomem *natural;
	void __iomem *sram;
	void __iomem *elbi;
};

/* Configure the controller as a root complex before enabling its refclock. */
int lya_pcie_phy_prepare_rc(struct lya_pcie_phy *phy);

/*
 * The firmware is an array of host-endian 16-bit SRAM words, not bytes.
 * The caller owns all mappings, supplies and resets for the entire operation.
 */
int lya_pcie_phy_init(struct lya_pcie_phy *phy, const u16 *firmware,
		      size_t words);

#endif
