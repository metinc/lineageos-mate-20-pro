// SPDX-License-Identifier: GPL-2.0-only
/* ACK transport adapter, not registered or linked into a bootable target. */
#include <linux/errno.h>
#include <linux/iopoll.h>
#include <linux/lockdep.h>
#include <linux/jiffies.h>
#include <linux/delay.h>
#include "lya-ufs-mphy-setup.h"
#include <ufs/ufshcd.h>
#include "lya-ufs-mphy-ack.h"
#include "lya-ufs-mphy-dme.h"
#include "lya-ufs-mphy-fw.h"

struct lya_mphy_ack {
	struct ufs_hba *hba;
	void __iomem *sys;
	unsigned long deadline;
	struct mutex *lifecycle_lock;
	const unsigned short *words;
};

static int lya_ack_ready(void *ctx)
{
	struct lya_mphy_ack *phy = ctx;
	u32 value;
	int ret;

	ret = readl_poll_timeout(phy->sys + 0xec, value,
				 value & (BIT(26) | BIT(27)), 1000, 100000);
	if (ret)
		return ret;
	/* SoC initialization must clear the old loaded flag before upload. */
	return (value & BIT(27)) ? -EALREADY : 0;
}

static int lya_ack_begin(void *ctx)
{
	struct lya_mphy_ack *phy = ctx;
	struct ufs_hba *hba = phy->hba;

	/* The variant lifecycle owner must also exclude EH and runtime suspend. */
	if (!ufshcd_is_link_off(hba) || READ_ONCE(hba->active_uic_cmd) ||
	    READ_ONCE(hba->outstanding_reqs))
		return -EBUSY;
	/* That ACK quirk makes send_uic_cmd return success without sending. */
	if (hba->quirks & UFSHCD_QUIRK_BROKEN_UIC_CMD)
		return -EOPNOTSUPP;
	return 0;
}

static int lya_ack_set(void *ctx, unsigned int attribute, unsigned int value)
{
	struct lya_mphy_ack *phy = ctx;
	struct uic_command command = {
		.command = UIC_CMD_DME_SET,
		.argument1 = UIC_ARG_MIB(attribute),
		.argument2 = 0,
		.argument3 = value,
	};

	if (time_after_eq(jiffies, phy->deadline))
		return -ETIMEDOUT;
	/* Core owns uic_cmd_mutex, completion interrupt and command timeout. */
	return ufshcd_send_uic_cmd(phy->hba, &command);
}

static int lya_ack_word(void *ctx, unsigned int address, unsigned int value)
{
	static const struct lya_mphy_dme_ops dme = { .set = lya_ack_set };

	return lya_mphy_dme_write_word(&dme, ctx, address, value);
}

static int lya_ack_end(void *ctx)
{
	/* Each core command restores its own state; no interrupt mask is stolen. */
	return 0;
}

static int lya_ack_loaded(void *ctx)
{
	struct lya_mphy_ack *phy = ctx;
	u32 value = readl(phy->sys + 0xec);

	writel(value | BIT(27), phy->sys + 0xec);
	return (readl(phy->sys + 0xec) & BIT(27)) ? 0 : -EIO;
}

int lya_mphy_ack_upload(struct ufs_hba *hba, void __iomem *sys,
			struct mutex *lifecycle_lock,
			const unsigned short *words, unsigned int count)
{
	static const struct lya_mphy_fw_ops ops = {
		.wait_sram_ready = lya_ack_ready,
		.begin_transfer = lya_ack_begin,
		.write_word = lya_ack_word,
		.end_transfer = lya_ack_end,
		.mark_loaded = lya_ack_loaded,
	};
	struct lya_mphy_ack phy = { .hba = hba, .sys = sys };
	int ret;

	if (!hba || !hba->host || !hba->mmio_base || !sys || !lifecycle_lock || !words ||
	    count != 6144 || !mutex_is_locked(lifecycle_lock))
		return -EINVAL;
	lockdep_assert_held(lifecycle_lock);
	lockdep_assert_not_held(&hba->uic_cmd_mutex);
	might_sleep();
	/* Validate phase before even reading the SRAM readiness register. */
	ret = lya_ack_begin(&phy);
	if (ret)
		return ret;
	phy.deadline = jiffies + msecs_to_jiffies(120000);
	return lya_mphy_load_fw(&ops, &phy, words, count);
}

