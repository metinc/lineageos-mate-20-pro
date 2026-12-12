// SPDX-License-Identifier: GPL-2.0-only
/*
 * Own the LYA direct-charge power stages in their disabled state. Adapter,
 * cable and protection policy are prerequisites for any future enable path.
 */
#include <linux/bits.h>
#include <linux/delay.h>
#include <linux/err.h>
#include <linux/gpio/consumer.h>
#include <linux/i2c.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/of.h>
#include <linux/property.h>
#include <linux/regmap.h>
#include <linux/slab.h>
#include <linux/string.h>
#include <linux/unaligned.h>

#include "lya-battery-providers.h"

#define BQ25970_BAT_OVP		0x00
#define BQ25970_BAT_OCP		0x02
#define BQ25970_AC_OVP		0x05
#define BQ25970_BUS_OVP		0x06
#define BQ25970_BUS_OCP		0x08
#define BQ25970_CONTROL		0x0b
#define BQ25970_RESET		BIT(7)
#define BQ25970_WATCHDOG_OFF	BIT(2)
#define BQ25970_WATCHDOG_CODE	GENMASK(1, 0)
#define BQ25970_CHARGE_CONTROL	0x0c
#define BQ25970_CHARGE_ENABLE	BIT(7)
#define BQ25970_ROLE_MASK	GENMASK(6, 5)
#define BQ25970_TDIE_OFF		BIT(0)
#define BQ25970_INT_STATUS	0x0d
#define BQ25970_ADC_DONE		BIT(0)
#define BQ25970_FAULT_STATUS	0x10
#define BQ25970_PART_INFO	0x13
#define LYA_BQ25970_PART	0x10
#define BQ25970_ADC_CONTROL	0x14
#define BQ25970_ADC_ENABLE	BIT(7)
#define BQ25970_ADC_ONE_SHOT	BIT(6)
#define BQ25970_ADC_AVERAGE	BIT(5)
#define BQ25970_ADC_SAMPLE_RATE	GENMASK(3, 2)
#define BQ25970_ADC_SAMPLE_13BIT	BIT(3)
#define BQ25970_ADC_IBUS_OFF	BIT(0)
#define BQ25970_ADC_CHANNELS	0x15
#define BQ25970_ADC_OTHER_OFF	GENMASK(3, 0)
#define BQ25970_ADC_IBUS_MSB	0x16
#define BQ25970_ADC_VAC_MSB	0x1a
#define BQ25970_ADC_VBAT_LSB	0x1f
#define LYA_BQ25970_ADC_BYTES	(BQ25970_ADC_VBAT_LSB - BQ25970_ADC_IBUS_MSB + 1)
#define BQ25970_PULSE_MODE	0x2b
#define BQ25970_RSENSE_5MOHM	BIT(1)
#define BQ25970_PROTECTION_OFF	BIT(7)

#define RT9748_DEVICE_INFO	0x00
#define RT9748_DEVICE_ID	GENMASK(2, 0)
#define RT9748_CONTROL		0x06
#define RT9748_CHARGE_ENABLE	BIT(4)
#define RT9748_WATCHDOG		GENMASK(3, 2)
#define RT9748_ADC_CONTROL	0x07
#define RT9748_RICHTEK_ID	BIT(3)
#define RT9748_ADC_ENABLE	BIT(3)
#define RT9748_ADC_CONFIG	0x87
#define RT9748_SAMPLE_ENABLE	0x08
#define RT9748_SAMPLE_CONFIG	0xfc
#define RT9748_VBUS_OVP		0x0a
#define RT9748_VOUT_REG		0x0b
#define RT9748_VBAT_REG		0x0e
#define RT9748_IBAT_OCP		0x0f
#define RT9748_IBUS_OCP		0x10
#define RT9748_VBUS_ADC_MSB	0x13
#define RT9748_IBUS_ADC_MSB	0x15
#define RT9748_VBAT_ADC_MSB	0x1b
#define RT9748_IBAT_ADC_MSB	0x1d
#define RT9748_ADC_HIGH		GENMASK(4, 0)
#define RT9748_ADC_NEGATIVE	BIT(7)
#define RT9748_REVERSE_CURRENT	0x26
#define LYA_RT9748_RSENSE_TENTH_MOHM	20
#define RT9748_ADC_RSENSE_TENTH_MOHM	50

