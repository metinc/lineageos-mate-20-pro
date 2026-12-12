// SPDX-License-Identifier: GPL-2.0-only
/* Kirin 980 PCIe host isolation, reset and clock sequence. */
#include <linux/bitops.h>
#include <linux/clk.h>
#include <linux/errno.h>
#include <linux/io.h>

#include "lya-pcie-power.h"

#define SCTRL_ISO_ENABLE	0x40
#define SCTRL_ISO_DISABLE	0x44
#define PCIE_PHY_ISOLATION	BIT(5)
#define MMC1_RESET_ENABLE	0x310
#define MMC1_RESET_DISABLE	0x314
#define PCIE_RESET_MASK		(BIT(2) | BIT(3) | BIT(4))

int lya_pcie_apb_on(struct lya_pcie_power *p)
{
	int ret;

	if (!p || !p->sctrl || !p->mmc1_crg || !p->apb_phy ||
	    !p->apb_sys || !p->axi || !p->aux || p->apb_enabled)
		return -EINVAL;

	/* W1S/W1C registers: do not read-modify-write shared registers. */
	writel(PCIE_PHY_ISOLATION, p->sctrl + SCTRL_ISO_DISABLE);
	writel(PCIE_RESET_MASK, p->mmc1_crg + MMC1_RESET_ENABLE);
	ret = clk_prepare_enable(p->apb_phy);
	if (ret)
		goto isolate;
	ret = clk_prepare_enable(p->apb_sys);
	if (ret)
		goto disable_phy;
	writel(PCIE_RESET_MASK, p->mmc1_crg + MMC1_RESET_DISABLE);
	p->apb_enabled = true;
	return 0;

disable_phy:
	clk_disable_unprepare(p->apb_phy);
isolate:
	writel(PCIE_PHY_ISOLATION, p->sctrl + SCTRL_ISO_ENABLE);
	return ret;
}

/* Call only after root-complex setup and the 100 MHz reference clock. */
int lya_pcie_core_on(struct lya_pcie_power *p)
{
	int ret;

	if (!p || !p->apb_enabled || p->core_enabled)
		return -EINVAL;
	/* The provider owns parent/divider selection; request Huawei's AXI rate. */
	ret = clk_set_rate(p->axi, 207500000);
	if (ret)
		return ret;
	ret = clk_prepare_enable(p->axi);
	if (ret)
		return ret;
	ret = clk_prepare_enable(p->aux);
	if (ret) {
		clk_disable_unprepare(p->axi);
		return ret;
	}
	p->core_enabled = true;
	return 0;
}

void lya_pcie_core_off(struct lya_pcie_power *p)
{
	if (!p || !p->core_enabled)
		return;
	clk_disable_unprepare(p->aux);
	clk_disable_unprepare(p->axi);
	p->core_enabled = false;
}

/* Caller stops DMA/link and tears down the PHY/refclock before this call. */
void lya_pcie_power_off(struct lya_pcie_power *p)
{
	if (!p || !p->apb_enabled)
		return;
	lya_pcie_core_off(p);
	writel(PCIE_RESET_MASK, p->mmc1_crg + MMC1_RESET_ENABLE);
	clk_disable_unprepare(p->apb_sys);
	clk_disable_unprepare(p->apb_phy);
	writel(PCIE_PHY_ISOLATION, p->sctrl + SCTRL_ISO_ENABLE);
	p->apb_enabled = false;
}
