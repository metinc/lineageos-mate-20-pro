// SPDX-License-Identifier: GPL-2.0-only
/*
 * Read-only Hi6421V700 Coul observation for LYA bring-up.
 * Register addresses: official HarmonyOS4 Kirin980 pmic_interface.h.
 * Conversions: pmic6xxx_coul.c, CONFIG_COUL_PMIC6X21V700 branch.
 * No counter/ADC reset, IRQ clearing, calibration write, or charging control.
 * This is deliberately not a power_supply until live SOC/status are supported.
 */
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/spmi.h>
#include <linux/sysfs.h>

#include "lya-coul-v700.h"

struct lya_coul_observer {
	struct spmi_device *pmic;
	struct lya_coul_calibration calibration;
};

static bool lya_coul_read_allowed(u16 address, size_t length)
{
	return ((address == 0x4034 || address == 0x4037) && length == 3) ||
		((address == 0x400d || address == 0x4012) && length == 5) ||
		((address == 0x4017 || address == 0x401b) && length == 4) ||
		((address == 0x2f8 || address == 0x2fa) && length == 2) ||
		((address == 0x2f7 || address == 0x2fd) && length == 1) ||
		((address == 0x2fc || address == 0x006) && length == 1);
}

static int lya_coul_read(struct spmi_device *pmic, u16 address, size_t length, u64 *value)
{
	u8 first[5], second[5];
	unsigned int attempt, i;
	u64 result;
	int ret;

	if (!lya_coul_read_allowed(address, length))
		return -EINVAL;
	/* The secure SPMI controller reads bytewise. Require matching consecutive
	 * snapshots rather than accepting a torn ADC/counter across an update.
	 */
	for (attempt = 0; attempt < 3; attempt++) {
		ret = spmi_ext_register_readl(pmic, address, first, length);
		if (ret)
			return ret;
		ret = spmi_ext_register_readl(pmic, address, second, length);
		if (ret)
			return ret;
		if (memcmp(first, second, length))
			continue;
		result = 0;
		for (i = 0; i < length; i++)
			result |= (u64)second[i] << (i * 8);
		*value = result;
		return 0;
	}
	return -EAGAIN;
}

static ssize_t sample_show(struct device *dev, struct device_attribute *attr, char *buf)
{
	struct lya_coul_observer *o = dev_get_drvdata(dev);
	u64 voltage, raw_current, in, out, saved_soc;
	int uv, ua, ret;

	ret = lya_coul_read(o->pmic, 0x4037, 3, &voltage);
	if (ret)
		return ret;
	ret = lya_coul_read(o->pmic, 0x4034, 3, &raw_current);
	if (ret)
		return ret;
	ret = lya_coul_v700_convert(voltage, &o->calibration, false, &uv);
	if (ret)
		return ret;
	ret = lya_coul_v700_convert(raw_current, &o->calibration, true, &ua);
	if (ret)
		return ret;
	if (uv < 2500000 || uv > 5000000 || ua < -30000000 || ua > 30000000)
		return -ERANGE;
	ret = lya_coul_read(o->pmic, 0x4012, 5, &in);
	if (ret)
		return ret;
	ret = lya_coul_read(o->pmic, 0x400d, 5, &out);
	if (ret)
		return ret;
	ret = lya_coul_read(o->pmic, 0x2fc, 1, &saved_soc);
	if (ret)
		return ret;
	return sysfs_emit(buf, "voltage_uv=%d current_out_ua=%d voltage_raw=%llu current_raw=%llu cc_in_raw=%llu cc_out_raw=%llu saved_soc_raw=%llu\n",
			 uv, ua, voltage, raw_current, in, out, saved_soc);
}
static DEVICE_ATTR_RO(sample);

/* Saved OCV is the integration anchor, not the present terminal voltage.
 * Keep this diagnostic until profile selection and usable capacity are ported.
 * Do not clear counters or rewrite the stock gauge's saved anchor.
 */
