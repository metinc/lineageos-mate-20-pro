// SPDX-License-Identifier: GPL-2.0-only
/* Kirin 980 MAR PCIe power-up order; host registration is separate. */
#include <linux/bitops.h>
#include <linux/errno.h>
#include <linux/io.h>
#include <linux/iopoll.h>

#include "lya-pcie-bringup.h"

#define NOC_IDLE_REQUEST 0x38c
#define NOC_IDLE_STATUS 0x394
#define PIPE_STATE 0x400
#define ELBI_PERST 0x030

static int lya_pcie_noc_idle(struct lya_pcie_bringup *pcie, bool idle)
{
	u32 value;

	writel(BIT(16) | (idle ? BIT(0) : 0), pcie->pmctrl + NOC_IDLE_REQUEST);
	return readl_poll_timeout(pcie->pmctrl + NOC_IDLE_STATUS, value,
				  !!(value & BIT(0)) == idle, 10, 1100);
}

static void lya_pcie_phy_eye(struct lya_pcie_bringup *pcie)
{
	size_t i;

	for (i = 0; i < pcie->eye_count; i++) {
		const struct lya_pcie_eye_param *e = &pcie->eye[i];
		void __iomem *reg = pcie->phy.natural + 4 * e->index;
		u32 value;

		if (e->value == 0xffff)
			continue;
		value = readl(reg);
		/* Huawei's eye settings may set bits outside their clear mask. */
		writel((value & ~e->mask) | e->value, reg);
	}
}

static void lya_pcie_cleanup(struct lya_pcie_bringup *pcie)
{
	if (pcie->endpoint_enabled) {
		pcie->endpoint_off(pcie->endpoint_data);
		pcie->endpoint_enabled = false;
	}
	lya_pcie_core_off(&pcie->power);
	lya_pcie_refclk_off(&pcie->ref);
	lya_pcie_power_off(&pcie->power);
}

int lya_pcie_bringup_on(struct lya_pcie_bringup *pcie, const u16 *firmware,
			size_t words)
{
	u32 value;
	size_t i;
	int ret;

	if (!pcie || !pcie->pmctrl || !pcie->phy.elbi || !pcie->phy.apb ||
	    !pcie->phy.natural || !pcie->phy.sram || !firmware || !words ||
	    words > 0x4000 || !pcie->endpoint_on || !pcie->endpoint_off ||
	    (!pcie->eye && pcie->eye_count) || pcie->io_reg > 0xffc ||
	    (pcie->io_reg & 3) || pcie->ready)
		return -EINVAL;
	for (i = 0; i < pcie->eye_count; i++)
		if (pcie->eye[i].index >= 0xc000)
			return -EINVAL;
	ret = lya_pcie_apb_on(&pcie->power);
	if (ret)
		return ret;
	if (pcie->io_value) {
		value = readl(pcie->phy.elbi + pcie->io_reg);
		writel((value & ~pcie->io_mask) | pcie->io_value,
		       pcie->phy.elbi + pcie->io_reg);
	}
	ret = lya_pcie_phy_prepare_rc(&pcie->phy);
	if (ret)
		goto fail;
	ret = lya_pcie_refclk_on(&pcie->ref);
	if (ret)
		goto fail;
	ret = lya_pcie_core_on(&pcie->power);
	if (ret)
		goto fail;
	ret = lya_pcie_phy_init(&pcie->phy, firmware, words);
	if (ret)
		goto fail;
	ret = pcie->endpoint_on(pcie->endpoint_data);
	if (ret) {
		pcie->endpoint_off(pcie->endpoint_data);
		goto fail;
	}
	pcie->endpoint_enabled = true;
	ret = readl_poll_timeout(pcie->phy.apb + PIPE_STATE, value,
				 !(value & BIT(19)), 1000, 101000);
	if (ret)
		goto fail;
	lya_pcie_phy_eye(pcie);
	ret = lya_pcie_noc_idle(pcie, false);
	if (ret)
		goto fail;
	pcie->ready = true;
	return 0;

fail:
	lya_pcie_cleanup(pcie);
	return ret;
}

/* Caller must first stop all PCIe/DMA activity; failure keeps power on. */
int lya_pcie_bringup_off(struct lya_pcie_bringup *pcie)
{
	u32 value;
	int ret;

	if (!pcie || !pcie->ready)
		return -EINVAL;
	ret = lya_pcie_noc_idle(pcie, true);
	if (ret)
		return ret;
	value = readl(pcie->phy.elbi + ELBI_PERST);
	writel(value & ~BIT(2), pcie->phy.elbi + ELBI_PERST);
	pcie->ready = false;
	lya_pcie_cleanup(pcie);
	return 0;
}
