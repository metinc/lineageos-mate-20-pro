// SPDX-License-Identifier: GPL-2.0-only
/* Internal-MPHY pre/post-link adaptation; not registered as a variant yet. */
#include <linux/delay.h>
#include <linux/errno.h>
#include <linux/err.h>
#include <linux/lockdep.h>
#include <ufs/ufshcd.h>
#include "lya-ufs-link-ack.h"
#include "lya-ufs-mphy-ack.h"

static int validate_link(struct lya_ufs_link_ack *link)
{
	if (!link || !link->hba || !link->hba->host || !link->hba->mmio_base || !link->soc ||
	    IS_ERR_OR_NULL(link->soc->sys) || !link->soc->lifecycle_lock ||
	    !mutex_is_locked(link->soc->lifecycle_lock))
		return -EINVAL;
	lockdep_assert_held(link->soc->lifecycle_lock);
	lockdep_assert_not_held(&link->hba->uic_cmd_mutex);
	if (link->soc->faulted)
		return -EUCLEAN;
	if (link->hba->quirks & UFSHCD_QUIRK_BROKEN_UIC_CMD)
		return -EOPNOTSUPP;
	might_sleep();
	return 0;
}

static int link_set(struct lya_ufs_link_ack *link, unsigned int attr,
		    unsigned int selector, unsigned int value)
{
	struct uic_command cmd = {
		.command = UIC_CMD_DME_SET,
		.argument1 = UIC_ARG_MIB_SEL(attr, selector),
		.argument2 = 0, .argument3 = value,
	};
	int ret = ufshcd_send_uic_cmd(link->hba, &cmd);

	return ret > 0 ? -EREMOTEIO : ret;
}

static int link_get(struct lya_ufs_link_ack *link, unsigned int attr,
		    unsigned int *value)
{
	struct uic_command cmd = {
		.command = UIC_CMD_DME_GET, .argument1 = UIC_ARG_MIB(attr),
		.argument2 = 0, .argument3 = 0,
	};
	int ret = ufshcd_send_uic_cmd(link->hba, &cmd);

	if (!ret)
		*value = cmd.argument3;
	return ret > 0 ? -EREMOTEIO : ret;
}

#define LINK_TRY(expr) do { ret = (expr); if (ret) goto fail; } while (0)

int lya_ufs_link_ack_pre(struct lya_ufs_link_ack *link)
{
	unsigned int value, eq;
	int ret = validate_link(link);

	if (ret)
		return ret;
	if (link->tx_equalizer != 0 && link->tx_equalizer != 35 && link->tx_equalizer != 60)
		return -EINVAL;
	LINK_TRY(lya_mphy_ack_setup(link->hba, link->soc->sys,
				   link->soc->lifecycle_lock, link->firmware,
				   link->firmware_words, &link->phy_options));
	value = ufshcd_readl(link->hba, REG_AUTO_HIBERNATE_IDLE_TIMER);
	ufshcd_writel(link->hba, value & ~0x3ffU, REG_AUTO_HIBERNATE_IDLE_TIMER);
	LINK_TRY(link_set(link, 0x155e, 0, 0));
	LINK_TRY(link_set(link, 0xd086, 0, 0xf0));
	LINK_TRY(link_set(link, 0xd0a0, 0, 3));
	LINK_TRY(link_set(link, 0x15d5, 0, 1));
	LINK_TRY(link_set(link, 0xd0ab, 0, 0));
	LINK_TRY(link_get(link, 0xd0ab, &value));
	if (value) {
		ret = -EPROTO;
		goto fail;
	}
	if (link->tx_equalizer) {
		eq = link->tx_equalizer == 35 ? 1 : 2;
		LINK_TRY(link_set(link, 0x0037, 0, eq));
		LINK_TRY(link_set(link, 0x0037, 1, eq));
	}
	return 0;
fail:
	link->soc->faulted = true;
	return ret;
}

int lya_ufs_link_ack_post(struct lya_ufs_link_ack *link)
{
	unsigned int value;
	int ret = validate_link(link);

	if (ret)
		return ret;
	LINK_TRY(link_set(link, 0x2044, 0, 0));
	LINK_TRY(link_set(link, 0x2045, 0, 0));
	LINK_TRY(link_set(link, 0x2040, 0, 9));
	if (link->broken_clk_gate_bypass) {
		value = readl(link->soc->sys + 0x18);
		writel(value & ~0x3fU, link->soc->sys + 0x18);
		value = readl(link->soc->sys + 0x5c);
		writel(value & ~0x3f0000U, link->soc->sys + 0x5c);
	}
	if (link->auto_h8) {
		value = ufshcd_readl(link->hba, 0xc0);
		ufshcd_writel(link->hba, value & ~0x30000U, 0xc0);
	}
	LINK_TRY(link_set(link, 0xd09a, 0, 0x80000000));
	LINK_TRY(link_set(link, 0xd09c, 0, 5));
	return 0;
fail:
	link->soc->faulted = true;
	return ret;
}

int lya_ufs_link_ack_refclk(struct lya_ufs_link_ack *link)
{
	unsigned int gear;
	int ret = validate_link(link);

	if (ret)
		return ret;
	if (IS_ERR_OR_NULL(link->soc->pmic))
		return -EINVAL;
	LINK_TRY(link_get(link, 0x1587, &gear));
	if (gear >= 4) {
		LINK_TRY(regmap_write(link->soc->pmic, 0x43, 0));
		LINK_TRY(regmap_write(link->soc->pmic, 0x2e3, 1));
		LINK_TRY(regmap_write(link->soc->pmic, 0x43, 1));
		usleep_range(2000, 2100);
	}
	link->gear4_refclk = gear >= 4;
	return 0;
fail:
	link->soc->faulted = true;
	return ret;
}

/* Kirin980 / ufs-cancer.c pre-power-change sequence from the newer Huawei
 * source. This helper is not yet wired into negotiation. The existing PHY
 * setup has already applied the same 3.5 dB amplitude table for both lanes.
 */
int lya_ufs_link_ack_hs_pre(struct lya_ufs_link_ack *link)
{
	static const unsigned int before[][2] = {
		{0xd0a0, 0x13}, {0x1552, 0x4f}, {0x1554, 0x4f},
		{0x1556, 0x4f},
	};
	static const unsigned int after[][2] = {
		{0x15a8, 0x0a}, {0xd085, 1}, {0x155c, 0},
		{0x15b0, 8191}, {0x15b1, 65535}, {0x15b2, 32767},
		{0xd041, 8191}, {0xd042, 65535}, {0xd043, 32767},
		{0x15b3, 8191}, {0x15b4, 65535}, {0x15b5, 32767},
		{0xd044, 8191}, {0xd045, 65535}, {0xd046, 32767},
	};
	unsigned int i, value;
	int ret = validate_link(link);

	if (ret)
		return ret;
	if (link->tx_equalizer != 35)
		return -EOPNOTSUPP;
	for (i = 0; i < ARRAY_SIZE(before); i++)
		LINK_TRY(link_set(link, before[i][0], 0, before[i][1]));
	LINK_TRY(link_get(link, 0x15a7, &value));
	if (value < 0x0a)
		LINK_TRY(link_set(link, 0x15a7, 0, 0x0a));
	for (i = 0; i < ARRAY_SIZE(after); i++)
		LINK_TRY(link_set(link, after[i][0], 0, after[i][1]));
	return 0;
fail:
	link->soc->faulted = true;
	return ret;
}
