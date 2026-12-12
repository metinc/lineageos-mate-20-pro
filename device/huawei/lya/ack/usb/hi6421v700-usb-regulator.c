// SPDX-License-Identifier: GPL-2.0-only
/* LYA USB supply only: V700 LDO23, not the incompatible V600 register table. */
#include <linux/module.h>
#include <linux/of.h>
#include <linux/property.h>
#include <linux/regmap.h>
#include <linux/regulator/driver.h>
#include <linux/spmi.h>

#define HI6421V700_LYA_SID	9
#define HI6421V700_LDO23_CTRL	0x2a
#define HI6421V700_LDO23_ENABLE	0x01
#define HI6421V700_LDO23_VSEL	0x6d
#define HI6421V700_LDO23_VMASK	0x07

static const unsigned int hi6421v700_ldo23_voltages[] = {
	2500000, 2600000, 2700000, 2800000,
	3000000, 3100000, 3200000, 3300000,
};

static bool hi6421v700_usb_register(struct device *dev, unsigned int reg)
{
	return reg == HI6421V700_LDO23_CTRL || reg == HI6421V700_LDO23_VSEL;
}

static const struct regmap_config hi6421v700_usb_regmap = {
	.reg_bits = 16,
	.val_bits = 8,
	.max_register = HI6421V700_LDO23_VSEL,
	.readable_reg = hi6421v700_usb_register,
	.writeable_reg = hi6421v700_usb_register,
	.cache_type = REGCACHE_NONE,
};

/* Generic regmap RMW preserves CTRL eco bit4 and unrelated VSEL bits. */
static const struct regulator_ops hi6421v700_usb_ops = {
	.enable = regulator_enable_regmap,
	.disable = regulator_disable_regmap,
	.is_enabled = regulator_is_enabled_regmap,
	.list_voltage = regulator_list_voltage_table,
	.map_voltage = regulator_map_voltage_ascend,
	.get_voltage_sel = regulator_get_voltage_sel_regmap,
	.set_voltage_sel = regulator_set_voltage_sel_regmap,
};

static const struct regulator_desc hi6421v700_usb_desc = {
	.name = "ldo23",
	.of_match = "ldo23",
	.regulators_node = "regulators",
	.id = 23,
	.type = REGULATOR_VOLTAGE,
	.owner = THIS_MODULE,
	.ops = &hi6421v700_usb_ops,
	.volt_table = hi6421v700_ldo23_voltages,
	.n_voltages = ARRAY_SIZE(hi6421v700_ldo23_voltages),
	.enable_reg = HI6421V700_LDO23_CTRL,
	.enable_mask = HI6421V700_LDO23_ENABLE,
	.vsel_reg = HI6421V700_LDO23_VSEL,
	.vsel_mask = HI6421V700_LDO23_VMASK,
	.enable_time = 120,
	.off_on_delay = 20000,
};

static int hi6421v700_usb_probe(struct spmi_device *sdev)
{
	struct device *dev = &sdev->dev;
	struct regulator_config config = { .dev = dev };
	struct regulator_dev *rdev;
	struct regmap *regmap;
	unsigned int ctrl, vsel;
	int ret;

	/* This is the measured LYA PMIC identity, not arbitrary V700 discovery. */
	if (sdev->usid != HI6421V700_LYA_SID)
		return dev_err_probe(dev, -EINVAL, "LYA PMIC requires SPMI SID9\n");
	regmap = devm_regmap_init_spmi_ext(sdev, &hi6421v700_usb_regmap);
	if (IS_ERR(regmap))
		return dev_err_probe(dev, PTR_ERR(regmap), "cannot create PMIC register map\n");
	ret = regmap_read(regmap, HI6421V700_LDO23_CTRL, &ctrl);
	if (ret)
		return dev_err_probe(dev, ret, "cannot read LDO23 control\n");
	ret = regmap_read(regmap, HI6421V700_LDO23_VSEL, &vsel);
	if (ret)
		return dev_err_probe(dev, ret, "cannot read LDO23 voltage\n");
	dev_info(dev, "LDO23 ctrl=%#x vsel=%#x enabled=%u voltage=%uuV\n",
		 ctrl, vsel, !!(ctrl & HI6421V700_LDO23_ENABLE),
		 hi6421v700_ldo23_voltages[vsel & HI6421V700_LDO23_VMASK]);

	/*
	 * Registration itself can apply constraints or later disable an unused
	 * supply. The first observation must not enter the regulator core at all.
	 */
	if (device_property_read_bool(dev, "hisilicon,observe-only")) {
		dev_info(dev, "observation only; regulator not registered\n");
		return 0;
	}
	if (!device_property_read_bool(&sdev->ctrl->dev, "hisilicon,allow-writes"))
		return dev_err_probe(dev, -EPERM, "regulator requires explicitly enabled writes\n");
	config.regmap = regmap;
	rdev = devm_regulator_register(dev, &hi6421v700_usb_desc, &config);
	return PTR_ERR_OR_ZERO(rdev);
}

static const struct of_device_id hi6421v700_usb_match[] = {
	{ .compatible = "hisilicon,hi6421v700-usb-regulator" },
	{ }
};
MODULE_DEVICE_TABLE(of, hi6421v700_usb_match);

static struct spmi_driver hi6421v700_usb_driver = {
	.probe = hi6421v700_usb_probe,
	.driver = {
		.name = "hi6421v700-usb-regulator",
		.of_match_table = hi6421v700_usb_match,
	},
};
module_spmi_driver(hi6421v700_usb_driver);

MODULE_DESCRIPTION("LYA Hi6421v700 LDO23 USB supply");
MODULE_LICENSE("GPL");
