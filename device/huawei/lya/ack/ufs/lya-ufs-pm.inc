/* SPDX-License-Identifier: GPL-2.0-only */
/* Kirin980 / ufs-cancer: retain SoC clocks/VCC, sleep device/link, gate only
 * PHY reference. Core owns SCSI quiescence, Hibern8, IRQs and link reactivation.
 */
#define LYA_UFS_REF_ENABLE BIT(24)
/* Kirin980 PHY_CLK_CTRL defines frequency[7:0], source[9:8], pad[16]
 * and enable[24]. Reserved bit25 reads 1 while active and 0 in Hibern8
 * on LYA; it is not writable clock configuration. Preserve reserved bits
 * in RMWs, but never compare their live values against an active snapshot.
 */
#define LYA_UFS_REF_CONFIG (0x3ffU | BIT(16) | LYA_UFS_REF_ENABLE)

static int lya_pm_resources(struct lya_ufs_platform *p)
{
	int ret;
	if (!p->parent_held || !p->soc.subsystem_clock_held || p->exited ||
	    !p->link_ready || p->soc.faulted || p->host.phase != LYA_UFS_HOST_HCE_READY)
		return -EIO;
	ret = lya_usb_clocks_health(p->parent);
	return ret ?: lya_ufs_subsystem_clock_health(p->soc.subsystem_clock);
}

static int lya_pm_idle(struct ufs_hba *hba)
{
	if (hba->ufshcd_state != UFSHCD_STATE_OPERATIONAL || hba->mcq_enabled ||
	    hba->outstanding_reqs || hba->outstanding_tasks || hba->active_uic_cmd)
		return -EBUSY;
	if (!(ufshcd_readl(hba, REG_CONTROLLER_ENABLE) & CONTROLLER_ENABLE) ||
	    ufshcd_readl(hba, REG_UTP_TRANSFER_REQ_DOOR_BELL) ||
	    ufshcd_readl(hba, REG_UTP_TASK_REQ_DOOR_BELL))
		return -EBUSY;
	return 0;
}

static int lya_pm_regbit(struct regmap *map, unsigned int reg, unsigned int bit)
{
	unsigned int value = 0;
	int ret = regmap_update_bits(map, reg, 1, bit);
	if (!ret)
		ret = regmap_read(map, reg, &value);
	if (ret || (value & 1) != bit)
		pr_err("LYA UFS PMIC reg=%#x wanted=%u read=%#x ret=%d\n", reg, bit, value, ret);
	return ret ?: ((value & 1) == bit ? 0 : -EIO);
}

static int lya_pm_ref_restore(struct lya_ufs_platform *p)
{
	u32 value;
	int ret;
	/* Working EMUI9 restores the selected ref frequency before enable.
	 * The newer implementation relies on retention; preserve the saved bit.
	 */
	ret = lya_pm_regbit(p->soc.pmic, 0x2e3, p->pm_ref_select);
	if (!ret)
		ret = lya_pm_regbit(p->soc.pmic, 0x43, 1);
	if (ret)
		return ret;
	usleep_range(250, 350);
	value = readl(p->soc.sys + 0x10);
	writel(value | LYA_UFS_REF_ENABLE, p->soc.sys + 0x10);
	value = readl(p->soc.sys + 0x10);
	if ((value & LYA_UFS_REF_CONFIG) != p->pm_phy_clock)
		dev_err(p->dev, "UFS refclk restore SYS=%#x expected=%#x\n", value, p->pm_phy_clock);
	return (value & LYA_UFS_REF_CONFIG) == p->pm_phy_clock ? 0 : -EIO;
}

static int lya_platform_suspend(struct ufs_hba *hba, enum ufs_pm_op op,
				enum ufs_notify_change_status status)
{
	struct lya_ufs_platform *p = ufshcd_get_variant(hba);
	unsigned int ref, select;
	const char *stage = "resources";
	u32 value;
	int ret;

