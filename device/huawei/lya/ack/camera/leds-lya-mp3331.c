// SPDX-License-Identifier: GPL-2.0-only
/* MP3331 torch and software-triggered flash on the Huawei LYA rear camera. */
#include <linux/bits.h>
#include <linux/i2c.h>
#include <linux/leds.h>
#include <linux/module.h>
#include <linux/regmap.h>

#define MP3331_CHIP_ID		0x00
#define MP3331_MODE		0x01
#define MP3331_PEAK_CURRENT	0x02
#define MP3331_TIMER		0x03
#define MP3331_LOW_VOLTAGE	0x04
#define MP3331_THERMAL_RAMP	0x05
#define MP3331_FLASH_CURRENT	0x06
#define MP3331_TORCH_CURRENT	0x0a
#define MP3331_FAULT_HIGH	0x0b
#define MP3331_FAULT_LOW	0x0c

#define MP3331_ID_MASK		GENMASK(7, 3)
#define MP3331_ID		0x18
#define MP3331_STANDBY		0xa0
#define MP3331_TORCH_PREPARE	0x84
#define MP3331_FLASH_PREPARE	0x86
#define MP3331_LED_ENABLE	BIT(4)
#define MP3331_TORCH_LEVEL	0x05 /* LYA stock setting: 158.5 mA */
#define MP3331_FLASH_LEVEL	0x08 /* 253.6 mA, below Huawei's 760.8 mA default */
#define MP3331_TIMER_600MS	0xb2 /* Reset output after timeout, 2 MHz. */

struct lya_torch {
	struct regmap *map;
	struct led_classdev led;
	struct device_link *power_link;
	struct mutex io_lock;
};

static int mp3331_clear_faults(struct regmap *map)
{
	unsigned int fault;
	int ret;

	ret = regmap_read(map, MP3331_FAULT_HIGH, &fault);
	if (ret)
		return ret;

	return regmap_read(map, MP3331_FAULT_LOW, &fault);
}

static int mp3331_standby(struct regmap *map)
{
	int ret = mp3331_clear_faults(map);
	int off = regmap_write(map, MP3331_MODE, MP3331_STANDBY);

	return off ?: ret;
}

static int lya_torch_set(struct led_classdev *led, enum led_brightness brightness)
{
	struct lya_torch *torch = container_of(led, struct lya_torch, led);
	struct regmap *map = torch->map;
	int ret;

	guard(mutex)(&torch->io_lock);
	if (!brightness)
		return mp3331_standby(map);

	ret = mp3331_clear_faults(map);
	if (!ret)
		ret = regmap_write(map, MP3331_MODE, MP3331_TORCH_PREPARE);
	if (!ret)
		ret = regmap_write(map, MP3331_TORCH_CURRENT, MP3331_TORCH_LEVEL);
	if (!ret)
		ret = regmap_write(map, MP3331_MODE, MP3331_TORCH_PREPARE | MP3331_LED_ENABLE);
	if (ret)
		mp3331_standby(map);

	return ret;
}

static enum led_brightness lya_torch_get(struct led_classdev *led)
{
	struct lya_torch *torch = container_of(led, struct lya_torch, led);
	unsigned int mode;
	int ret;

	ret = regmap_read(torch->map, MP3331_MODE, &mode);
	if (ret)
		return ret;

	return mode == (MP3331_TORCH_PREPARE | MP3331_LED_ENABLE);
}

/* The camera HAL needs to report the outcome of the I2C write to its caller. */
static ssize_t torch_mode_show(struct device *dev, struct device_attribute *attr,
			       char *buf)
{
	struct led_classdev *led = dev_get_drvdata(dev);
	int mode = lya_torch_get(led);

	return mode < 0 ? mode : sysfs_emit(buf, "%d\n", mode);
}

static ssize_t torch_mode_store(struct device *dev, struct device_attribute *attr,
				const char *buf, size_t count)
{
	struct led_classdev *led = dev_get_drvdata(dev);
	bool on;
	int ret;

	ret = kstrtobool(buf, &on);
	if (ret)
		return ret;

	mutex_lock(&led->led_access);
	flush_work(&led->set_brightness_work);
	ret = led->flags & LED_SUSPENDED ? -EBUSY : led_set_brightness_sync(led, on);
	mutex_unlock(&led->led_access);

	return ret ? ret : count;
}
static DEVICE_ATTR_RW(torch_mode);

static int mp3331_flash_active(struct regmap *map)
{
	unsigned int mode;
	int ret = regmap_read(map, MP3331_MODE, &mode);

	return ret ?: (mode == (MP3331_FLASH_PREPARE | MP3331_LED_ENABLE));
}

static ssize_t flash_mode_show(struct device *dev, struct device_attribute *attr, char *buf)
{
	struct led_classdev *led = dev_get_drvdata(dev);
	struct lya_torch *torch = container_of(led, struct lya_torch, led);
	int active;

	guard(mutex)(&torch->io_lock);
	active = mp3331_flash_active(torch->map);
	return active < 0 ? active : sysfs_emit(buf, "%d\n", active);
}