struct lya_scp_setting {
	u8 reg, mask, value;
};

/* Conservative hardware cutoffs for the first switch-capacitor trial. */
static const struct lya_scp_setting lya_bq25970_trial_protection[] = {
	{ BQ25970_BAT_OVP, BQ25970_PROTECTION_OFF | GENMASK(5, 0), (4500 - 3500) / 25 },
	{ BQ25970_BAT_OCP, BQ25970_PROTECTION_OFF | GENMASK(6, 0), (4000 - 2000) / 100 },
	{ BQ25970_AC_OVP, GENMASK(2, 0), 0 }, /* 11 V */
	{ BQ25970_BUS_OVP, GENMASK(6, 0), (10500 - 6000) / 50 },
	{ BQ25970_BUS_OCP, BQ25970_PROTECTION_OFF | GENMASK(3, 0), (2000 - 1000) / 250 },
	/* Stock 675 kHz uses 750 kHz and a -10% shift. */
	{ BQ25970_CONTROL, BQ25970_RESET | GENMASK(6, 4), 5 << 4 },
	{ BQ25970_CHARGE_CONTROL, BQ25970_CHARGE_ENABLE | GENMASK(4, 3) | BQ25970_TDIE_OFF,
	  2 << 3 },
	{ BQ25970_PULSE_MODE, BQ25970_RSENSE_5MOHM, 0 },
};

/* Stock voltage limits, with lower current cutoffs for the LVC trial. */
static const struct lya_scp_setting lya_rt9748_trial_protection[] = {
	{ RT9748_CONTROL, RT9748_CHARGE_ENABLE | RT9748_WATCHDOG, RT9748_WATCHDOG },
	{ RT9748_VBUS_OVP, GENMASK(6, 0), (5800 - 4200) / 25 },
	{ RT9748_VOUT_REG, GENMASK(6, 0), (4740 - 4200) / 10 },
	{ RT9748_VBAT_REG, GENMASK(6, 0), (4450 - 4200) / 10 },
	{ RT9748_IBAT_OCP, GENMASK(6, 0),
	  2000 * LYA_RT9748_RSENSE_TENTH_MOHM / RT9748_ADC_RSENSE_TENTH_MOHM / 50 },
	{ RT9748_IBUS_OCP, GENMASK(6, 0), 2000 / 50 },
	{ RT9748_REVERSE_CURRENT, 0xff, 0x06 },
};

struct lya_scp_hardware {
	struct regmap *bq;
	struct regmap *rt;
	struct gpio_desc *rt_enable;
	struct mutex lock;
	bool adc_faulted;
	unsigned int part;
};

static int lya_bq25970_disable(struct regmap *map)
{
	unsigned int control;
	int ret;

	ret = regmap_clear_bits(map, BQ25970_CHARGE_CONTROL, BQ25970_CHARGE_ENABLE);
	if (ret)
		return ret;
	ret = regmap_read(map, BQ25970_CHARGE_CONTROL, &control);
	return ret ?: ((control & BQ25970_CHARGE_ENABLE) ? -EIO : 0);
}

static ssize_t direct_charge_state_show(struct device *dev, struct device_attribute *attr, char *buf)
{
	struct lya_scp_hardware *hw = dev_get_drvdata(dev);
	unsigned int control;
	int ret;

	if (hw->rt_enable) {
		ret = gpiod_get_value_cansleep(hw->rt_enable);
		return ret < 0 ? ret : sysfs_emit(buf, "chip_enable=%u\n", ret);
	}

	ret = regmap_read(hw->bq, BQ25970_CHARGE_CONTROL, &control);
	return ret ?: sysfs_emit(buf, "part=0x%02x charge_enable=%u\n",
				 hw->part, !!(control & BQ25970_CHARGE_ENABLE));
}
static DEVICE_ATTR_RO(direct_charge_state);