static ssize_t charge_anchor_show(struct device *dev, struct device_attribute *attr,
				 char *buf)
{
	struct lya_coul_observer *o = dev_get_drvdata(dev);
	const u16 addresses[] = { 0x2f8, 0x2fa, 0x2f7, 0x2fd,
		0x4012, 0x400d, 0x4017, 0x401b };
	const u8 lengths[] = { 2, 2, 1, 1, 5, 5, 4, 4 };
	u64 values[8], check;
	int i, ret, ocv_uv, net_uah;

	for (i = 0; i < ARRAY_SIZE(addresses); i++) {
		ret = lya_coul_read(o->pmic, addresses[i], lengths[i], &values[i]);
		if (ret)
			return ret;
	}
	/* Reject an anchor changed while the individually stable counters were
	 * sampled. Counters/timers are sequential reads, not a hardware latch.
	 */
	for (i = 0; i < 4; i++) {
		ret = lya_coul_read(o->pmic, addresses[i], lengths[i], &check);
		if (ret)
			return ret;
		if (check != values[i])
			return -EAGAIN;
	}
	ret = lya_coul_v700_saved_ocv(values[0], &o->calibration, &ocv_uv);
	if (ret)
		return ret;
	ret = lya_coul_v700_net_charge(values[4], values[5], values[6], values[7],
				      &o->calibration, &net_uah);
	if (ret)
		return ret;
	return sysfs_emit(buf, "saved_ocv_raw=%llu saved_ocv_uv=%d saved_ocv_temp_decic=%d gauge_flags_raw=%llu ocv_level_raw=%llu cc_in_raw=%llu cc_out_raw=%llu charge_seconds=%llu load_seconds=%llu net_out_uah=%d\n",
		values[0], ocv_uv, (int)(s16)values[1], values[2], values[3],
		values[4], values[5], values[6], values[7], net_uah);
}
static DEVICE_ATTR_RO(charge_anchor);
static struct attribute *lya_coul_attrs[] = { &dev_attr_charge_anchor.attr, &dev_attr_sample.attr, NULL };
ATTRIBUTE_GROUPS(lya_coul);

static void lya_coul_put_pmic(void *data)
{
	struct spmi_device *pmic = data;

	put_device(&pmic->dev);
}

static int lya_coul_observer_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct device_node *np;
	struct lya_coul_observer *o;
	struct lya_coul_calibration *c;
	bool valid;
	int ret;

	if (!of_machine_is_compatible("huawei,lya") ||
	    !of_property_read_bool(dev->of_node, "huawei,observe-coul"))
		return -EINVAL;
	o = devm_kzalloc(dev, sizeof(*o), GFP_KERNEL);
	if (!o)
		return -ENOMEM;
	c = &o->calibration;
	if (of_property_read_s32(dev->of_node, "huawei,v-gain", &c->v_gain) ||
	    of_property_read_s32(dev->of_node, "huawei,v-offset", &c->v_offset) ||
	    of_property_read_s32(dev->of_node, "huawei,c-gain", &c->c_gain) ||
	    of_property_read_s32(dev->of_node, "huawei,c-offset", &c->c_offset) ||
	    of_property_read_u32(dev->of_node, "huawei,sense-milliohm", &c->sense_milliohm) ||
	    !lya_coul_calibration_valid(c))
		return -EINVAL;
	np = of_parse_phandle(dev->of_node, "hisilicon,pmic", 0);
	if (!np)
		return -EINVAL;
	valid = of_device_is_compatible(np, "hisilicon,hi6421v700-lya-usb-ufs-active");
	o->pmic = valid ? spmi_find_device_by_of_node(np) : NULL;
	of_node_put(np);
	if (!valid)
		return -EINVAL;
	if (!o->pmic)
		return -EPROBE_DEFER;
	ret = devm_add_action_or_reset(dev, lya_coul_put_pmic, o->pmic);
	if (ret)
		return ret;
	if (o->pmic->usid != 9)
		return -EINVAL;
	if (!device_is_bound(&o->pmic->dev))
		return -EPROBE_DEFER;
	if (!device_link_add(dev, &o->pmic->dev, DL_FLAG_AUTOREMOVE_CONSUMER))
		return -ENOMEM;
	dev_set_drvdata(dev, o);
	dev_info(dev, "read-only V700 Coul observer; SOC, battery temperature and charging status not implemented\n");
	return 0;
}

static const struct of_device_id lya_coul_observer_match[] = {
	{ .compatible = "huawei,lya-coul-observe" }, { }
};
MODULE_DEVICE_TABLE(of, lya_coul_observer_match);
static struct platform_driver lya_coul_observer_driver = {
	.probe = lya_coul_observer_probe,
	.driver = { .name = "lya-coul-observe", .of_match_table = lya_coul_observer_match,
		    .dev_groups = lya_coul_groups, .suppress_bind_attrs = true },
};
builtin_platform_driver(lya_coul_observer_driver);
MODULE_LICENSE("GPL");
