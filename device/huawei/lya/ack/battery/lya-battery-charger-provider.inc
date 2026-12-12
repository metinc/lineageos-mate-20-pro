/* SPDX-License-Identifier: GPL-2.0-only */
/* Included only in the opted-in Hi6523 observer; no second I2C client/driver. */
#include "lya-battery-providers.h"
#include <linux/delay.h>
#include <linux/iopoll.h>
#include <linux/reboot.h>
#include "lya-hi6523-control.h"

#define HI6523_ADC_VBUS_READY_REG	0x7c
#define HI6523_ADC_VBUS_READY		BIT(7)
#define HI6523_ADC_CTRL_REG		0xb0
#define HI6523_ADC_CTRL_CHANNEL		GENMASK(1, 0)
#define HI6523_ADC_CTRL_ENABLE		BIT(4)
#define HI6523_ADC_CHANNEL_VBUS		2
#define HI6523_ADC_START_REG		0xb1
#define HI6523_ADC_START		BIT(0)
#define HI6523_ADC_STATUS_REG		0xb2
#define HI6523_ADC_VALID		BIT(0)
#define HI6523_ADC_DATA_REG		0xb3
#define HI6523_ADC_GAIN_TRIM_REG		0xd1
#define HI6523_ADC_GAIN_TRIM_VALUE	GENMASK(3, 1)
#define HI6523_ADC_GAIN_TRIM_NEGATIVE	BIT(4)

static void lya_charger_provider_put(void *data)
{
	put_device(data);
}

struct lya_hi6523 *devm_lya_battery_charger_get(struct device *consumer)
{
	struct lya_hi6523 *charger;
	struct i2c_client *provider;
	struct device_node *np;
	bool valid;
	int ret;

	np = of_parse_phandle(consumer->of_node, "hisilicon,charger", 0);
	if (!np)
		return ERR_PTR(-EINVAL);
	valid = of_device_is_compatible(np, "huawei,lya-hi6523-observe") &&
		of_property_read_bool(np, "huawei,observe-charger");
	provider = valid ? of_find_i2c_device_by_node(np) : NULL;
	of_node_put(np);
	if (!valid)
		return ERR_PTR(-EINVAL);
	if (!provider)
		return ERR_PTR(-EPROBE_DEFER);
	charger = i2c_get_clientdata(provider);
	if (!device_is_bound(&provider->dev) || !charger || provider->addr != 0x6b) {
		put_device(&provider->dev);
		return ERR_PTR(-EPROBE_DEFER);
	}
	ret = devm_add_action_or_reset(consumer, lya_charger_provider_put, &provider->dev);
	if (ret)
		return ERR_PTR(ret);
	if (!device_link_add(consumer, &provider->dev, DL_FLAG_AUTOREMOVE_CONSUMER))
		return ERR_PTR(-ENOMEM);
	return charger;
}
EXPORT_SYMBOL_GPL(devm_lya_battery_charger_get);

int lya_battery_charger_read(struct lya_hi6523 *charger, u8 *chip, u8 status[2])
{
	int ret;

	if (!charger || !chip || !status)
		return -EINVAL;
	mutex_lock(&charger->mutex);
	ret = lya_hi6523_sample(charger, chip, status);
	mutex_unlock(&charger->mutex);
	return ret;
}
EXPORT_SYMBOL_GPL(lya_battery_charger_read);

static int lya_charger_read_block(struct lya_hi6523 *charger, u8 reg, u8 *data, u16 length)
{
	struct i2c_msg msgs[] = {
		{ .addr = 0x6b, .len = 1, .buf = &reg },
		{ .addr = 0x6b, .flags = I2C_M_RD, .len = length, .buf = data },
	};
	int ret = i2c_transfer(charger->client->adapter, msgs, ARRAY_SIZE(msgs));

	return ret == ARRAY_SIZE(msgs) ? 0 : ret < 0 ? ret : -EIO;
}

static int lya_charger_control_read(void *context, u8 reg, u8 *value)
{
	return lya_charger_read_block(context, reg, value, 1);
}