static int lya_bq25970_check_protection(struct regmap *map, bool *matches)
{
	unsigned int i, value;
	int ret;

	*matches = false;
	for (i = 0; i < ARRAY_SIZE(lya_bq25970_trial_protection); i++) {
		const struct lya_scp_setting *setting = &lya_bq25970_trial_protection[i];

		ret = regmap_read(map, setting->reg, &value);
		if (ret)
			return ret;
		if ((value & setting->mask) != setting->value ||
		    (setting->reg == BQ25970_CHARGE_CONTROL && (value & BQ25970_ROLE_MASK)))
			return 0;
	}
	*matches = true;
	return 0;
}

static int lya_bq25970_prepare_protection(struct regmap *map)
{
	unsigned int control, i;
	bool matches;
	int ret;

	ret = regmap_read(map, BQ25970_CHARGE_CONTROL, &control);
	if (ret)
		return ret;
	if (control & (BQ25970_CHARGE_ENABLE | BQ25970_ROLE_MASK))
		return -EBUSY;
	ret = regmap_read(map, BQ25970_CONTROL, &control);
	if (ret)
		return ret;
	if (control & BQ25970_RESET)
		return -EBUSY;

	for (i = 0; i < ARRAY_SIZE(lya_bq25970_trial_protection); i++) {
		const struct lya_scp_setting *setting = &lya_bq25970_trial_protection[i];

		ret = regmap_update_bits(map, setting->reg, setting->mask, setting->value);
		if (ret)
			return ret;
	}
	ret = lya_bq25970_check_protection(map, &matches);
	return ret ?: (matches ? 0 : -EIO);
}

static ssize_t direct_charge_protection_show(struct device *dev, struct device_attribute *attr,
					     char *buf)
{
	struct lya_scp_hardware *hw = dev_get_drvdata(dev);
	unsigned int control, status;
	bool matches;
	int ret;

	mutex_lock(&hw->lock);
	ret = lya_bq25970_check_protection(hw->bq, &matches);
	ret = ret ?: regmap_read(hw->bq, BQ25970_CONTROL, &control);
	ret = ret ?: regmap_read(hw->bq, BQ25970_FAULT_STATUS, &status);
	mutex_unlock(&hw->lock);
	if (ret)
		return ret;
	return sysfs_emit(buf, "profile_matches=%u watchdog_enabled=%u watchdog_code=%lu fault_status=0x%02x\n",
			  matches, !(control & BQ25970_WATCHDOG_OFF),
			  control & BQ25970_WATCHDOG_CODE, status);
}

static ssize_t direct_charge_protection_store(struct device *dev, struct device_attribute *attr,
					      const char *buf, size_t count)
{
	struct lya_scp_hardware *hw = dev_get_drvdata(dev);
	int ret;

	if (!sysfs_streq(buf, "prepare"))
		return -EINVAL;
	mutex_lock(&hw->lock);
	ret = lya_bq25970_prepare_protection(hw->bq);
	mutex_unlock(&hw->lock);
	return ret ? ret : count;
}
static DEVICE_ATTR_ADMIN_RW(direct_charge_protection);

static int lya_bq25970_restore_adc(struct regmap *map, const u8 saved[2])
{
	u8 readback[2];
	int ret, channels;

	ret = regmap_write(map, BQ25970_ADC_CONTROL, saved[0] & ~BQ25970_ADC_ENABLE);
	channels = regmap_write(map, BQ25970_ADC_CHANNELS, saved[1]);
	ret = ret ?: channels;
	if (ret)
		return ret;
	ret = regmap_write(map, BQ25970_ADC_CONTROL, saved[0]);
	ret = ret ?: regmap_bulk_read(map, BQ25970_ADC_CONTROL, readback, sizeof(readback));
	if (ret)
		return ret;
	return memcmp(readback, saved, sizeof(readback)) ? -EIO : 0;
}

