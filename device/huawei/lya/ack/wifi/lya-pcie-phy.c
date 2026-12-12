// SPDX-License-Identifier: GPL-2.0-only
/* Kirin 980 (MAR) PCIe root PHY ECO sequence, derived from Huawei 4.14. */
#include <linux/bitops.h>
#include <linux/delay.h>
#include <linux/errno.h>
#include <linux/io.h>
#include <linux/iopoll.h>
#include <linux/types.h>

#include "lya-pcie-phy.h"

#define PHY_CTRL0		0x000
#define PHY_CTRL1		0x004
#define PHY_CTRL40		0x0a0
#define PHY_CTRL150		0x258
#define PHY_STATE39		0x49c
#define ELBI_CTRL0		0x000
#define ELBI_CTRL7		0x01c
#define ELBI_CTRL12		0x030
#define PHY_VBOOST_INDEX	0x21
#define SRAM_MAX_WORDS		0x4000

static void lya_phy_update(void __iomem *base, u32 reg, u32 mask, u32 val)
{
	u32 value = readl(base + reg);

	writel((value & ~mask) | (val & mask), base + reg);
}

int lya_pcie_phy_prepare_rc(struct lya_pcie_phy *phy)
{
	if (!phy || !phy->apb || !phy->elbi)
		return -EINVAL;

	/* Huawei kirin_pcie_natural_cfg: aux power, RC mode and PERST output. */
	lya_phy_update(phy->elbi, ELBI_CTRL7, BIT(10), BIT(10));
	lya_phy_update(phy->elbi, ELBI_CTRL0, 0xfU << 28, 4U << 28);
	lya_phy_update(phy->elbi, ELBI_CTRL12, 0xf, BIT(1));
	/* Hand PHY reset control to hardware and keep lane reset selected. */
	lya_phy_update(phy->apb, PHY_CTRL1, BIT(17) | BIT(19), BIT(17));
	return 0;
}

int lya_pcie_phy_init(struct lya_pcie_phy *phy, const u16 *firmware,
		      size_t words)
{
	u32 value;
	size_t i;
	int ret;

	if (!phy || !phy->apb || !phy->natural || !phy->sram || !phy->elbi ||
	    !firmware || !words || words > SRAM_MAX_WORDS)
		return -EINVAL;

	/* Select ECO, release test powerdown and issue the ECO PHY reset. */
	lya_phy_update(phy->apb, PHY_CTRL40, BIT(0), 0);
	lya_phy_update(phy->apb, PHY_CTRL0, BIT(22), 0);
	lya_phy_update(phy->apb, PHY_CTRL1, BIT(17) | BIT(16), BIT(16));
	udelay(10);
	lya_phy_update(phy->apb, PHY_CTRL1, BIT(16), 0);
	lya_phy_update(phy->elbi, ELBI_CTRL12, BIT(2), BIT(2));
	udelay(10);

	ret = readl_poll_timeout(phy->apb + PHY_STATE39, value,
				value & BIT(0), 100, 1100);
	if (ret)
		return ret;

	/* Huawei's SRAM registers are four bytes apart despite 16-bit words. */
	for (i = 0; i < words; i++)
		writel(firmware[i], phy->sram + i * sizeof(u32));
	lya_phy_update(phy->natural, PHY_VBOOST_INDEX * sizeof(u32),
		       0xffff, 0x00b5);
	lya_phy_update(phy->apb, PHY_CTRL150, BIT(0), BIT(0));
	lya_phy_update(phy->apb, PHY_CTRL40, BIT(4), BIT(4));
	return 0;
}