static int lya_charger_control_write(void *context, u8 reg, u8 value)
{
	struct lya_hi6523 *charger = context;
	u8 bytes[] = { reg, value };
	struct i2c_msg msg = { .addr = 0x6b, .len = 2, .buf = bytes };
	int ret = i2c_transfer(charger->client->adapter, &msg, 1);

	return ret == 1 ? 0 : ret < 0 ? ret : -EIO;
}

/* Calls are serialized with charge control on the same Hi6523 owner. */
static int lya_charger_vbus_mv(struct lya_hi6523 *charger, int *millivolts)
{
	const struct lya_hi6523_control_io io = {
		.context = charger,
		.read = lya_charger_control_read,
		.write = lya_charger_control_write,
	};
	const u8 adc_fields = HI6523_ADC_CTRL_CHANNEL | HI6523_ADC_CTRL_ENABLE;
	u8 revision[2], ready, trim, ctrl, start, status, data[2];
	int ret, cleanup, gain, code;

	lockdep_assert_held(&charger->mutex);
	ret = lya_charger_read_block(charger, 0x04, revision, sizeof(revision));
	if (ret)
		return ret;
	if (revision[0] != 2 || revision[1] != 0)
		return -ENODEV;
	ret = io.read(charger, HI6523_ADC_VBUS_READY_REG, &ready);
	if (ret)
		return ret;
	if (!(ready & HI6523_ADC_VBUS_READY))
		return -ENODATA;
	ret = io.read(charger, HI6523_ADC_GAIN_TRIM_REG, &trim);
	if (ret)
		return ret;
	ret = io.read(charger, HI6523_ADC_CTRL_REG, &ctrl);
	if (ret)
		return ret;
	if (ctrl & HI6523_ADC_CTRL_ENABLE)
		return -EBUSY;

	ret = lya_hi6523_control_bits(&io, HI6523_ADC_CTRL_REG, adc_fields,
				      HI6523_ADC_CHANNEL_VBUS | HI6523_ADC_CTRL_ENABLE);
	if (ret)
		goto restore;
	ret = io.read(charger, HI6523_ADC_START_REG, &start);
	if (ret)
		goto restore;
	/* START is a conversion trigger. Do not verify it as a steady bit. */
	ret = io.write(charger, HI6523_ADC_START_REG, start | HI6523_ADC_START);
	if (ret)
		goto restore;
	cleanup = read_poll_timeout(lya_charger_control_read, ret,
			ret || (status & HI6523_ADC_VALID), 1000, 10000, true,
			charger, HI6523_ADC_STATUS_REG, &status);
	if (ret || cleanup) {
		ret = ret ?: cleanup;
		goto restore;
	}
	ret = lya_charger_read_block(charger, HI6523_ADC_DATA_REG, data, sizeof(data));
restore:
	cleanup = lya_hi6523_control_bits(&io, HI6523_ADC_CTRL_REG, adc_fields, ctrl & adc_fields);
	if (ret || cleanup)
		return ret ?: cleanup;
	ret = io.read(charger, HI6523_ADC_VBUS_READY_REG, &ready);
	if (ret)
		return ret;
	if (!(ready & HI6523_ADC_VBUS_READY))
		return -ENODATA;

	code = (data[0] & 0x0f) << 8 | data[1];
	gain = (trim & HI6523_ADC_GAIN_TRIM_VALUE) >> 1;
	if (trim & HI6523_ADC_GAIN_TRIM_NEGATIVE)
		gain = -gain;
	/* 12-bit converter, 2 V reference, 7:1 divider and signed eFuse gain. */
	*millivolts = (code * 14000 / 4096) * (100000 - gain * 125) / 100000;
	return 0;
}

static ssize_t vbus_voltage_mv_show(struct device *dev, struct device_attribute *attr, char *buf)
{
	struct lya_hi6523 *charger = dev_get_drvdata(dev);
	int ret, millivolts;

	mutex_lock(&charger->mutex);
	ret = lya_charger_vbus_mv(charger, &millivolts);
	mutex_unlock(&charger->mutex);
	return ret ? ret : sysfs_emit(buf, "%d\n", millivolts);
}