static int lya_bq25970_read_adc(struct lya_scp_hardware *hw, u8 *data)
{
	struct regmap *map = hw->bq;
	unsigned int control, status;
	u8 saved[2], conversion;
	int ret, restore;

	if (hw->adc_faulted)
		return -EIO;
	ret = regmap_read(map, BQ25970_CHARGE_CONTROL, &control);
	if (ret)
		return ret;
	if (control & BQ25970_CHARGE_ENABLE)
		return -EBUSY;
	ret = regmap_bulk_read(map, BQ25970_ADC_CONTROL, saved, sizeof(saved));
	if (ret)
		return ret;
	if ((saved[0] & (BQ25970_ADC_ENABLE | BQ25970_ADC_ONE_SHOT)) ==
	    (BQ25970_ADC_ENABLE | BQ25970_ADC_ONE_SHOT))
		return -EBUSY;

	ret = regmap_clear_bits(map, BQ25970_ADC_CONTROL, BQ25970_ADC_ENABLE);
	ret = ret ?: regmap_read(map, BQ25970_INT_STATUS, &status);
	ret = ret ?: regmap_write(map, BQ25970_ADC_CHANNELS, BQ25970_ADC_OTHER_OFF);
	/* Five channels at the default 15-bit rate can miss the 100 ms deadline. */
	conversion = (saved[0] & ~(BQ25970_ADC_AVERAGE | BQ25970_ADC_IBUS_OFF |
				   BQ25970_ADC_SAMPLE_RATE)) |
		     BQ25970_ADC_SAMPLE_13BIT | BQ25970_ADC_ONE_SHOT | BQ25970_ADC_ENABLE;
	ret = ret ?: regmap_write(map, BQ25970_ADC_CONTROL, conversion);
	/* One-shot start clears any previous completion. Never read the IRQ flags. */
	if (!ret && (status & BQ25970_ADC_DONE))
		ret = regmap_read_poll_timeout(map, BQ25970_INT_STATUS, status,
					       !(status & BQ25970_ADC_DONE), 1000, 20000);
	ret = ret ?: regmap_read_poll_timeout(map, BQ25970_INT_STATUS, status,
					     status & BQ25970_ADC_DONE, 2000, 100000);
	ret = ret ?: regmap_bulk_read(map, BQ25970_ADC_IBUS_MSB, data, LYA_BQ25970_ADC_BYTES);
	ret = ret ?: regmap_read(map, BQ25970_CHARGE_CONTROL, &control);
	if (!ret && (control & BQ25970_CHARGE_ENABLE))
		ret = -EIO;
	restore = lya_bq25970_restore_adc(map, saved);
	if (restore)
		hw->adc_faulted = true;
	return restore ?: ret;
}

static ssize_t direct_charge_adc_show(struct device *dev, struct device_attribute *attr, char *buf)
{
	struct lya_scp_hardware *hw = dev_get_drvdata(dev);
	u8 data[LYA_BQ25970_ADC_BYTES];
	int ret;

	mutex_lock(&hw->lock);
	ret = lya_bq25970_read_adc(hw, data);
	mutex_unlock(&hw->lock);
	if (ret)
		return ret;
	/* BQ25970 words are MSB first, with 1 mA or 1 mV per count. */
	return sysfs_emit(buf, "ibus_ma=%d vbus_mv=%d vac_mv=%d vout_mv=%d vbat_mv=%d\n",
			  (s16)get_unaligned_be16(data), (s16)get_unaligned_be16(data + 2),
			  (s16)get_unaligned_be16(data + 4), (s16)get_unaligned_be16(data + 6),
			  (s16)get_unaligned_be16(data + 8));
}
static DEVICE_ATTR_ADMIN_RO(direct_charge_adc);

static umode_t lya_scp_hardware_visible(struct kobject *object, struct attribute *attr, int index)
{
	struct lya_scp_hardware *hw = dev_get_drvdata(kobj_to_dev(object));

	if (!hw->bq && (attr == &dev_attr_direct_charge_adc.attr ||
			attr == &dev_attr_direct_charge_protection.attr))
		return 0;
	return attr->mode;
}

static struct attribute *lya_scp_hardware_attrs[] = {
	&dev_attr_direct_charge_state.attr,
	&dev_attr_direct_charge_adc.attr,
	&dev_attr_direct_charge_protection.attr,
	NULL,
};

static const struct attribute_group lya_scp_hardware_group = {
	.attrs = lya_scp_hardware_attrs,
	.is_visible = lya_scp_hardware_visible,
};
__ATTRIBUTE_GROUPS(lya_scp_hardware);

