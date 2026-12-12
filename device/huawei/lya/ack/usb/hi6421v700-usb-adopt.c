// SPDX-License-Identifier: GPL-2.0-only
/* Observe/adopt the boot-enabled LDO23 supply; never change PMIC registers. */
#include <linux/module.h>
#include <linux/of.h>
#include <linux/property.h>
#include <linux/regmap.h>
#include <linux/regulator/driver.h>
#include <linux/spmi.h>

#define LYA_LDO23_CTRL 0x2a
#define LYA_LDO23_VSEL 0x6d
#define LYA_LDO23_UV 3200000

static bool lya_adopt_readable(struct device *dev, unsigned int reg)
{
	return reg == LYA_LDO23_CTRL || reg == LYA_LDO23_VSEL;
}

static bool lya_adopt_writeable(struct device *dev, unsigned int reg)
{
	return false;
}

static const struct regmap_config lya_adopt_map = {
	.reg_bits = 16,
	.val_bits = 8,
	.max_register = LYA_LDO23_VSEL,
	.readable_reg = lya_adopt_readable,
	.writeable_reg = lya_adopt_writeable,
	.cache_type = REGCACHE_NONE,
};

static int lya_adopt_enabled(struct regulator_dev *rdev)
{
	unsigned int value;
	int ret = regmap_read(rdev_get_regmap(rdev), LYA_LDO23_CTRL, &value);

	return ret ? ret : !!(value & 1);
}

static int lya_adopt_voltage(struct regulator_dev *rdev)
{
	unsigned int value;
	int ret;

	/* The regulator core may cache is_enabled for an always-on consumer. */
	ret = regmap_read(rdev_get_regmap(rdev), LYA_LDO23_CTRL, &value);
	if (ret)
		return ret;
	if (!(value & 1))
		return -ENODEV;
	ret = regmap_read(rdev_get_regmap(rdev), LYA_LDO23_VSEL, &value);

	if (ret)
		return ret;
	return (value & 7) == 6 ? LYA_LDO23_UV : -EINVAL;
}

static const struct regulator_ops lya_adopt_ops = {
	.is_enabled = lya_adopt_enabled,
	.get_voltage = lya_adopt_voltage,
	.list_voltage = regulator_list_voltage_linear,
};

static const struct regulator_desc lya_adopt_desc = {
	.name = "ldo23",
	.of_match = "ldo23",
	.regulators_node = "regulators",
	.id = 23,
	.type = REGULATOR_VOLTAGE,
	.owner = THIS_MODULE,
	.ops = &lya_adopt_ops,
	.n_voltages = 1,
	.fixed_uV = LYA_LDO23_UV,
	.min_uV = LYA_LDO23_UV,
};

static int lya_ldo23_adopt_probe(struct spmi_device *sdev)
{
	struct device *dev = &sdev->dev;
	struct regulator_config config = { .dev = dev };
	struct device_node *regulators, *node;
	struct regulator_dev *rdev;
	struct regmap *map;
	unsigned int ctrl, vsel, minimum, maximum;
	bool valid;
	int ret;

	if (!of_machine_is_compatible("huawei,lya") || sdev->usid != 9 ||
	    !device_property_read_bool(dev, "hisilicon,adopt-enabled-ldo23"))
		return -EINVAL;
	regulators = of_get_child_by_name(dev->of_node, "regulators");
	if (!regulators)
		return -EINVAL;
	node = of_get_child_by_name(regulators, "ldo23");
	of_node_put(regulators);
	if (!node)
		return -EINVAL;
	valid = !of_property_read_u32(node, "regulator-min-microvolt", &minimum) &&
		!of_property_read_u32(node, "regulator-max-microvolt", &maximum) &&
		minimum == LYA_LDO23_UV && maximum == LYA_LDO23_UV &&
		of_property_read_bool(node, "regulator-always-on");
	of_node_put(node);
	if (!valid)
		return dev_err_probe(dev, -EINVAL, "adoption requires fixed always-on3.2V\n");
	map = devm_regmap_init_spmi_ext(sdev, &lya_adopt_map);
	if (IS_ERR(map))
		return PTR_ERR(map);
	ret = regmap_read(map, LYA_LDO23_CTRL, &ctrl);
	if (ret)
		return ret;
	ret = regmap_read(map, LYA_LDO23_VSEL, &vsel);
	if (ret)
		return ret;
	if (!(ctrl & 1) || (vsel & 7) != 6)
		return dev_err_probe(dev, -EINVAL, "LDO23 is not already enabled at3.2V\n");
	config.regmap = map;
	rdev = devm_regulator_register(dev, &lya_adopt_desc, &config);
	if (IS_ERR(rdev))
		return PTR_ERR(rdev);
	dev_info(dev, "LDO23 adopted: ctrl=%#x vsel=%#x; no PMIC write operations\n",
		 ctrl, vsel);
	return 0;
}

static const struct of_device_id lya_adopt_match[] = {
	{ .compatible = "hisilicon,hi6421v700-usb-ldo23-adopt" },
	{ }
};
MODULE_DEVICE_TABLE(of, lya_adopt_match);

static struct spmi_driver lya_adopt_driver = {
	.probe = lya_ldo23_adopt_probe,
	.driver = {
		.name = "hi6421v700-usb-ldo23-adopt",
		.of_match_table = lya_adopt_match,
		.suppress_bind_attrs = true,
	},
};
module_spmi_driver(lya_adopt_driver);

MODULE_DESCRIPTION("Read-only adoption of LYA's boot-enabled USB analog supply");
MODULE_LICENSE("GPL");