static int lya_ack_setup_set(void *ctx, unsigned int attr,
			     unsigned int selector, unsigned int value)
{
	struct lya_mphy_ack *phy = ctx;
	struct uic_command cmd = {
		.command = UIC_CMD_DME_SET,
		.argument1 = UIC_ARG_MIB_SEL(attr, selector),
		.argument2 = 0, .argument3 = value,
	};

	if (time_after_eq(jiffies, phy->deadline))
		return -ETIMEDOUT;
	return ufshcd_send_uic_cmd(phy->hba, &cmd);
}

static int lya_ack_setup_get(void *ctx, unsigned int attr,
			     unsigned int selector, unsigned int *value)
{
	struct lya_mphy_ack *phy = ctx;
	struct uic_command cmd = {
		.command = UIC_CMD_DME_GET,
		.argument1 = UIC_ARG_MIB_SEL(attr, selector),
		.argument2 = 0, .argument3 = 0,
	};
	int ret;

	if (time_after_eq(jiffies, phy->deadline))
		return -ETIMEDOUT;
	ret = ufshcd_send_uic_cmd(phy->hba, &cmd);
	if (!ret)
		*value = cmd.argument3;
	return ret;
}

static int lya_ack_get(void *ctx, unsigned int attr, unsigned int *value)
{
	return lya_ack_setup_get(ctx, attr, 0, value);
}

static int lya_ack_read_word(void *ctx, unsigned int address, unsigned int *value)
{
	static const struct lya_mphy_dme_ops dme = { .set = lya_ack_set, .get = lya_ack_get };

	return lya_mphy_dme_read_word(&dme, ctx, address, value);
}

static int lya_ack_upload_context(void *ctx)
{
	struct lya_mphy_ack *phy = ctx;

	unsigned int disabled, value;
	int ret;

	/* ACK can repeat successful pre-link preparation. A reload is permitted
	 * only after confirming the setup sequence disabled the PHY again.
	 */
	ret = lya_ack_setup_get(ctx, 0xd0c1, 0, &disabled);
	if (ret)
		return ret > 0 ? -EREMOTEIO : ret;
	if (disabled != 1)
		return -EPROTO;
	value = readl(phy->sys + 0xec);
	if (value & BIT(27)) {
		writel(value & ~BIT(27), phy->sys + 0xec);
		if (readl(phy->sys + 0xec) & BIT(27))
			return -EIO;
	}
	return lya_mphy_ack_upload(phy->hba, phy->sys, phy->lifecycle_lock, phy->words, 6144);
}

static int lya_ack_hibern8(void *ctx)
{
	unsigned long deadline = jiffies + msecs_to_jiffies(1000);
	unsigned int a,b;
	int ret;

	do {
		ret = lya_ack_setup_get(ctx, 0x41, 0, &a);
		if (ret)
			return ret > 0 ? -EREMOTEIO : ret;
		ret = lya_ack_setup_get(ctx, 0x41, 1, &b);
		if (ret)
			return ret > 0 ? -EREMOTEIO : ret;
		if (a == 1 && b == 1)
			return 0;
		usleep_range(100, 200);
	} while (time_before(jiffies, deadline));
	return -ETIMEDOUT;
}

int lya_mphy_ack_setup(struct ufs_hba *hba, void __iomem *sys,
		       struct mutex *lifecycle_lock,
		       const unsigned short *words, unsigned int count,
		       const struct lya_mphy_setup_options *options)
{
	static const struct lya_mphy_setup_ops ops = {
		.set = lya_ack_setup_set, .get = lya_ack_setup_get,
		.cr_write = lya_ack_word, .cr_read = lya_ack_read_word,
		.upload = lya_ack_upload_context, .wait_hibern8 = lya_ack_hibern8,
	};
	struct lya_mphy_ack phy = {
		.hba = hba, .sys = sys, .lifecycle_lock = lifecycle_lock, .words = words,
	};
	int ret;

	if (!hba || !hba->host || !hba->mmio_base || !sys || !words || count != 6144 ||
	    !lifecycle_lock || !mutex_is_locked(lifecycle_lock))
		return -EINVAL;
	lockdep_assert_held(lifecycle_lock);
	lockdep_assert_not_held(&hba->uic_cmd_mutex);
	might_sleep();
	ret = lya_ack_begin(&phy);
	if (ret)
		return ret;
	phy.deadline = jiffies + msecs_to_jiffies(180000);
	return lya_mphy_setup(&ops, &phy, options);
}