static bool lya_bq25970_writeable(struct device *dev, unsigned int reg)
{
	unsigned int i;

	if (reg == BQ25970_ADC_CONTROL || reg == BQ25970_ADC_CHANNELS)
		return true;
	for (i = 0; i < ARRAY_SIZE(lya_bq25970_trial_protection); i++)
		if (reg == lya_bq25970_trial_protection[i].reg)
			return true;
	return false;
}

static int lya_bq25970_probe(struct i2c_client *client, struct lya_scp_hardware *hw)
{
	static const struct regmap_config config = {
		.reg_bits = 8,
		.val_bits = 8,
		.max_register = BQ25970_PULSE_MODE,
		.writeable_reg = lya_bq25970_writeable,
	};
	int ret;

	if (client->addr != 0x65)
		return -EINVAL;
	hw->bq = devm_regmap_init_i2c(client, &config);
	if (IS_ERR(hw->bq))
		return PTR_ERR(hw->bq);
	ret = regmap_read(hw->bq, BQ25970_PART_INFO, &hw->part);
	if (ret)
		return ret;
	if (hw->part != LYA_BQ25970_PART)
		return -ENODEV;
	ret = lya_bq25970_disable(hw->bq);
	if (ret)
		return ret;
	dev_info(&client->dev, "BQ25970 part 0x%02x, direct charge disabled\n", hw->part);
	return 0;
}

static bool lya_rt9748_writeable(struct device *dev, unsigned int reg)
{
	if (reg == RT9748_ADC_CONTROL || reg == RT9748_SAMPLE_ENABLE)
		return true;
	for (unsigned int i = 0; i < ARRAY_SIZE(lya_rt9748_trial_protection); i++)
		if (reg == lya_rt9748_trial_protection[i].reg)
			return true;
	return false;
}

static int lya_rt9748_probe(struct i2c_client *client, struct lya_scp_hardware *hw)
{
	static const struct regmap_config config = {
		.reg_bits = 8,
		.val_bits = 8,
		.max_register = RT9748_REVERSE_CURRENT,
		.writeable_reg = lya_rt9748_writeable,
	};
	struct device *dev = &client->dev;

	if (client->addr != 0x67)
		return -EINVAL;
	/* Power the chip only during a guarded 5 V trial. */
	hw->rt_enable = devm_gpiod_get(dev, "enable", GPIOD_OUT_LOW);
	if (IS_ERR(hw->rt_enable))
		return dev_err_probe(dev, PTR_ERR(hw->rt_enable), "RT9748 enable GPIO unavailable\n");
	hw->rt = devm_regmap_init_i2c(client, &config);
	return PTR_ERR_OR_ZERO(hw->rt);
}

static int lya_scp_hardware_probe(struct i2c_client *client)
{
	struct device *dev = &client->dev;
	struct lya_scp_hardware *hw;
	int ret;

	if (!of_machine_is_compatible("huawei,lya"))
		return -ENODEV;
	hw = devm_kzalloc(dev, sizeof(*hw), GFP_KERNEL);
	if (!hw)
		return -ENOMEM;
	mutex_init(&hw->lock);
	if (device_is_compatible(dev, "ti,bq25970")) {
		ret = lya_bq25970_probe(client, hw);
		if (ret)
			return dev_err_probe(dev, ret, "BQ25970 identification or inhibit failed\n");
	} else {
		ret = lya_rt9748_probe(client, hw);
		if (ret)
			return ret;
	}
	i2c_set_clientdata(client, hw);
	return 0;
}

static void lya_scp_hardware_shutdown(struct i2c_client *client)
{
	struct lya_scp_hardware *hw = i2c_get_clientdata(client);
	int ret;

	if (hw->rt_enable) {
		gpiod_set_value_cansleep(hw->rt_enable, 0);
		return;
	}
	mutex_lock(&hw->lock);
	ret = lya_bq25970_disable(hw->bq);
	mutex_unlock(&hw->lock);
	if (ret)
		dev_err(&client->dev, "BQ25970 inhibit failed: %d\n", ret);
}

