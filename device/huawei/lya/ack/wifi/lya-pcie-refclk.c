// SPDX-License-Identifier: GPL-2.0-only
/* Kirin 980 MAR PCIe FNPLL and root-port reference clock, Huawei 4.14. */
#include <linux/bitops.h>
#include <linux/delay.h>
#include <linux/errno.h>
#include <linux/io.h>
#include <linux/iopoll.h>

#include "lya-pcie-refclk.h"

#define PLL_CTRL0	0x010
#define PLL_CTRL1	0x014
#define PLL_STATUS	0x0a0
#define PCIE_CTRL	0x200
#define CLK_ENABLE	0x300
#define CLK_DISABLE	0x304
#define PHY_CTRL0	0x000
#define PHY_CTRL1	0x004
#define ELBI_CTRL21	0x054

static void update_bits(void __iomem *base, unsigned int offset, u32 mask, u32 set)
{
	u32 value = readl(base + offset);

	writel((value & ~mask) | (set & mask), base + offset);
}

int lya_pcie_refclk_on(struct lya_pcie_refclk *ref)
{
	u32 status;
	int ret;

	if (!ref || !ref->mmc1_crg || !ref->phy_apb || !ref->elbi || ref->enabled)
		return -EINVAL;

	/* RC uses the FNPLL, not the external clock pad. */
	update_bits(ref->phy_apb, PHY_CTRL1, BIT(8), 0);
	update_bits(ref->phy_apb, PHY_CTRL0, BIT(14), 0);
	update_bits(ref->mmc1_crg, PLL_CTRL1, BIT(27), 0);
	update_bits(ref->mmc1_crg, PLL_CTRL0, BIT(1) | BIT(0), BIT(1));
	update_bits(ref->mmc1_crg, PLL_CTRL0, GENMASK(30, 2),
		    (1U << 2) | (0x3eU << 8) | (4U << 20) | (6U << 23) |
		    BIT(27) | BIT(28) | BIT(29));
	update_bits(ref->mmc1_crg, PLL_CTRL1, GENMASK(23, 0), 0x800000);
	udelay(5);
	update_bits(ref->mmc1_crg, PLL_CTRL0, BIT(0), BIT(0));
	ret = readl_poll_timeout_atomic(ref->mmc1_crg + PLL_STATUS, status,
					status & BIT(0), 1, 200);
	if (ret) {
		update_bits(ref->mmc1_crg, PLL_CTRL0, BIT(1) | BIT(0), BIT(1));
		return ret;
	}
	update_bits(ref->mmc1_crg, PLL_CTRL0, BIT(1), 0);

	/* HP/debounce and PHY ref clocks. W1 gate registers are not RMW. */
	writel(BIT(6) | BIT(8), ref->mmc1_crg + CLK_ENABLE);
	update_bits(ref->mmc1_crg, PCIE_CTRL, BIT(1), 0);
	writel(BIT(5), ref->mmc1_crg + CLK_DISABLE);
	/* EP I/O refclock from PLL, OE in hardware mode, IE disabled. */
	update_bits(ref->elbi, ELBI_CTRL21, GENMASK(18, 17), 0);
	update_bits(ref->mmc1_crg, PCIE_CTRL,
		    BIT(0) | BIT(6) | BIT(8) | BIT(9) | BIT(11) |
		    BIT(27) | BIT(28) | BIT(29), BIT(8) | BIT(29));
	writel(BIT(7), ref->mmc1_crg + CLK_DISABLE);
	ref->enabled = true;
	return 0;
}

/* Caller must stop the endpoint and PHY before disabling their reference. */
void lya_pcie_refclk_off(struct lya_pcie_refclk *ref)
{
	if (!ref || !ref->enabled)
		return;
	writel(BIT(6) | BIT(8), ref->mmc1_crg + CLK_DISABLE);
	update_bits(ref->mmc1_crg, PCIE_CTRL, BIT(0) | BIT(1) | BIT(11),
		    BIT(0) | BIT(1) | BIT(11));
	update_bits(ref->mmc1_crg, PLL_CTRL0, BIT(1) | BIT(0), BIT(1));
	ref->enabled = false;
}
