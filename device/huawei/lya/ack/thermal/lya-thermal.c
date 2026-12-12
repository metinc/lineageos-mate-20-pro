// SPDX-License-Identifier: GPL-2.0-only
/* Linux thermal zones using the existing secure sensor and battery owners. */
#include <linux/device.h>
#include <linux/kernel.h>
#include <linux/ktime.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/power_supply.h>
#include <linux/slab.h>
#include <linux/soc/hisilicon/lya-usb-voltage.h>
#include <linux/thermal.h>
#include "lya-cpu-temperature.h"
#include "lya-shell-frame.h"
#include "lya-system-h-ntc.h"

#define LYA_THERMAL_SYSTEM_H 4
#define LYA_THERMAL_SOC_IPA 5
#define LYA_THERMAL_BOARD_IPA 6
#define LYA_THERMAL_USB_PORT 7
#define LYA_THERMAL_IR 10
#define LYA_THERMAL_SHELL_FRAME 11

static const enum lya_shell_sensor lya_extra_ntc_sensors[] = {
	LYA_SHELL_USB_PORT, LYA_SHELL_CHARGER, LYA_SHELL_RFBOARD, LYA_SHELL_IR,
};

struct lya_thermal_shell {
	struct lya_shell_history history;
	u64 sampled_at;
};

struct lya_thermal_channel {
	struct device *sensor;
	struct power_supply *battery;
	struct lya_usb_voltage *adc;
	struct lya_thermal_shell *shell;
	unsigned int id;
	int filtered_temperature;
};

static int lya_thermal_ntc(struct lya_thermal_channel *c, enum lya_shell_sensor sensor,
			   int *temperature)
{
	int adc, ret;

	ret = lya_board_ntc_adc_read(c->adc, lya_shell_adc_channel[sensor], &adc);
	return ret ? ret : lya_system_h_millic(adc, temperature);
}

static int lya_thermal_battery(struct lya_thermal_channel *c, int *temperature)
{
	union power_supply_propval value;
	int ret;

	ret = power_supply_get_property(c->battery, POWER_SUPPLY_PROP_TEMP, &value);
	if (ret)
		return ret;
	if (value.intval < -400 || value.intval > 1250)
		return -ERANGE;
	*temperature = value.intval * 100;
	return 0;
}

static int lya_thermal_shell_temperature(struct lya_thermal_channel *c, int *temperature)
{
	struct lya_thermal_shell *shell = c->shell;
	u64 now = ktime_get_boottime_ns();
	u64 elapsed = now - shell->sampled_at;
	const u64 interval = LYA_SHELL_INTERVAL_MS * NSEC_PER_MSEC;
	int readings[LYA_SHELL_SENSOR_COUNT];
	unsigned int sensor;
	int ret;

	if (shell->history.count && elapsed < interval) {
		*temperature = shell->history.temperature;
		return 0;
	}
	/* On-demand reads must not turn a gap in sampling into a 5 s window. */
	if (elapsed >= 2 * interval)
		shell->history = (struct lya_shell_history) {};
	ret = lya_thermal_battery(c, &readings[LYA_SHELL_BATTERY]);
	if (ret)
		goto invalid;
	readings[LYA_SHELL_BATTERY] = readings[LYA_SHELL_BATTERY] / 1000 * 1000;
	for (sensor = 0; sensor < LYA_SHELL_SENSOR_COUNT; sensor++) {
		if (sensor == LYA_SHELL_BATTERY)
			continue;
		ret = lya_thermal_ntc(c, sensor, &readings[sensor]);
		if (ret)
			goto invalid;
	}
	ret = lya_shell_frame_sample(&shell->history, readings);
	if (ret)
		goto invalid;
	shell->sampled_at = now;
	*temperature = shell->history.temperature;
	return 0;

invalid:
	shell->history = (struct lya_shell_history) {};
	return ret;
}

static int lya_thermal_ipa_temperature(struct lya_thermal_channel *c, int *temperature)
{
	int value, sample, ret;
	unsigned int id;

	if (c->id == LYA_THERMAL_BOARD_IPA) {
		ret = lya_thermal_ntc(c, LYA_SHELL_SYSTEM_H, &value);
		if (ret)
			return ret;
		value = max(value, 0);
	} else {
		ret = lya_gpu_temperature_read(c->sensor, &value);
		if (ret)
			return ret;
		for (id = 0; id < 2; id++) {
			ret = lya_cpu_temperature_read(c->sensor, id, &sample);
			if (ret)
				return ret;
			value = max(value, sample);
		}
	}

	/* EMUI's 24/256 filter, with the two terms rounded separately. */
	if (!c->filtered_temperature)
		c->filtered_temperature = value;
	c->filtered_temperature = ((24 * value) >> 8) +
				  ((232 * c->filtered_temperature) >> 8);
	*temperature = c->filtered_temperature;
	return 0;
}