static const struct of_device_id lya_scp_hardware_match[] = {
	{ .compatible = "ti,bq25970" },
	{ .compatible = "richtek,rt9748" },
	{ }
};
MODULE_DEVICE_TABLE(of, lya_scp_hardware_match);

static struct i2c_driver lya_scp_hardware_driver = {
	.driver = {
		.name = "lya-scp-hardware",
		.of_match_table = lya_scp_hardware_match,
		.dev_groups = lya_scp_hardware_groups,
		.suppress_bind_attrs = true,
	},
	.probe = lya_scp_hardware_probe,
	.shutdown = lya_scp_hardware_shutdown,
};
builtin_i2c_driver(lya_scp_hardware_driver);

static struct i2c_client *lya_scp_get_stage(struct device *consumer, unsigned int index)
{
	struct device_node *node;
	struct i2c_client *client;

	node = of_parse_phandle(consumer->of_node, "huawei,direct-charge-devices", index);
	if (!node)
		return NULL;
	client = of_find_i2c_device_by_node(node);
	of_node_put(node);
	return client;
}

static int lya_rt9748_prepare(struct regmap *map, struct lya_scp_load_switch *result)
{
	unsigned int value, id, adc;
	int ret;

	ret = regmap_read(map, RT9748_CONTROL, &value);
	if (ret)
		return ret;
	result->charge_control = value;
	if (value & RT9748_CHARGE_ENABLE)
		return -EBUSY;
	ret = regmap_read(map, RT9748_ADC_CONTROL, &adc);
	ret = ret ?: regmap_read(map, RT9748_DEVICE_INFO, &id);
	if (ret)
		return ret;
	result->adc_control = adc;
	result->device_info = id;
	if (!(adc & RT9748_RICHTEK_ID) && (id & RT9748_DEVICE_ID))
		return -ENODEV;

	for (unsigned int i = 0; i < ARRAY_SIZE(lya_rt9748_trial_protection); i++) {
		const struct lya_scp_setting *setting = &lya_rt9748_trial_protection[i];

		ret = regmap_update_bits(map, setting->reg, setting->mask, setting->value);
		ret = ret ?: regmap_read(map, setting->reg, &value);
		if (ret)
			return ret;
		if ((value & setting->mask) != setting->value)
			return -EIO;
	}
	ret = regmap_read(map, RT9748_CONTROL, &value);
	if (ret)
		return ret;
	result->charge_control = value;
	return value & RT9748_CHARGE_ENABLE ? -EIO : 0;
}

static int lya_rt9748_read_adc(struct regmap *map, unsigned int reg, int *sample)
{
	unsigned int high, low, last;
	int ret, magnitude;

	for (int i = 0; i < 3; i++) {
		ret = regmap_read(map, reg, &high);
		ret = ret ?: regmap_read(map, reg + 1, &low);
		ret = ret ?: regmap_read(map, reg, &last);
		if (ret)
			return ret;
		if (high == last) {
			magnitude = (high & RT9748_ADC_HIGH) << 8 | low;
			*sample = high & RT9748_ADC_NEGATIVE ? -magnitude : magnitude;
			return 0;
		}
	}
	return -EAGAIN;
}

static int lya_rt9748_measure(struct regmap *map, struct lya_scp_load_switch *result)
{
	unsigned int value;
	int ret, vbus, ibus, vbat, ibat;

	ret = regmap_write(map, RT9748_SAMPLE_ENABLE, RT9748_SAMPLE_CONFIG);
	ret = ret ?: regmap_read(map, RT9748_SAMPLE_ENABLE, &value);
	if (ret || value != RT9748_SAMPLE_CONFIG)
		return ret ?: -EIO;
	ret = regmap_write(map, RT9748_ADC_CONTROL, RT9748_ADC_CONFIG | RT9748_ADC_ENABLE);
	ret = ret ?: regmap_read(map, RT9748_ADC_CONTROL, &value);
	if (ret || !(value & RT9748_ADC_ENABLE))
		return ret ?: -EIO;
	msleep(50);
	ret = lya_rt9748_read_adc(map, RT9748_VBUS_ADC_MSB, &vbus);
	ret = ret ?: lya_rt9748_read_adc(map, RT9748_IBUS_ADC_MSB, &ibus);
	ret = ret ?: lya_rt9748_read_adc(map, RT9748_VBAT_ADC_MSB, &vbat);
	ret = ret ?: lya_rt9748_read_adc(map, RT9748_IBAT_ADC_MSB, &ibat);
	ret = ret ?: regmap_read(map, RT9748_CONTROL, &value);
	if (ret || (value & RT9748_CHARGE_ENABLE))
		return ret ?: -EIO;
	result->vbus_mv = vbus;
	result->ibus_ma = ibus;
	result->vbat_mv = vbat;
	result->ibat_ma = ibat * RT9748_ADC_RSENSE_TENTH_MOHM / LYA_RT9748_RSENSE_TENTH_MOHM;
	return 0;
}

