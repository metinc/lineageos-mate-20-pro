// SPDX-License-Identifier: GPL-2.0-only
/* Camera supplies on the main Hi6421V700 PMIC. */
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/property.h>
#include <linux/regmap.h>
#include <linux/regulator/driver.h>
#include <linux/spmi.h>

#define LDO21_CTRL		0x28
#define LDO21_ENABLE		BIT(0)
#define LDO21_VSEL		0x6b
#define LDO21_VSEL_MASK		0xf
#define LDO38_CTRL		0x37
#define LDO38_VSEL		0x7a

static const unsigned int ldo21_voltages[] = {
	1500000, 1550000, 1600000, 1650000,
	1700000, 1725000, 1750000, 1775000,
	1800000, 1825000, 1850000, 1875000,
	1900000, 1925000, 1950000, 2000000,
};

static bool lya_iovdd_register(struct device *dev, unsigned int reg)
{
	return reg == LDO21_CTRL || reg == LDO21_VSEL ||
	       reg == LDO38_CTRL || reg == LDO38_VSEL;
}

static int lya_iovdd_read(void *context, unsigned int reg, unsigned int *value)
{
	u8 byte;
	int ret;

	ret = spmi_ext_register_readl(context, reg, &byte, 1);
	if (!ret)
		*value = byte;
	return ret;
}

static int lya_iovdd_write(void *context, unsigned int reg, unsigned int value)
{
	u8 byte = value;

	return spmi_ext_register_writel(context, reg, &byte, 1);
}

static const struct regmap_config lya_iovdd_map = {
	.name = "lya-camera-iovdd",
	.reg_bits = 16,
	.val_bits = 8,
	.max_register = LDO38_VSEL,
	.readable_reg = lya_iovdd_register,
	.writeable_reg = lya_iovdd_register,
	.reg_read = lya_iovdd_read,
	.reg_write = lya_iovdd_write,
};

static const struct regulator_ops lya_iovdd_ops = {
	.enable = regulator_enable_regmap,
	.disable = regulator_disable_regmap,
	.is_enabled = regulator_is_enabled_regmap,
	.list_voltage = regulator_list_voltage_table,
	.map_voltage = regulator_map_voltage_ascend,
	.get_voltage_sel = regulator_get_voltage_sel_regmap,
	.set_voltage_sel = regulator_set_voltage_sel_regmap,
};

static const struct regulator_desc lya_iovdd_desc = {
	.name = "hi6421v700-camera-ldo21",
	.of_match = "camera-iovdd",
	.type = REGULATOR_VOLTAGE,
	.owner = THIS_MODULE,
	.ops = &lya_iovdd_ops,
	.n_voltages = ARRAY_SIZE(ldo21_voltages),
	.volt_table = ldo21_voltages,
	.enable_reg = LDO21_CTRL,
	.enable_mask = LDO21_ENABLE,
	.vsel_reg = LDO21_VSEL,
	.vsel_mask = LDO21_VSEL_MASK,
	.enable_time = 120,
	.off_on_delay = 20000,
};

static const unsigned int ldo38_voltages[] = {
	1100000, 1115000, 1130000, 1145000, 1160000, 1175000, 1190000, 1205000,
	1220000, 1235000, 1250000, 1265000, 1280000, 1295000, 1310000, 1325000,
};

static const struct regulator_desc lya_tele_dvdd_desc = {
	.name = "hi6421v700-camera-ldo38",
	.of_match = "camera-tele-dvdd",
	.type = REGULATOR_VOLTAGE,
	.owner = THIS_MODULE,
	.ops = &lya_iovdd_ops,
	.n_voltages = ARRAY_SIZE(ldo38_voltages),
	.volt_table = ldo38_voltages,
	.enable_reg = LDO38_CTRL,
	.enable_mask = BIT(0),
	.vsel_reg = LDO38_VSEL,
	.vsel_mask = 0xf,
	.enable_time = 120,
	.off_on_delay = 20000,
};

static void lya_iovdd_put_device(void *data)
{
	put_device(data);
}

static int lya_iovdd_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	const struct regulator_desc *desc = device_get_match_data(dev);
	struct regulator_config config = { .dev = dev };
	struct device_node *node;
	struct spmi_device *pmic;
	struct regulator_dev *rdev;
	unsigned int ctrl, selector;
	int ret;

	node = of_parse_phandle(dev->of_node, "hisilicon,pmic", 0);
	if (!node)
		return -EINVAL;
	pmic = spmi_find_device_by_of_node(node);
	of_node_put(node);
	if (!pmic)
		return -EPROBE_DEFER;
	ret = devm_add_action_or_reset(dev, lya_iovdd_put_device, &pmic->dev);
	if (ret)
		return ret;
	if (pmic->usid != 9 ||
	    !device_property_read_bool(&pmic->ctrl->dev, "hisilicon,allow-writes"))
		return -EPERM;
	if (!device_is_bound(&pmic->dev))
		return -EPROBE_DEFER;
	if (!device_link_add(dev, &pmic->dev, DL_FLAG_AUTOREMOVE_CONSUMER))
		return -ENOMEM;

	config.regmap = devm_regmap_init(dev, NULL, pmic, &lya_iovdd_map);
	if (IS_ERR(config.regmap))
		return PTR_ERR(config.regmap);
	ret = regmap_read(config.regmap, desc->enable_reg, &ctrl);
	if (ret)
		return ret;
	ret = regmap_read(config.regmap, desc->vsel_reg, &selector);
	if (ret)
		return ret;
	if (ctrl & desc->enable_mask)
		return dev_err_probe(dev, -ERANGE, "unexpected %s ctrl=%#x vsel=%#x\n",
				     desc->name, ctrl, selector);

	rdev = devm_regulator_register(dev, desc, &config);
	if (IS_ERR(rdev))
		return PTR_ERR(rdev);
	dev_info(dev, "%s ctrl=%#x vsel=%#x, %u uV disabled\n", desc->name, ctrl, selector,
		 desc->volt_table[selector & desc->vsel_mask]);
	return 0;
}

static const struct of_device_id lya_iovdd_match[] = {
	{ .compatible = "huawei,lya-camera-iovdd", .data = &lya_iovdd_desc },
	{ .compatible = "huawei,lya-camera-tele-dvdd", .data = &lya_tele_dvdd_desc },
	{ }
};
MODULE_DEVICE_TABLE(of, lya_iovdd_match);

static struct platform_driver lya_iovdd_driver = {
	.probe = lya_iovdd_probe,
	.driver = {
		.name = "lya-camera-iovdd",
		.of_match_table = lya_iovdd_match,
	},
};
module_platform_driver(lya_iovdd_driver);
MODULE_DESCRIPTION("Huawei LYA camera PMIC supplies");
MODULE_LICENSE("GPL");
