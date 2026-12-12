// SPDX-License-Identifier: GPL-2.0-only
/* Joint USB/UFS supplies, with separately opted-in exclusive UFS control. */
#include <linux/module.h>
#include <linux/of.h>
#include <linux/property.h>
#include <linux/regmap.h>
#include <linux/regulator/driver.h>
#include <linux/spmi.h>

struct lya_adopt_rail {
	unsigned int id, ctrl, vsel, mask, selector, microvolt;
};
static const struct lya_adopt_rail rails[] = {
	{15, 0x24, 0x67, 0xf, 14, 2950000},
	{23, 0x2a, 0x6d, 7, 6, 3200000},
};

static bool joint_readable(struct device *dev, unsigned int reg)
{
	return reg == 0x24 || reg == 0x67 || reg == 0x2a || reg == 0x6d;
}

static bool joint_writeable(struct device *dev, unsigned int reg)
{
	return false;
}

static const struct regmap_config joint_map = {
	.name = "lya-usb-ufs-adopt",
	.reg_bits = 16, .val_bits = 8, .max_register = 0x6d,
	.readable_reg = joint_readable, .writeable_reg = joint_writeable,
	.cache_type = REGCACHE_NONE,
};

static bool active_readable(struct device *dev, unsigned int reg)
{
	return joint_readable(dev, reg) || reg == 0x43 || reg == 0x2e3;
}

static bool active_writeable(struct device *dev, unsigned int reg)
{
	/* LDO23 and both voltage selectors remain read-only. */
	return reg == 0x24 || reg == 0x43 || reg == 0x2e3;
}

static const struct regmap_config active_map = {
	.name = "lya-usb-ufs-active",
	.reg_bits = 16, .val_bits = 8, .max_register = 0x2e3,
	.readable_reg = active_readable, .writeable_reg = active_writeable,
	.cache_type = REGCACHE_NONE,
};

static const struct lya_adopt_rail *find_rail(unsigned int id)
{
	unsigned int i;

	for (i = 0; i < ARRAY_SIZE(rails); i++)
		if (rails[i].id == id)
			return &rails[i];
	return NULL;
}

static int rail_enabled(struct regulator_dev *rdev)
{
	const struct lya_adopt_rail *rail = find_rail(rdev_get_id(rdev));
	unsigned int value;
	int ret;

	if (!rail)
		return -EINVAL;
	ret = regmap_read(rdev_get_regmap(rdev), rail->ctrl, &value);
	return ret ? ret : !!(value & 1);
}

static int rail_voltage(struct regulator_dev *rdev)
{
	const struct lya_adopt_rail *rail = find_rail(rdev_get_id(rdev));
	struct regmap *map = rdev_get_regmap(rdev);
	unsigned int value;
	int ret;

	if (!rail)
		return -EINVAL;
	ret = rail_enabled(rdev);
	if (ret <= 0)
		return ret ? ret : -ENODEV;
	ret = regmap_read(map, rail->vsel, &value);
	if (ret)
		return ret;
	if ((value & rail->mask) != rail->selector)
		return -ERANGE;
	return rail->microvolt;
}

static const struct regulator_ops joint_ops = {
	.is_enabled = rail_enabled, .get_voltage = rail_voltage,
	.list_voltage = regulator_list_voltage_linear,
};

static int vcc_set_enabled(struct regulator_dev *rdev, bool enabled)
{
	struct regmap *map = rdev_get_regmap(rdev);
	unsigned int selector, ctrl;
	int ret;

	if (rdev_get_id(rdev) != 15)
		return -EINVAL;
	ret = regmap_read(map, 0x67, &selector);
	if (ret)
		return ret;
	if ((selector & 0xf) != 14)
		return -ERANGE;
	/* The joint uncached regmap serializes Linux RMW users of this byte. */
	ret = regmap_update_bits(map, 0x24, 1, enabled ? 1 : 0);
	if (ret)
		return ret;
	ret = regmap_read(map, 0x24, &ctrl);
	return ret ? ret : (!!(ctrl & 1) == enabled ? 0 : -EIO);
}

static int vcc_enable(struct regulator_dev *rdev)
{
	return vcc_set_enabled(rdev, true);
}

static int vcc_disable(struct regulator_dev *rdev)
{
	return vcc_set_enabled(rdev, false);
}

static const struct regulator_ops vcc_active_ops = {
	.is_enabled = rail_enabled, .get_voltage = rail_voltage,
	.list_voltage = regulator_list_voltage_linear,
	.enable = vcc_enable, .disable = vcc_disable,
};

