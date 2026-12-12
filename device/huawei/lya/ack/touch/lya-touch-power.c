// SPDX-License-Identifier: GPL-2.0-only
/* LYA touch LDO17/LDO29, sharing the existing secure SPMI PMIC device. */
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/property.h>
#include <linux/regmap.h>
#include <linux/regulator/driver.h>
#include <linux/spmi.h>

static bool lya_touch_power_register(struct device *dev, unsigned int reg)
{
	return reg == 0x26 || reg == 0x30 || reg == 0x69 || reg == 0x73;
}

static int lya_touch_power_read(void *context, unsigned int reg, unsigned int *value)
{
	struct spmi_device *pmic = context;
	u8 byte;
	int ret = spmi_ext_register_readl(pmic, reg, &byte, 1);

	if (!ret)
		*value = byte;
	return ret;
}

static int lya_touch_power_write(void *context, unsigned int reg, unsigned int value)
{
	struct spmi_device *pmic = context;
	u8 byte = value;

	return spmi_ext_register_writel(pmic, reg, &byte, 1);
}

static const struct regmap_config lya_touch_power_map = {
	.name = "lya-touch-supplies", .reg_bits = 16, .val_bits = 8,
	.max_register = 0x73, .cache_type = REGCACHE_NONE,
	.readable_reg = lya_touch_power_register, .writeable_reg = lya_touch_power_register,
	.reg_read = lya_touch_power_read, .reg_write = lya_touch_power_write,
};

static const unsigned int lya_touch_vcc[] = {
	2500000, 2600000, 2700000, 2800000, 3000000, 3100000, 3200000, 3300000,
};
static const unsigned int lya_touch_iovdd[] = {
	1500000, 1550000, 1600000, 1650000, 1700000, 1725000, 1750000, 1775000,
	1800000, 1825000, 1850000, 1875000, 1900000, 1925000, 1950000, 2000000,
};

static const struct regulator_ops lya_touch_power_ops = {
	.enable = regulator_enable_regmap, .disable = regulator_disable_regmap,
	.is_enabled = regulator_is_enabled_regmap,
	.list_voltage = regulator_list_voltage_table, .map_voltage = regulator_map_voltage_ascend,
	.get_voltage_sel = regulator_get_voltage_sel_regmap,
	.set_voltage_sel = regulator_set_voltage_sel_regmap,
};

static const struct regulator_desc lya_touch_rails[] = {
	{ .name = "lya-touch-ldo17", .of_match = "ldo17", .regulators_node = "regulators",
	  .id = 17, .type = REGULATOR_VOLTAGE, .owner = THIS_MODULE,
	  .ops = &lya_touch_power_ops, .volt_table = lya_touch_vcc,
	  .n_voltages = ARRAY_SIZE(lya_touch_vcc), .enable_reg = 0x26, .enable_mask = 1,
	  .vsel_reg = 0x69, .vsel_mask = 7, .enable_time = 120, .off_on_delay = 20000 },
	{ .name = "lya-touch-ldo29", .of_match = "ldo29", .regulators_node = "regulators",
	  .id = 29, .type = REGULATOR_VOLTAGE, .owner = THIS_MODULE,
	  .ops = &lya_touch_power_ops, .volt_table = lya_touch_iovdd,
	  .n_voltages = ARRAY_SIZE(lya_touch_iovdd), .enable_reg = 0x30, .enable_mask = 1,
	  .vsel_reg = 0x73, .vsel_mask = 15, .enable_time = 120, .off_on_delay = 20000 },
};

static void lya_touch_put_pmic(void *data)
{
	struct spmi_device *pmic = data;

	put_device(&pmic->dev);
}

static int lya_touch_power_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct device_node *np;
	struct spmi_device *pmic;
	struct regulator_config config = { .dev = dev };
	struct regmap *map;
	unsigned int i;
	bool valid;
	int ret;

	if (!of_machine_is_compatible("huawei,lya") ||
	    !device_property_read_bool(dev, "huawei,enable-touch-power"))
		return -EINVAL;
	np = of_parse_phandle(dev->of_node, "hisilicon,pmic", 0);
	if (!np)
		return -EINVAL;
	valid = of_device_is_compatible(np, "hisilicon,hi6421v700-lya-usb-ufs-active");
	pmic = valid ? spmi_find_device_by_of_node(np) : NULL;
	of_node_put(np);
	if (!valid)
		return -EINVAL;
	if (!pmic)
		return -EPROBE_DEFER;
	ret = devm_add_action_or_reset(dev, lya_touch_put_pmic, pmic);
	if (ret)
		return ret;
	if (pmic->usid != 9 || !device_property_read_bool(&pmic->ctrl->dev, "hisilicon,allow-writes"))
		return -EPERM;
	if (!device_is_bound(&pmic->dev))
		return -EPROBE_DEFER;
	if (!device_link_add(dev, &pmic->dev, DL_FLAG_AUTOREMOVE_CONSUMER))
		return -ENOMEM;
	map = devm_regmap_init(dev, NULL, pmic, &lya_touch_power_map);
	if (IS_ERR(map))
		return PTR_ERR(map);
	config.regmap = map;
	for (i = 0; i < ARRAY_SIZE(lya_touch_rails); i++) {
		struct regulator_dev *rdev = devm_regulator_register(dev, &lya_touch_rails[i], &config);

		if (IS_ERR(rdev))
			return PTR_ERR(rdev);
	}
	dev_info(dev, "Hi6421V700 LDO17/LDO29 touch supplies registered\n");
	return 0;
}

static const struct of_device_id lya_touch_power_match[] = {
	{ .compatible = "huawei,lya-touch-power" }, { }
};
MODULE_DEVICE_TABLE(of, lya_touch_power_match);
static struct platform_driver lya_touch_power_driver = {
	.probe = lya_touch_power_probe,
	.driver = { .name = "lya-touch-power", .of_match_table = lya_touch_power_match,
		    .suppress_bind_attrs = true },
};
builtin_platform_driver(lya_touch_power_driver);
MODULE_LICENSE("GPL");