/* Fixed observations only. Never expose an arbitrary register selector. */
static ssize_t configuration_show(struct device *dev, struct device_attribute *attr, char *buf)
{
	struct lya_hi6523 *charger = dev_get_drvdata(dev);
	static const u8 registers[] = { 0x04, 0x05, 0x60, 0x90, 0x91, 0x92, 0x94, 0xe9, 0xa3 };
	u8 values[ARRAY_SIZE(registers)];
	unsigned int i;
	int ret = 0;

	mutex_lock(&charger->mutex);
	for (i = 0; i < ARRAY_SIZE(registers); i++) {
		ret = lya_charger_control_read(charger, registers[i], &values[i]);
		if (ret)
			break;
	}
	mutex_unlock(&charger->mutex);
	if (ret)
		return ret;
	return sysfs_emit(buf, "revision=0x%04x input_code=%u charge_enabled=%u charge_ma=%u voltage_mv=%u termination_enabled=%u watchdog_code=%u hiz=%u\n",
			values[0] << 8 | values[1], (values[2] & 0x7c) >> 2,
			!!(values[3] & 0x20), lya_hi6523_charge_ma(values[4] & 0x1f),
			((values[5] & 0x78) >> 3) * 50 + 3800,
			!!(values[6] & 4), values[7] & 3, values[8] & 1);
}

static int lya_battery_charger_control_mode(struct lya_hi6523 *charger, int current_ma,
		int input_ma, int voltage_mv, bool terminate, bool fcp)
{
	struct lya_hi6523_control_io io = {
		.context = charger, .read = lya_charger_control_read,
		.write = lya_charger_control_write,
	};
	u8 chip, status[2];
	u8 voltage_select;
	int ret, millivolts, stop_error = 0;

	if (!charger || (fcp ? !lya_hi6523_fcp_control_valid(current_ma, input_ma) :
			       !lya_hi6523_control_valid(current_ma, input_ma, voltage_mv)))
		return -EINVAL;
	mutex_lock(&charger->mutex);
	ret = lya_hi6523_sample(charger, &chip, status);
	/* Control is initially restricted to the observed installed chip ID. */
	if (!ret && chip != 2)
		ret = -ENODEV;
	if (!ret && fcp) {
		ret = lya_charger_vbus_mv(charger, &millivolts);
		ret = ret ?: lya_charger_control_read(charger, 0xa0, &voltage_select);
		if (!ret && (millivolts < 8500 || millivolts > 9500 ||
			     (voltage_select & GENMASK(4, 3)) != BIT(3)))
			ret = -ERANGE;
	}
	if (!ret)
		ret = lya_hi6523_control_apply_mode(&io, current_ma, input_ma, voltage_mv, terminate,
						  fcp, &stop_error);
	else {
		int isolate_error;

		stop_error = lya_hi6523_control_bits(&io, 0x90, 0x20, 0);
		isolate_error = lya_hi6523_control_bits(&io, 0xa3, 0x01, 0x01);
		stop_error = stop_error ?: isolate_error;
	}
	mutex_unlock(&charger->mutex);
	if (stop_error)
		__hw_protection_trigger("LYA charger inhibit failed", 5000, HWPROT_ACT_SHUTDOWN);
	return ret;
}

int lya_battery_charger_control(struct lya_hi6523 *charger, int current_ma,
		int input_ma, int voltage_mv, bool terminate)
{
	return lya_battery_charger_control_mode(charger, current_ma, input_ma, voltage_mv, terminate,
					       false);
}
EXPORT_SYMBOL_GPL(lya_battery_charger_control);

int lya_battery_charger_fcp_control(struct lya_hi6523 *charger, int current_ma, int input_ma)
{
	return lya_battery_charger_control_mode(charger, current_ma, input_ma, 4400, false, true);
}

#include "lya-hi6523-fcp.inc"
