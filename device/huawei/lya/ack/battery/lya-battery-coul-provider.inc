/* SPDX-License-Identifier: GPL-2.0-only */
/* Included only in the opted-in Coul observer; share its SPMI/IPC owners. */
#include <linux/of_platform.h>
#include "lya-battery-providers.h"

static void lya_coul_provider_put(void *data)
{
	put_device(data);
}

struct lya_coul_observer *devm_lya_battery_coul_get(struct device *consumer)
{
	struct lya_coul_observer *coul;
	struct platform_device *provider;
	struct device_node *np;
	bool valid;
	int ret;

	np = of_parse_phandle(consumer->of_node, "hisilicon,coul", 0);
	if (!np)
		return ERR_PTR(-EINVAL);
	valid = of_device_is_compatible(np, "huawei,lya-coul-observe") &&
		of_property_read_bool(np, "huawei,battery-temperature");
	provider = valid ? of_find_device_by_node(np) : NULL;
	of_node_put(np);
	if (!valid)
		return ERR_PTR(-EINVAL);
	if (!provider)
		return ERR_PTR(-EPROBE_DEFER);
	coul = platform_get_drvdata(provider);
	if (!device_is_bound(&provider->dev) || !coul || !coul->adc) {
		put_device(&provider->dev);
		return ERR_PTR(-EPROBE_DEFER);
	}
	ret = devm_add_action_or_reset(consumer, lya_coul_provider_put, &provider->dev);
	if (ret)
		return ERR_PTR(ret);
	if (!device_link_add(consumer, &provider->dev, DL_FLAG_AUTOREMOVE_CONSUMER))
		return ERR_PTR(-ENOMEM);
	return coul;
}
EXPORT_SYMBOL_GPL(devm_lya_battery_coul_get);

/* Both Huawei releases and the installed DT select PMIC STATUS0 (6), bit1.
 * VBUS detection is independent of the Hi6523 buck/charge enable state.
 * Use the existing SID9 SPMI owner; never create a second PMIC driver.
 */
int lya_battery_vbus_read(struct lya_coul_observer *coul, bool *present)
{
	u64 value;
	int ret;

	if (!coul || !present)
		return -EINVAL;
	ret = lya_coul_read(coul->pmic, 0x006, 1, &value);
	if (!ret)
		*present = !!(value & 0x02);
	return ret;
}
EXPORT_SYMBOL_GPL(lya_battery_vbus_read);

int lya_battery_coul_read(struct lya_coul_observer *coul, struct lya_battery_sample *sample)
{
	const u16 addresses[] = { 0x2f8, 0x2fa, 0x2f7, 0x2fd,
		0x4012, 0x400d, 0x4017, 0x401b, 0x4037, 0x4034 };
	const u8 lengths[] = { 2, 2, 1, 1, 5, 5, 4, 4, 3, 3 };
	struct lya_battery_sample out;
	u64 values[10], check;
	int adc, i, ret;

	if (!coul || !sample || !coul->adc)
		return -EINVAL;
	for (i = 0; i < ARRAY_SIZE(addresses); i++) {
		ret = lya_coul_read(coul->pmic, addresses[i], lengths[i], &values[i]);
		if (ret)
			return ret;
	}
	/* USE_SAVED_OCV: do not pair unanchored counters with a cached percentage. */
	if (!(values[2] & 0x20))
		return -ENODATA;
	ret = lya_coul_v700_saved_ocv(values[0], &coul->calibration, &out.saved_ocv_uv);
	if (ret)
		return ret;
	out.saved_temperature_decic = (s16)values[1];
	if (out.saved_temperature_decic < -400 || out.saved_temperature_decic > 1250)
		return -ERANGE;
	ret = lya_coul_v700_net_charge(values[4], values[5], values[6], values[7],
				      &coul->calibration, &out.net_out_uah);
	if (ret)
		return ret;
	ret = lya_coul_v700_convert(values[8], &coul->calibration, false, &out.voltage_uv);
	if (ret)
		return ret;
	ret = lya_coul_v700_convert(values[9], &coul->calibration, true, &out.current_out_ua);
	if (ret)
		return ret;
	if (out.voltage_uv < 2500000 || out.voltage_uv > 5000000 ||
	    out.current_out_ua < -30000000 || out.current_out_ua > 30000000)
		return -ERANGE;
	ret = lya_battery_adc_read(coul->adc, &adc);
	if (ret)
		return ret;
	ret = lya_battery_ntc_millic(adc, &out.temperature_millic);
	if (ret)
		return ret;
	for (i = 0; i < 4; i++) {
		ret = lya_coul_read(coul->pmic, addresses[i], lengths[i], &check);
		if (ret)
			return ret;
		if (check != values[i])
			return -EAGAIN;
	}
	out.charge_in_raw = values[4];
	out.charge_out_raw = values[5];
	out.charge_seconds = values[6];
	out.load_seconds = values[7];
	out.gauge_flags = values[2];
	out.ocv_level = values[3];
	*sample = out;
	return 0;
}
EXPORT_SYMBOL_GPL(lya_battery_coul_read);
