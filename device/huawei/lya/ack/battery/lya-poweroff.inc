/* SPDX-License-Identifier: GPL-2.0-only */
/* Kirin980 SCPERCTRL7 bit 15 and the corresponding high-word write mask. */
#define LYA_POWERHOLD_PROTECT	BIT(15)
#define LYA_POWERHOLD_MASK	BIT(31)

struct lya_poweroff {
	void __iomem *protect;
	struct gpio_desc *hold;
};

static int lya_set_reboot_reason(u8 reason)
{
	int ret;

	ret = lya_pmic_call(LYA_PMIC_READ, 0);
	if (ret < 0 || ret > 0xff)
		return ret < 0 ? ret : -EIO;
	ret = lya_pmic_call(LYA_PMIC_WRITE, reason);
	if (ret)
		return ret < 0 ? ret : -EIO;
	ret = lya_pmic_call(LYA_PMIC_READ, 0);
	if (ret != reason)
		return ret < 0 ? ret : -EIO;
	return 0;
}

static int lya_poweroff(struct sys_off_data *data)
{
	struct lya_poweroff *poweroff = data->cb_data;
	int ret;

	ret = lya_set_reboot_reason(0x00); /* AP_S_COLDBOOT */
	if (ret)
		pr_emerg("LYA: failed to mark cold power-off (%d)\n", ret);

	/* Zero the protection bit, leaving every other write mask clear. */
	writel(LYA_POWERHOLD_MASK, poweroff->protect);
	if (readl(poweroff->protect) & LYA_POWERHOLD_PROTECT) {
		pr_emerg("LYA: POWER_HOLD protection did not clear\n");
	} else {
		pr_emerg("LYA: releasing POWER_HOLD\n");
		ret = gpiod_direction_output(poweroff->hold, 1);
		if (ret)
			pr_emerg("LYA: POWER_HOLD GPIO failed (%d)\n", ret);
		else
			mdelay(1000);
	}

	pr_emerg("LYA: power-off did not complete, restarting for charging\n");
	machine_restart("chargereboot");
	return NOTIFY_DONE;
}

static int lya_poweroff_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct lya_poweroff *poweroff;

	poweroff = devm_kzalloc(dev, sizeof(*poweroff), GFP_KERNEL);
	if (!poweroff)
		return -ENOMEM;
	poweroff->protect = devm_platform_ioremap_resource(pdev, 0);
	if (IS_ERR(poweroff->protect))
		return PTR_ERR(poweroff->protect);
	poweroff->hold = devm_gpiod_get(dev, "powerhold", GPIOD_ASIS);
	if (IS_ERR(poweroff->hold))
		return dev_err_probe(dev, PTR_ERR(poweroff->hold), "POWER_HOLD GPIO unavailable\n");
	if (!gpiod_is_active_low(poweroff->hold) || gpiod_cansleep(poweroff->hold))
		return dev_err_probe(dev, -EINVAL, "POWER_HOLD requires an active-low atomic GPIO\n");

	return devm_register_sys_off_handler(dev, SYS_OFF_MODE_POWER_OFF,
					     SYS_OFF_PRIO_HIGH, lya_poweroff, poweroff);
}