/* The caller holds the 5 V wall source with the normal charger input isolated. */
int lya_scp_check_load_switch(struct device *consumer, struct lya_scp_load_switch *result,
			     int *restore_error)
{
	struct i2c_client *client = lya_scp_get_stage(consumer, 1);
	struct lya_scp_hardware *hw;
	int ret, value, restore;

	*restore_error = 0;
	if (!client)
		return -ENODEV;
	device_lock(&client->dev);
	hw = i2c_get_clientdata(client);
	if (client->addr != 0x67 || client->dev.driver != &lya_scp_hardware_driver.driver ||
	    !hw || !hw->rt) {
		ret = -ENODEV;
		goto put_client;
	}
	mutex_lock(&hw->lock);
	value = gpiod_get_value_cansleep(hw->rt_enable);
	if (value) {
		ret = value < 0 ? value : -EBUSY;
		goto power_off;
	}
	ret = gpiod_direction_output(hw->rt_enable, 1);
	if (!ret) {
		value = gpiod_get_value_cansleep(hw->rt_enable);
		ret = value < 0 ? value : value == 1 ? 0 : -EIO;
	}
	if (!ret) {
		msleep(50);
		ret = lya_rt9748_prepare(hw->rt, result);
		ret = ret ?: lya_rt9748_measure(hw->rt, result);
	}
power_off:
	restore = gpiod_direction_output(hw->rt_enable, 0);
	if (!restore) {
		value = gpiod_get_value_cansleep(hw->rt_enable);
		restore = value < 0 ? value : value ? -EIO : 0;
	}
	*restore_error = restore;
	mutex_unlock(&hw->lock);
put_client:
	device_unlock(&client->dev);
	put_device(&client->dev);
	return ret;
}

int lya_scp_check_inhibits(struct device *consumer, int *vac_mv)
{
	u8 data[LYA_BQ25970_ADC_BYTES];

	/* Check the load-switch stage before sampling at the inhibited pump. */
	for (int i = 1; i >= 0; i--) {
		struct i2c_client *client = lya_scp_get_stage(consumer, i);
		struct lya_scp_hardware *hw;
		unsigned int control;
		int ret;

		if (!client)
			return -ENODEV;
		device_lock(&client->dev);
		hw = i2c_get_clientdata(client);
		if (client->dev.driver != &lya_scp_hardware_driver.driver || !hw ||
		    (i == 0) != !!hw->bq ||
		    client->addr != (i == 0 ? 0x65 : 0x67)) {
			ret = -ENODEV;
		} else if (i == 0) {
			mutex_lock(&hw->lock);
			if (vac_mv) {
				ret = lya_bq25970_read_adc(hw, data);
			} else {
				ret = regmap_read(hw->bq, BQ25970_CHARGE_CONTROL, &control);
				if (!ret && (control & BQ25970_CHARGE_ENABLE))
					ret = -EBUSY;
			}
			mutex_unlock(&hw->lock);
		} else {
			ret = gpiod_get_value_cansleep(hw->rt_enable);
			if (ret > 0)
				ret = -EBUSY;
		}
		device_unlock(&client->dev);
		put_device(&client->dev);
		if (ret)
			return ret;
	}
	if (vac_mv)
		*vac_mv = (s16)get_unaligned_be16(data + BQ25970_ADC_VAC_MSB - BQ25970_ADC_IBUS_MSB);
	return 0;
}

MODULE_LICENSE("GPL");