static const struct regulator_desc active_vcc_desc = {
	.name = "ldo15", .of_match = "ldo15", .regulators_node = "regulators",
	.id = 15, .type = REGULATOR_VOLTAGE, .owner = THIS_MODULE,
	.ops = &vcc_active_ops, .n_voltages = 1, .fixed_uV = 2950000, .min_uV = 2950000,
	.enable_time = 120, .off_on_delay = 20000,
};

static const struct regulator_desc descs[] = {
	{
		.name = "ldo15", .of_match = "ldo15", .regulators_node = "regulators",
		.id = 15, .type = REGULATOR_VOLTAGE, .owner = THIS_MODULE,
		.ops = &joint_ops, .n_voltages = 1, .fixed_uV = 2950000, .min_uV = 2950000,
	},
	{
		.name = "ldo23", .of_match = "ldo23", .regulators_node = "regulators",
		.id = 23, .type = REGULATOR_VOLTAGE, .owner = THIS_MODULE,
		.ops = &joint_ops, .n_voltages = 1, .fixed_uV = 3200000, .min_uV = 3200000,
	},
};

static int validate_rail_node(struct device_node *parent, unsigned int index)
{
	struct device_node *node = of_get_child_by_name(parent, descs[index].of_match);
	u32 minimum, maximum;
	bool valid;

	if (!node)
		return -EINVAL;
	valid = of_device_is_available(node) &&
		!of_property_read_u32(node, "regulator-min-microvolt", &minimum) &&
		!of_property_read_u32(node, "regulator-max-microvolt", &maximum) &&
		minimum == rails[index].microvolt && maximum == rails[index].microvolt &&
		of_property_read_bool(node, "regulator-always-on");
	of_node_put(node);
	return valid ? 0 : -EINVAL;
}

static int lya_joint_probe(struct spmi_device *sdev)
{
	struct device *dev = &sdev->dev;
	struct regulator_config config = { .dev = dev };
	struct device_node *nodes;
	struct regulator_dev *rdev;
	struct regmap *map;
	unsigned int i, ctrl, vsel;
	bool active;
	int ret;

	if (!of_machine_is_compatible("huawei,lya") || sdev->usid != 9 ||
	    !device_property_read_bool(dev, "hisilicon,adopt-enabled-ufs-usb"))
		return -EINVAL;
	active = of_device_is_compatible(dev->of_node, "hisilicon,hi6421v700-lya-usb-ufs-active");
	if (active && !device_property_read_bool(dev, "hisilicon,enable-ufs-power-control"))
		return -EINVAL;
	nodes = of_get_child_by_name(dev->of_node, "regulators");
	if (!nodes)
		return -EINVAL;
	for (i = 0; i < ARRAY_SIZE(rails); i++) {
		ret = validate_rail_node(nodes, i);
		if (ret)
			break;
	}
	of_node_put(nodes);
	if (ret)
		return ret;
	map = devm_regmap_init_spmi_ext(sdev, active ? &active_map : &joint_map);
	if (IS_ERR(map))
		return PTR_ERR(map);
	/* Validate both rails before exposing either one to consumers. */
	for (i = 0; i < ARRAY_SIZE(rails); i++) {
		ret = regmap_read(map, rails[i].ctrl, &ctrl);
		if (ret)
			return ret;
		ret = regmap_read(map, rails[i].vsel, &vsel);
		if (ret)
			return ret;
		if (!(ctrl & 1) || (vsel & rails[i].mask) != rails[i].selector)
			return dev_err_probe(dev, -ERANGE, "boot supply LDO%u differs\n", rails[i].id);
	}
	config.regmap = map;
	for (i = 0; i < ARRAY_SIZE(rails); i++) {
		rdev = devm_regulator_register(dev, active && i == 0 ? &active_vcc_desc : &descs[i], &config);
		if (IS_ERR(rdev))
			return PTR_ERR(rdev);
	}
	dev_info(dev, "LDO15 2.95V and LDO23 3.2V adopted; UFS control %s\n",
		 active ? "available to exclusive regulator owner" : "read-only");
	return 0;
}

static const struct of_device_id joint_match[] = {
	{ .compatible = "hisilicon,hi6421v700-lya-usb-ufs-active" },
	{ .compatible = "hisilicon,hi6421v700-lya-usb-ufs-adopt" }, {}
};
MODULE_DEVICE_TABLE(of, joint_match);
static struct spmi_driver lya_joint_driver = {
	.probe = lya_joint_probe,
	.driver = { .name = "hi6421v700-lya-usb-ufs-adopt", .of_match_table = joint_match,
		.suppress_bind_attrs = true },
};
module_spmi_driver(lya_joint_driver);
MODULE_DESCRIPTION("LYA shared USB/UFS rails with opt-in exclusive UFS control");
MODULE_LICENSE("GPL");
