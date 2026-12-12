/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_PCIE_REFCLK_H
#define LYA_PCIE_REFCLK_H

#include <linux/io.h>

/* Host serializes these resources with every other MMC1 clock consumer. */
struct lya_pcie_refclk {
	void __iomem *mmc1_crg;
	void __iomem *phy_apb;
	void __iomem *elbi;
	bool enabled;
};

int lya_pcie_refclk_on(struct lya_pcie_refclk *ref);
void lya_pcie_refclk_off(struct lya_pcie_refclk *ref);

#endif
