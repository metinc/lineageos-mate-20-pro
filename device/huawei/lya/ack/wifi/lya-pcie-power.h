/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_PCIE_POWER_H
#define LYA_PCIE_POWER_H

#include <linux/clk.h>
#include <linux/io.h>

/* Resources are owned and mapped by the PCIe host; never map a second owner. */
struct lya_pcie_power {
	void __iomem *sctrl;
	void __iomem *mmc1_crg;
	struct clk *apb_phy;
	struct clk *apb_sys;
	struct clk *axi;
	struct clk *aux;
	bool apb_enabled;
	bool core_enabled;
};

int lya_pcie_apb_on(struct lya_pcie_power *p);
int lya_pcie_core_on(struct lya_pcie_power *p);
void lya_pcie_core_off(struct lya_pcie_power *p);
void lya_pcie_power_off(struct lya_pcie_power *p);

#endif