static int mp3331_fire(struct regmap *map)
{
	unsigned int mode;
	int ret = regmap_read(map, MP3331_MODE, &mode);

	if (ret)
		return ret;
	if (mode & MP3331_LED_ENABLE)
		return -EBUSY;
	ret = mp3331_clear_faults(map);
	if (!ret)
		ret = regmap_write(map, MP3331_MODE, MP3331_FLASH_PREPARE);
	if (!ret)
		ret = regmap_write(map, MP3331_FLASH_CURRENT, MP3331_FLASH_LEVEL);
	if (!ret)
		ret = regmap_write(map, MP3331_TIMER, MP3331_TIMER_600MS);
	if (!ret)
		ret = regmap_write(map, MP3331_MODE, MP3331_FLASH_PREPARE | MP3331_LED_ENABLE);
	if (ret)
		mp3331_standby(map);
	return ret;
}

static ssize_t flash_mode_store(struct device *dev, struct device_attribute *attr,
				const char *buf, size_t count)
{
	struct led_classdev *led = dev_get_drvdata(dev);
	struct lya_torch *torch = container_of(led, struct lya_torch, led);
	bool on;
	int ret = kstrtobool(buf, &on);

	if (ret)
		return ret;
	guard(mutex)(&led->led_access);
	flush_work(&led->set_brightness_work);
	guard(mutex)(&torch->io_lock);
	if (on)
		ret = led->flags & LED_SUSPENDED ? -EBUSY : mp3331_fire(torch->map);
	else {
		ret = mp3331_flash_active(torch->map);
		if (ret != 0) {
			int off = mp3331_standby(torch->map);

			ret = off ?: min(ret, 0);
		}
	}
	return ret ? ret : count;
}
static DEVICE_ATTR_RW(flash_mode);

static struct attribute *lya_torch_attrs[] = {
	&dev_attr_torch_mode.attr,
	&dev_attr_flash_mode.attr,
	NULL,
};
ATTRIBUTE_GROUPS(lya_torch);

static const struct regmap_config mp3331_regmap = {
	.reg_bits = 8,
	.val_bits = 8,
	.max_register = MP3331_FAULT_LOW,
};

static const struct reg_sequence mp3331_setup[] = {
	{ MP3331_PEAK_CURRENT, 0x0b },
	{ MP3331_TIMER, MP3331_TIMER_600MS },
	{ MP3331_LOW_VOLTAGE, 0x5f },
	{ MP3331_THERMAL_RAMP, 0xf4 },
	{ MP3331_TORCH_CURRENT, MP3331_TORCH_LEVEL },
};

static void lya_torch_unregister(void *data)
{
	struct lya_torch *torch = data;

	if (torch->power_link)
		device_link_del(torch->power_link);
	led_classdev_unregister(&torch->led);
}

static int lya_torch_probe(struct i2c_client *client)
{
	struct device *dev = &client->dev;
	struct lya_torch *torch;
	unsigned int id;
	int ret;

	torch = devm_kzalloc(dev, sizeof(*torch), GFP_KERNEL);
	if (!torch)
		return -ENOMEM;

	mutex_init(&torch->io_lock);
	torch->map = devm_regmap_init_i2c(client, &mp3331_regmap);
	if (IS_ERR(torch->map))
		return PTR_ERR(torch->map);

	ret = regmap_read(torch->map, MP3331_CHIP_ID, &id);
	if (ret)
		return dev_err_probe(dev, ret, "cannot read MP3331 ID\n");
	if ((id & MP3331_ID_MASK) != MP3331_ID)
		return dev_err_probe(dev, -ENODEV, "unexpected MP3331 ID %#x\n", id);

	ret = mp3331_standby(torch->map);
	if (!ret)
		ret = regmap_multi_reg_write(torch->map, mp3331_setup, ARRAY_SIZE(mp3331_setup));
	if (ret)
		return dev_err_probe(dev, ret, "cannot initialize MP3331 torch\n");

	i2c_set_clientdata(client, torch);
	torch->led.name = "white:torch";
	torch->led.max_brightness = 1;
	torch->led.brightness_set_blocking = lya_torch_set;
	torch->led.brightness_get = lya_torch_get;
	torch->led.groups = lya_torch_groups;
	torch->led.flags = LED_CORE_SUSPENDRESUME | LED_REJECT_NAME_CONFLICT;
	/* Keep the LED control path independent of I2C adapter numbering. */
	ret = led_classdev_register(NULL, &torch->led);
	if (ret)
		return ret;
	ret = devm_add_action_or_reset(dev, lya_torch_unregister, torch);
	if (ret)
		return ret;
	/* The LED's suspend callback must issue standby before I2C suspends. */
	torch->power_link = device_link_add(torch->led.dev, dev, DL_FLAG_STATELESS);
	if (!torch->power_link)
		return -ENOMEM;
	dev_info(dev, "MP3331 ID %#x, torch ready\n", id);
	return 0;
}

static void lya_torch_shutdown(struct i2c_client *client)
{
	struct lya_torch *torch = i2c_get_clientdata(client);

	led_classdev_suspend(&torch->led);
}

static const struct of_device_id lya_torch_of_match[] = {
	{ .compatible = "huawei,lya-mp3331-torch" },
	{}
};
MODULE_DEVICE_TABLE(of, lya_torch_of_match);

static struct i2c_driver lya_torch_driver = {
	.driver = {
		.name = "lya-mp3331-torch",
		.of_match_table = lya_torch_of_match,
	},
	.probe = lya_torch_probe,
	.shutdown = lya_torch_shutdown,
};
module_i2c_driver(lya_torch_driver);

MODULE_DESCRIPTION("Huawei LYA MP3331 torch");
MODULE_LICENSE("GPL");
