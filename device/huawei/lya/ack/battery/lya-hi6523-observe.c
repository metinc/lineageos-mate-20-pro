// SPDX-License-Identifier: GPL-2.0-only
/* Fixed read-only Hi6523 observations. No charging-control/IRQ register writes. */
#include <linux/i2c.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/of.h>
#include <linux/sysfs.h>

#include "lya-hi6523.h"

struct lya_hi6523 {
	struct i2c_client *client;
	struct mutex mutex;
};

static int lya_hi6523_read(struct i2c_client *client, u8 reg, u8 *data, u16 length)
{
	struct i2c_msg messages[2];
	int ret;

	if (client->addr != 0x6b || !data ||
	    !((reg == 0x04 && length == 1) || (reg == 0x06 && length == 2)))
		return -EINVAL;
	/* The only write segment selects one of the two fixed register pointers.
	 * No value is written to a charger register. Adapter locking covers both
	 * messages as one transaction; do not bypass the kernel I2C controller.
	 */
	messages[0] = (struct i2c_msg) {
		.addr = client->addr, .flags = 0, .len = 1, .buf = &reg,
	};
	messages[1] = (struct i2c_msg) {
		.addr = client->addr, .flags = I2C_M_RD, .len = length, .buf = data,
	};
	ret = i2c_transfer(client->adapter, messages, ARRAY_SIZE(messages));
	return ret == ARRAY_SIZE(messages) ? 0 : ret < 0 ? ret : -EIO;
}

static int lya_hi6523_sample(struct lya_hi6523 *charger, u8 *chip, u8 status[2])
{
	u8 id, first[2], second[2];
	unsigned int attempt;
	int ret;

	ret = lya_hi6523_read(charger->client, 0x04, &id, 1);
	if (ret)
		return ret;
	if (id != 1 && id != 2 && id != 3)
		return -ENODEV;
	for (attempt = 0; attempt < 3; attempt++) {
		ret = lya_hi6523_read(charger->client, 0x06, first, 2);
		if (ret)
			return ret;
		ret = lya_hi6523_read(charger->client, 0x06, second, 2);
		if (ret)
			return ret;
		if (memcmp(first, second, sizeof(first)))
			continue;
		*chip = id;
		memcpy(status, second, sizeof(second));
		return 0;
	}
	return -EAGAIN;
}

static ssize_t sample_show(struct device *dev, struct device_attribute *attr, char *buf)
{
	struct lya_hi6523 *charger = dev_get_drvdata(dev);
	struct lya_hi6523_status decoded;
	u8 chip, status[2];
	int ret;

	mutex_lock(&charger->mutex);
	ret = lya_hi6523_sample(charger, &chip, status);
	mutex_unlock(&charger->mutex);
	if (ret)
		return ret;
	lya_hi6523_decode(status[0], status[1], &decoded);
	return sysfs_emit(buf, "chip_id=%u status0=%u status1=%u buck_ok=%u charge_phase=%u charge_done=%u watchdog_fault=%u otg_on=%u thermal_limited=%u input_current_limited=%u input_voltage_limited=%u battery_fet_overcurrent=%u\n",
		chip, status[0], status[1], decoded.buck_ok, decoded.charge_phase,
		decoded.charge_done, decoded.watchdog_fault, decoded.otg_on,
		decoded.thermal_limited, decoded.input_current_limited,
		decoded.input_voltage_limited, decoded.battery_fet_overcurrent);
}
static DEVICE_ATTR_RO(sample);
static struct attribute *lya_hi6523_attrs[] = { &dev_attr_sample.attr, NULL };
ATTRIBUTE_GROUPS(lya_hi6523);

static int lya_hi6523_probe(struct i2c_client *client)
{
	struct lya_hi6523 *charger;
	u8 chip, status[2];
	int ret;

	if (!of_machine_is_compatible("huawei,lya") || client->addr != 0x6b ||
	    !of_property_read_bool(client->dev.of_node, "huawei,observe-charger"))
		return -EINVAL;
	if (!i2c_check_functionality(client->adapter, I2C_FUNC_I2C))
		return -EOPNOTSUPP;
	charger = devm_kzalloc(&client->dev, sizeof(*charger), GFP_KERNEL);
	if (!charger)
		return -ENOMEM;
	charger->client = client;
	mutex_init(&charger->mutex);
	ret = lya_hi6523_sample(charger, &chip, status);
	if (ret)
		return ret;
	i2c_set_clientdata(client, charger);
	dev_info(&client->dev, "Hi6523 id=%u fixed status observer; no charger configuration or watchdog service\n", chip);
	return 0;
}

static const struct of_device_id lya_hi6523_match[] = {
	{ .compatible = "huawei,lya-hi6523-observe" }, { }
};
MODULE_DEVICE_TABLE(of, lya_hi6523_match);
static struct i2c_driver lya_hi6523_driver = {
	.probe = lya_hi6523_probe,
	.driver = {
		.name = "lya-hi6523-observe", .of_match_table = lya_hi6523_match,
		.dev_groups = lya_hi6523_groups, .suppress_bind_attrs = true,
	},
};
builtin_i2c_driver(lya_hi6523_driver);
MODULE_LICENSE("GPL");
