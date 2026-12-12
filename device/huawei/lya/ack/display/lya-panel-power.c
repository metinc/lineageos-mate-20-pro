// SPDX-License-Identifier: GPL-2.0-only
/* Native BOE panel power owner; secure SPMI, regulator and GPIO interfaces. */
#include <linux/delay.h>
#include <linux/gpio/consumer.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/of_platform.h>
#include <linux/platform_device.h>
#include <linux/property.h>
#include <linux/regmap.h>
#include <linux/regulator/consumer.h>
#include <linux/regulator/driver.h>
#include <linux/spmi.h>
#include "lya-panel-power.h"
#include "lya-panel-power-core.h"

struct lya_panel_power {
	struct device *dev;
	struct regulator *iovcc, *vdd;
	struct gpio_desc *aod, *reset, *vci;
	struct lya_panel_power_io io;
	enum lya_panel_power_state state;
	bool claimed;
};

static bool panel_register(struct device *dev, unsigned int reg)
{
	return reg == 0x1b || reg == 0x2c || reg == 0x5e || reg == 0x6f;
}
static int panel_read(void *ctx, unsigned int reg, unsigned int *value)
{
	u8 byte;
	int ret = spmi_ext_register_readl(ctx, reg, &byte, 1);
	if (!ret)
		*value = byte;
	return ret;
}
static int panel_write(void *ctx, unsigned int reg, unsigned int value)
{
	u8 byte = value;
	return spmi_ext_register_writel(ctx, reg, &byte, 1);
}
static const struct regmap_config panel_map = {
	.name = "lya-panel-supplies", .reg_bits = 16, .val_bits = 8,
	.max_register = 0x6f, .cache_type = REGCACHE_NONE,
	.readable_reg = panel_register, .writeable_reg = panel_register,
	.reg_read = panel_read, .reg_write = panel_write,
};
static const unsigned int iovcc_volts[] = {
	1725000, 1750000, 1775000, 1800000, 1825000, 1850000, 1875000, 1900000,
};
static const unsigned int vdd_volts[] = {
	1100000, 1120000, 1140000, 1160000, 1180000, 1200000, 1210000, 1220000,
	1230000, 1240000, 1250000, 1260000, 1270000, 1280000, 1290000, 1300000,
};
static const struct regulator_ops panel_regulator_ops = {
	.enable = regulator_enable_regmap, .disable = regulator_disable_regmap,
	.is_enabled = regulator_is_enabled_regmap,
	.list_voltage = regulator_list_voltage_table, .map_voltage = regulator_map_voltage_ascend,
	.get_voltage_sel = regulator_get_voltage_sel_regmap,
	.set_voltage_sel = regulator_set_voltage_sel_regmap,
};
static const struct regulator_desc panel_rails[] = {
	{ .name = "lya-panel-ldo4", .of_match = "ldo4", .regulators_node = "regulators",
	  .id = 4, .type = REGULATOR_VOLTAGE, .owner = THIS_MODULE,
	  .ops = &panel_regulator_ops, .volt_table = iovcc_volts, .n_voltages = ARRAY_SIZE(iovcc_volts),
	  .enable_reg = 0x1b, .enable_mask = 1, .vsel_reg = 0x5e, .vsel_mask = 7,
	  .enable_time = 120, .off_on_delay = 20000 },
	{ .name = "lya-panel-ldo25", .of_match = "ldo25", .regulators_node = "regulators",
	  .id = 25, .type = REGULATOR_VOLTAGE, .owner = THIS_MODULE,
	  .ops = &panel_regulator_ops, .volt_table = vdd_volts, .n_voltages = ARRAY_SIZE(vdd_volts),
	  .enable_reg = 0x2c, .enable_mask = 1, .vsel_reg = 0x6f, .vsel_mask = 15,
	  .enable_time = 100, .off_on_delay = 20000 },
};
static int panel_set(void *ctx, unsigned int rail, unsigned int on)
{
	struct lya_panel_power *p = ctx;
	struct gpio_desc *gpio;
	struct regulator *reg;
	int ret;
	if (rail > LYA_PANEL_VDD || on > 1)
		return -EINVAL;
	if (rail == LYA_PANEL_IOVCC || rail == LYA_PANEL_VDD) {
		reg = rail == LYA_PANEL_IOVCC ? p->iovcc : p->vdd;
		ret = on ? regulator_enable(reg) : regulator_disable(reg);
		if (ret)
			return ret;
		ret = regulator_is_enabled(reg);
		if (ret < 0)
			return ret;
		return !!ret == !!on ? 0 : -EIO;
	}
	gpio = rail == LYA_PANEL_AOD ? p->aod : rail == LYA_PANEL_VCI ? p->vci : p->reset;
	gpiod_set_raw_value_cansleep(gpio, on);
	ret = gpiod_get_raw_value_cansleep(gpio);
	return ret < 0 ? ret : ret == (int)on ? 0 : -EIO;
}
static void panel_delay(void *ctx, unsigned int ms)
{
	(void)ctx;
	usleep_range(ms * 1000, ms * 1000 + 100);
}
int lya_panel_power_sleep_begin(struct lya_panel_power *p)
{
	const struct lya_panel_power_step aod = { LYA_PANEL_AOD, 1, 0 };
	return p ? lya_panel_power_sequence(&p->io, &p->state, &aod, 1) : 0;
}
EXPORT_SYMBOL_GPL(lya_panel_power_sleep_begin);
int lya_panel_power_off(struct lya_panel_power *p)
{
	int ret = p ? lya_panel_power_run(&p->io, &p->state, 0) : 0;
	if (p)
		dev_info(p->dev, "panel power off ret=%d state=%u\n", ret, p->state);
	return ret;
}
EXPORT_SYMBOL_GPL(lya_panel_power_off);
int lya_panel_power_on(struct lya_panel_power *p)
{
	int ret = p ? lya_panel_power_run(&p->io, &p->state, 1) : 0;
	if (p)
		dev_info(p->dev, "panel power on ret=%d state=%u\n", ret, p->state);
	return ret;
}
EXPORT_SYMBOL_GPL(lya_panel_power_on);
static void panel_put_device(void *data) { put_device(data); }
struct lya_panel_power *lya_panel_power_get(struct device *dev)
{
	struct device_node *np = of_parse_phandle(dev->of_node, "huawei,panel-power", 0);
	struct platform_device *pdev;
	struct lya_panel_power *p;
	int ret;
	if (!np)
		return NULL;
	pdev = of_find_device_by_node(np);
	of_node_put(np);
	if (!pdev)
		return ERR_PTR(-EPROBE_DEFER);
	p = platform_get_drvdata(pdev);
	if (!device_is_bound(&pdev->dev) || !p) {
		put_device(&pdev->dev);
		return ERR_PTR(-EPROBE_DEFER);
	}
	if (p->state == LYA_PANEL_POWER_FAULT) {
		put_device(&pdev->dev);
		return ERR_PTR(-EIO);
	}
	if (p->claimed) {
		put_device(&pdev->dev);
		return ERR_PTR(-EBUSY);
	}
	ret = devm_add_action_or_reset(dev, panel_put_device, &pdev->dev);
	if (ret)
		return ERR_PTR(ret);
	if (!device_link_add(dev, &pdev->dev, DL_FLAG_AUTOREMOVE_CONSUMER))
		return ERR_PTR(-ENOMEM);
	p->claimed = true;
	return p;
}
EXPORT_SYMBOL_GPL(lya_panel_power_get);
static int panel_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct device_node *np;
	struct spmi_device *pmic;
	struct lya_panel_power *p;
	struct regmap *map;
	struct regulator_config config = { .dev = dev };
	unsigned int i, value;
	int ret;
	if (!of_machine_is_compatible("huawei,lya"))
		return -ENODEV;
	p = devm_kzalloc(dev, sizeof(*p), GFP_KERNEL);
	if (!p)
		return -ENOMEM;
	p->dev = dev;
	p->aod = devm_gpiod_get(dev, "aod", GPIOD_ASIS);
	p->reset = devm_gpiod_get(dev, "reset", GPIOD_ASIS);
	p->vci = devm_gpiod_get(dev, "vci", GPIOD_ASIS);
	if (IS_ERR(p->aod) || IS_ERR(p->reset) || IS_ERR(p->vci))
		return dev_err_probe(dev, IS_ERR(p->aod) ? PTR_ERR(p->aod) :
			IS_ERR(p->reset) ? PTR_ERR(p->reset) : PTR_ERR(p->vci), "panel GPIO unavailable\n");
	/* Adopt output directions without glitching an inherited working panel. */
	if (gpiod_get_direction(p->aod) || gpiod_get_direction(p->reset) ||
	    gpiod_get_direction(p->vci) || gpiod_get_raw_value_cansleep(p->reset) != 1 ||
	    gpiod_get_raw_value_cansleep(p->vci) != 1)
		return dev_err_probe(dev, -ENODEV, "panel GPIO adoption rejected\n");
	np = of_parse_phandle(dev->of_node, "hisilicon,pmic", 0);
	if (!np)
		return -EINVAL;
	pmic = of_device_is_compatible(np, "hisilicon,hi6421v700-lya-usb-ufs-active") ?
		spmi_find_device_by_of_node(np) : NULL;
	of_node_put(np);
	if (!pmic)
		return -EPROBE_DEFER;
	ret = devm_add_action_or_reset(dev, panel_put_device, &pmic->dev);
	if (ret)
		return ret;
	if (pmic->usid != 9 || !device_property_read_bool(&pmic->ctrl->dev, "hisilicon,allow-writes"))
		return -EPERM;
	if (!device_is_bound(&pmic->dev))
		return -EPROBE_DEFER;
	if (!device_link_add(dev, &pmic->dev, DL_FLAG_AUTOREMOVE_CONSUMER))
		return -ENOMEM;
	map = devm_regmap_init(dev, NULL, pmic, &panel_map);
	if (IS_ERR(map))
		return PTR_ERR(map);
	/* Refuse mismatched inherited rails before regulator constraints can write. */
	for (i = 0; i < ARRAY_SIZE(panel_rails); i++) {
		ret = regmap_read(map, panel_rails[i].enable_reg, &value);
		if (ret || !(value & 1))
			return ret ?: -ENODEV;
		ret = regmap_read(map, panel_rails[i].vsel_reg, &value);
		if (ret || (value & panel_rails[i].vsel_mask) != (i ? 10 : 5))
			return ret ?: -ERANGE;
	}
	config.regmap = map;
	for (i = 0; i < ARRAY_SIZE(panel_rails); i++) {
		struct regulator_dev *r = devm_regulator_register(dev, &panel_rails[i], &config);
		if (IS_ERR(r))
			return PTR_ERR(r);
	}
	/* Exclusive get adopts one enable vote for an already-enabled rail.
	 * Keep these handles for this built-in owner's lifetime. If claiming the
	 * second rail fails, keep the first pinned rather than switch off DDIC.
	 */
	p->iovcc = regulator_get_exclusive(dev, "iovcc");
	if (IS_ERR(p->iovcc))
		goto failed_claim;
	p->vdd = regulator_get_exclusive(dev, "vdd");
	if (IS_ERR(p->vdd))
		goto failed_claim;
	p->state = LYA_PANEL_ON;
	p->io = (struct lya_panel_power_io) { p, panel_set, panel_delay };
	platform_set_drvdata(pdev, p);
	dev_info(dev, "BOE LDO4/LDO25 and GPIO0/54/180 adopted; votes held\n");
	return 0;
failed_claim:
	/* Keep the registered providers and any acquired vote alive. Returning
	 * a probe error would free their devres underneath a pinned handle. */
	p->state = LYA_PANEL_POWER_FAULT;
	platform_set_drvdata(pdev, p);
	dev_err(dev, "panel supply claim failed; owner faulted, acquired votes retained\n");
	return 0;
}
static const struct of_device_id panel_match[] = {
	{ .compatible = "huawei,lya-panel-power" }, { }
};
MODULE_DEVICE_TABLE(of, panel_match);
static struct platform_driver panel_driver = {
	.probe = panel_probe,
	.driver = { .name = "lya-panel-power", .of_match_table = panel_match, .suppress_bind_attrs = true },
};
builtin_platform_driver(panel_driver);
MODULE_LICENSE("GPL");