	if (!p->experimental_pm || op != UFS_SYSTEM_PM || hba->spm_lvl != UFS_PM_LVL_3)
		return -EOPNOTSUPP;
	mutex_lock(&p->lock);
	ret = lya_pm_resources(p);
	if (ret || p->pm_disabled || p->pm_suspended) {
		ret = ret ?: -EBUSY;
		goto out;
	}
	stage = "idle";
	ret = lya_pm_idle(hba);
	if (ret)
		goto out;
	if (status == PRE_CHANGE) {
		stage = "active state";
		if (!ufshcd_is_ufs_dev_active(hba) || !ufshcd_is_link_active(hba)) {
			ret = -EBUSY;
			goto out;
		}
		stage = "PMIC reference read";
		ret = regmap_read(p->soc.pmic, 0x43, &ref);
		if (!ret)
			ret = regmap_read(p->soc.pmic, 0x2e3, &select);
		if (ret)
			goto out;
		value = readl(p->soc.sys + 0x10);
		stage = "reference enabled";
		if (!(ref & 1) || !(value & LYA_UFS_REF_ENABLE)) {
			dev_err(p->dev, "UFS PM reference mismatch: PMIC=%#x SYS=%#x\n", ref, value);
			ret = -EIO;
			goto out;
		}
		p->pm_phy_clock = value & LYA_UFS_REF_CONFIG;
		p->pm_ref_select = select & 1;
		p->pm_prepared = true;
		dev_info(p->dev, "UFS system suspend PRE: active device/link, reference verified\n");
	} else if (status == POST_CHANGE) {
		stage = "sleep/Hibern8 state";
		if (!p->pm_prepared || !ufshcd_is_link_hibern8(hba) ||
		    hba->curr_dev_pwr_mode != UFS_SLEEP_PWR_MODE) {
			ret = -EINVAL;
			goto out;
		}
		stage = "reference snapshot";
		value = readl(p->soc.sys + 0x10);
		dev_info(p->dev, "UFS system suspend POST: SYS=%#x PRE=%#x\n", value, p->pm_phy_clock);
		if ((value & LYA_UFS_REF_CONFIG) != p->pm_phy_clock) {
			ret = -EIO;
			goto restore_ref;
		}
		stage = "reference gating";
		writel(value & ~LYA_UFS_REF_ENABLE, p->soc.sys + 0x10);
		ret = (readl(p->soc.sys + 0x10) & LYA_UFS_REF_ENABLE) ? -EIO : 0;
		if (!ret) {
			udelay(10);
			ret = lya_pm_regbit(p->soc.pmic, 0x43, 0);
		}
		if (ret) {
restore_ref:
			dev_err(p->dev, "UFS system suspend rollback stage=%s ret=%d\n", stage, ret);
			/* Core immediately attempts Hibern8 exit on a POST error.
			 * Restore the clock first, or stop before that unsafe UIC. */
			if (lya_pm_ref_restore(p))
				panic("LYA UFS suspend rollback refclk unconfirmed; refusing UIC recovery");
			p->pm_prepared = false;
			p->pm_disabled = true;
			goto out;
		}
		p->pm_suspended = true;
		p->pm_prepared = false;
		dev_info(p->dev, "UFS system suspend: sleep/Hibern8, PHY refclk gated; VCC/SoC clocks held\n");
	} else {
		ret = -EINVAL;
	}
out:
	if (ret)
		dev_err(p->dev, "UFS system suspend status=%u stage=%s failed: %d\n", status, stage, ret);
	mutex_unlock(&p->lock);
	return ret;
}

static int lya_platform_resume(struct ufs_hba *hba, enum ufs_pm_op op)
{
	struct lya_ufs_platform *p = ufshcd_get_variant(hba);
	int ret;

	if (!p->experimental_pm || op != UFS_SYSTEM_PM)
		return -EOPNOTSUPP;
	mutex_lock(&p->lock);
	ret = lya_pm_resources(p);
	if (ret)
		goto fatal;
	if (p->pm_suspended) {
		ret = lya_pm_ref_restore(p);
		if (ret)
			goto fatal;
		p->pm_suspended = false;
		dev_info(p->dev, "UFS system resume: PHY refclk verified before Hibern8 exit\n");
	}
	p->pm_prepared = false;
	mutex_unlock(&p->lock);
	return 0;
fatal:
	/* Allowing SCSI queues to resume with an uncertain clock would risk
	 * persistent data. Match the existing unconfirmed-HCI-stop policy. */
	panic("LYA UFS resume refclk/resources unconfirmed (%d); retaining storage state", ret);
}

static DEFINE_SIMPLE_DEV_PM_OPS(lya_ufs_pm_ops, ufshcd_system_suspend,
			       ufshcd_system_resume);