static int lya_thermal_get_temp(struct thermal_zone_device *zone, int *temperature)
{
	struct lya_thermal_channel *c = thermal_zone_device_priv(zone);

	if (c->id > LYA_THERMAL_SHELL_FRAME)
		return -EINVAL;
	if (c->id == LYA_THERMAL_SHELL_FRAME)
		return lya_thermal_shell_temperature(c, temperature);
	if (c->id >= LYA_THERMAL_USB_PORT && c->id <= LYA_THERMAL_IR)
		return lya_thermal_ntc(c, lya_extra_ntc_sensors[c->id - LYA_THERMAL_USB_PORT],
				       temperature);
	if (c->id >= LYA_THERMAL_SOC_IPA)
		return lya_thermal_ipa_temperature(c, temperature);
	if (c->id < 2)
		return lya_cpu_temperature_read(c->sensor, c->id, temperature);
	if (c->id == 2)
		return lya_gpu_temperature_read(c->sensor, temperature);
	if (c->id == LYA_THERMAL_SYSTEM_H)
		return lya_thermal_ntc(c, LYA_SHELL_SYSTEM_H, temperature);
	return lya_thermal_battery(c, temperature);
}

static const struct thermal_zone_device_ops lya_thermal_ops = {
	.get_temp = lya_thermal_get_temp,
};

static void lya_thermal_supply_put(void *data)
{
	power_supply_put(data);
}

static int lya_thermal_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev, *sensor;
	struct lya_thermal_channel *channels;
	struct power_supply *battery;
	struct lya_usb_voltage *adc;
	const char *name;
	unsigned int id, count = LYA_THERMAL_SYSTEM_H + 1;
	int ret;

	if (!of_machine_is_compatible("huawei,lya"))
		return -ENODEV;
	sensor = devm_lya_cpu_temperature_get(dev);
	if (IS_ERR(sensor))
		return dev_err_probe(dev, PTR_ERR(sensor), "secure temperature owner unavailable\n");
	ret = of_property_read_string(dev->of_node, "huawei,battery-supply", &name);
	if (ret)
		return ret;
	battery = power_supply_get_by_name(name);
	if (!battery)
		return -EPROBE_DEFER;
	ret = devm_add_action_or_reset(dev, lya_thermal_supply_put, battery);
	if (ret)
		return ret;
	if (battery->desc->type != POWER_SUPPLY_TYPE_BATTERY)
		return -EINVAL;
	/* The power_supply class child has no bound driver. Link to its
	 * platform owner so the driver core can order probe and suspend.
	 */
	if (!battery->dev.parent)
		return -ENODEV;
	if (!device_link_add(dev, battery->dev.parent, DL_FLAG_AUTOREMOVE_CONSUMER))
		return -ENOMEM;
	adc = devm_lya_usb_voltage_get(dev);
	if (IS_ERR(adc))
		return dev_err_probe(dev, PTR_ERR(adc), "board temperature owner unavailable\n");
	if (of_property_read_bool(dev->of_node, "huawei,stock-ipa-sensors"))
		count = LYA_THERMAL_SHELL_FRAME + 1;
	channels = devm_kcalloc(dev, count, sizeof(*channels), GFP_KERNEL);
	if (!channels)
		return -ENOMEM;
	for (id = 0; id < count; id++) {
		struct thermal_zone_device *zone;

		channels[id].sensor = sensor;
		channels[id].battery = battery;
		channels[id].adc = adc;
		channels[id].id = id;
		if (id == LYA_THERMAL_SHELL_FRAME) {
			channels[id].shell = devm_kzalloc(dev, sizeof(*channels[id].shell), GFP_KERNEL);
			if (!channels[id].shell)
				return -ENOMEM;
		}
		zone = devm_thermal_of_zone_register(dev, id, &channels[id], &lya_thermal_ops);
		if (IS_ERR(zone))
			return dev_err_probe(dev, PTR_ERR(zone), "cannot register thermal channel %u\n", id);
		if (id == LYA_THERMAL_SOC_IPA || id == LYA_THERMAL_BOARD_IPA) {
			ret = thermal_zone_device_disable(zone);
			if (ret)
				return dev_err_probe(dev, ret, "cannot disable trial thermal channel %u\n", id);
		}
	}
	dev_info(dev, "CPU0/CPU1/GPU/battery/system_h thermal zones registered\n");
	return 0;
}

static const struct of_device_id lya_thermal_match[] = {
	{ .compatible = "huawei,lya-thermal" }, { }
};
MODULE_DEVICE_TABLE(of, lya_thermal_match);
static struct platform_driver lya_thermal_driver = {
	.probe = lya_thermal_probe,
	.driver = { .name = "lya-thermal", .of_match_table = lya_thermal_match,
		.suppress_bind_attrs = true },
};
builtin_platform_driver(lya_thermal_driver);
MODULE_LICENSE("GPL");
