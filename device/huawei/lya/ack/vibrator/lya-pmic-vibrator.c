// SPDX-License-Identifier: GPL-2.0-only
/* Mate 20 Pro HI6421v700 linear resonant actuator with RT5112 boost. */
#include <linux/delay.h>
#include <linux/device.h>
#include <linux/gpio/consumer.h>
#include <linux/i2c.h>
#include <linux/jiffies.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/of.h>
#include <linux/property.h>
#include <linux/regmap.h>
#include <linux/regulator/driver.h>
#include <linux/spmi.h>
#include <linux/workqueue.h>

#define RT5112_BOOST_ENABLE	0x08
#define RT5112_BOOST_VOLTAGE	0x11
#define RT5112_REVISION		0x2a
#define RT5112_BOOST_ON		BIT(0)
#define RT5112_BOOST_SEL		GENMASK(7, 2)
#define RT5112_BOOST_5V		0x50
#define RT5112_LDO_600MV	600000
#define RT5112_LDO_STEP_UV	25000
#define RT5112_LDO_VSEL		GENMASK(7, 1)
#define RT5112_BUCK_STEP_UV	12500

#define LRA_MODE		0xa000
#define LRA_BRAKE		0xa001
#define LRA_STATUS		0xa04f
#define LRA_STANDBY		0
#define LRA_RTP			1
#define LRA_MAX_MS		10000

struct lya_vibrator {
	struct spmi_device *pmic;
	struct regmap *rt5112;
	struct device *dev;
	struct class *timed_output_class;
	struct device *timed_output_dev;
	struct mutex lock;
	struct delayed_work stop;
	unsigned long until;
	bool active;
	bool boosted;
	bool suspended;
};

static int lya_vibrator_write(struct lya_vibrator *vib, u16 reg, u8 value)
{
	return spmi_ext_register_writel(vib->pmic, reg, &value, 1);
}

static int lya_vibrator_stop(struct lya_vibrator *vib)
{
	u8 status;
	int ret = 0, rc;

	if (vib->active) {
		ret = lya_vibrator_write(vib, LRA_BRAKE, 1);
		rc = spmi_ext_register_readl(vib->pmic, LRA_STATUS, &status, 1);
		if (!rc)
			dev_dbg(vib->dev, "LRA brake status %#x\n", status);
		for (int i = 0; !rc && status && i < 100; i++) {
			usleep_range(1000, 1500);
			rc = spmi_ext_register_readl(vib->pmic, LRA_STATUS, &status, 1);
		}
		rc = lya_vibrator_write(vib, LRA_MODE, LRA_STANDBY);
		vib->active = rc != 0;
		if (!ret)
			ret = rc;
	}
	if (vib->boosted) {
		rc = regmap_clear_bits(vib->rt5112, RT5112_BOOST_ENABLE, RT5112_BOOST_ON);
		if (!rc)
			vib->boosted = false;
		usleep_range(5000, 6000);
		if (!ret)
			ret = rc;
	}
	return ret;
}

static int lya_vibrator_start(struct lya_vibrator *vib)
{
	/* LYA's EMUI 9 1400 mV setting, including the on-board gate values. */
	static const struct { u16 reg; u8 value; } setup[] = {
		{ 0xa010, 0x90 }, { 0xa011, 0x06 },
		{ 0xa00d, 0x90 }, { 0xa00e, 0x06 },
		{ 0xa01a, 0xf2 }, { 0xa01b, 0x02 },
		{ 0xa002, 0x94 }, { 0xa013, 0x40 }, { 0xa014, 0x09 },
		{ 0xa01c, 0xa0 }, { 0xa01d, 0x00 },
		{ 0xa01e, 0x60 }, { 0xa01f, 0x00 },
		{ 0xa020, 0x20 }, { 0xa021, 0x00 },
	};
	int ret;

	if (vib->active && vib->boosted)
		return 0;
	ret = regmap_update_bits(vib->rt5112, RT5112_BOOST_VOLTAGE,
				 RT5112_BOOST_SEL, RT5112_BOOST_5V);
	if (ret)
		return ret;
	vib->boosted = true;
	ret = regmap_set_bits(vib->rt5112, RT5112_BOOST_ENABLE, RT5112_BOOST_ON);
	if (ret)
		return ret;
	usleep_range(2000, 2500);
	for (unsigned int i = 0; i < ARRAY_SIZE(setup); i++) {
		ret = lya_vibrator_write(vib, setup[i].reg, setup[i].value);
		if (ret)
			return ret;
	}
	ret = lya_vibrator_write(vib, LRA_MODE, LRA_STANDBY);
	if (ret)
		return ret;
	vib->active = true;
	return lya_vibrator_write(vib, LRA_MODE, LRA_RTP);
}

static void lya_vibrator_expire(struct work_struct *work)
{
	struct lya_vibrator *vib = container_of(to_delayed_work(work),
					       struct lya_vibrator, stop);

	unsigned long now;

	mutex_lock(&vib->lock);
	now = jiffies;
	if (!vib->suspended && time_before(now, vib->until))
		mod_delayed_work(system_wq, &vib->stop, vib->until - now);
	else if (lya_vibrator_stop(vib))
		dev_err(vib->dev, "failed to stop vibrator\n");
	mutex_unlock(&vib->lock);
}

static ssize_t pulse_ms_store(struct device *dev, struct device_attribute *attr,
			      const char *buf, size_t count)
{
	struct lya_vibrator *vib = dev_get_drvdata(dev);
	unsigned int ms;
	int ret;

	ret = kstrtouint(buf, 10, &ms);
	if (ret)
		return ret;
	if (ms > LRA_MAX_MS)
		return -ERANGE;

	mutex_lock(&vib->lock);
	if (ms && vib->suspended) {
		ret = -EBUSY;
	} else if (ms) {
		ret = lya_vibrator_start(vib);
		if (!ret) {
			unsigned long delay = msecs_to_jiffies(ms);

			vib->until = jiffies + delay;
			mod_delayed_work(system_wq, &vib->stop, delay);
		} else if (lya_vibrator_stop(vib)) {
			dev_err(dev, "failed to unwind vibrator start\n");
		}
	} else {
		vib->until = jiffies;
		cancel_delayed_work(&vib->stop);
		ret = lya_vibrator_stop(vib);
	}
	mutex_unlock(&vib->lock);

	return ret ? ret : count;
}
static DEVICE_ATTR_WO(pulse_ms);

static struct attribute *lya_vibrator_attrs[] = {
	&dev_attr_pulse_ms.attr,
	NULL,
};

static umode_t lya_vibrator_visible(struct kobject *kobj, struct attribute *attr, int index)
{
	struct lya_vibrator *vib = dev_get_drvdata(kobj_to_dev(kobj));

	return vib->pmic ? attr->mode : 0;
}

static const struct attribute_group lya_vibrator_group = {
	.attrs = lya_vibrator_attrs,
	.is_visible = lya_vibrator_visible,
};
__ATTRIBUTE_GROUPS(lya_vibrator);

static ssize_t enable_show(struct device *dev, struct device_attribute *attr, char *buf)
{
	struct lya_vibrator *vib = dev_get_drvdata(dev);
	unsigned long now;
	unsigned int remaining = 0;

	mutex_lock(&vib->lock);
	now = jiffies;
	if (vib->active && !vib->suspended && time_before(now, vib->until))
		remaining = jiffies_to_msecs(vib->until - now);
	mutex_unlock(&vib->lock);

	return sysfs_emit(buf, "%u\n", remaining);
}

static DEVICE_ATTR(enable, 0644, enable_show, pulse_ms_store);

static struct attribute *lya_timed_output_attrs[] = {
	&dev_attr_enable.attr,
	NULL,
};
ATTRIBUTE_GROUPS(lya_timed_output);

static void lya_timed_output_unregister(void *data)
{
	struct lya_vibrator *vib = data;

	if (vib->timed_output_dev)
		device_unregister(vib->timed_output_dev);
	class_destroy(vib->timed_output_class);
}

static int lya_vibrator_register_timed_output(struct lya_vibrator *vib)
{
	struct class *class;
	struct device *dev;
	int ret;

	class = class_create("timed_output");
	if (IS_ERR(class))
		return PTR_ERR(class);
	vib->timed_output_class = class;
	ret = devm_add_action_or_reset(vib->dev, lya_timed_output_unregister, vib);
	if (ret)
		return ret;
	dev = device_create_with_groups(class, NULL, 0, vib, lya_timed_output_groups,
					"vibrator");
	if (IS_ERR(dev))
		return PTR_ERR(dev);
	vib->timed_output_dev = dev;
	return 0;
}

static const struct regulator_ops rt5112_camera_ops = {
	.enable = regulator_enable_regmap,
	.disable = regulator_disable_regmap,
	.is_enabled = regulator_is_enabled_regmap,
	.get_voltage_sel = regulator_get_voltage_sel_regmap,
	.set_voltage_sel = regulator_set_voltage_sel_regmap,
	.list_voltage = regulator_list_voltage_linear,
	.map_voltage = regulator_map_voltage_linear,
};

#define RT5112_CAMERA_RAIL(_name, _id, _enable, _vsel, _mask, _step, _levels) { \
	.name = _name, .of_match = _name, .regulators_node = "regulators", \
	.id = _id, .type = REGULATOR_VOLTAGE, .owner = THIS_MODULE, \
	.ops = &rt5112_camera_ops, .min_uV = RT5112_LDO_600MV, \
	.uV_step = _step, .n_voltages = _levels, \
	.vsel_reg = _vsel, .vsel_mask = _mask, \
	.enable_reg = _enable, .enable_mask = BIT(7), \
}

static const struct regulator_desc rt5112_camera_rails[] = {
	RT5112_CAMERA_RAIL("ldo1", 0, 0x01, 0x0d, RT5112_LDO_VSEL, RT5112_LDO_STEP_UV, 128),
	RT5112_CAMERA_RAIL("ldo2", 1, 0x02, 0x0e, RT5112_LDO_VSEL, RT5112_LDO_STEP_UV, 128),
	RT5112_CAMERA_RAIL("ldo3", 2, 0x03, 0x0f, RT5112_LDO_VSEL, RT5112_LDO_STEP_UV, 128),
	RT5112_CAMERA_RAIL("ldo4", 3, 0x04, 0x10, RT5112_LDO_VSEL, RT5112_LDO_STEP_UV, 128),
	RT5112_CAMERA_RAIL("buck1", 4, 0x00, 0x0c, GENMASK(7, 0), RT5112_BUCK_STEP_UV, 217),
};

static int rt5112_register_camera_rails(struct device *dev, struct regmap *map)
{
	struct regulator_config config = { .dev = dev, .regmap = map };
	unsigned int control[ARRAY_SIZE(rt5112_camera_rails)];
	unsigned int selector[ARRAY_SIZE(rt5112_camera_rails)];
	unsigned int i;
	int ret;

	for (i = 0; i < ARRAY_SIZE(rt5112_camera_rails); i++) {
		const struct regulator_desc *rail = &rt5112_camera_rails[i];

		ret = regmap_read(map, rail->enable_reg, &control[i]);
		if (!ret)
			ret = regmap_read(map, rail->vsel_reg, &selector[i]);
		if (ret)
			return ret;
		if (control[i] & rail->enable_mask)
			return dev_err_probe(dev, -EBUSY, "%s is already enabled\n", rail->name);
	}
	for (i = 0; i < ARRAY_SIZE(rt5112_camera_rails); i++) {
		const struct regulator_desc *rail = &rt5112_camera_rails[i];
		struct regulator_dev *rdev = devm_regulator_register(dev, rail, &config);

		if (IS_ERR(rdev))
			return dev_err_probe(dev, PTR_ERR(rdev), "%s registration failed\n", rail->name);
		dev_info(dev, "RT5112 camera %s idle ctrl=%#x selector=%#x\n",
			 rail->name, control[i], selector[i]);
	}
	return 0;
}

static void lya_vibrator_put_pmic(void *data)
{
	put_device(&((struct spmi_device *)data)->dev);
}

static int lya_vibrator_match_lra(struct device *dev, struct lya_vibrator *vib)
{
	struct device_node *node;
	u8 mode;
	int ret;

	node = of_parse_phandle(dev->of_node, "hisilicon,pmic", 0);
	if (!node)
		return -EINVAL;
	vib->pmic = spmi_find_device_by_of_node(node);
	of_node_put(node);
	if (!vib->pmic)
		return -EPROBE_DEFER;
	ret = devm_add_action_or_reset(dev, lya_vibrator_put_pmic, vib->pmic);
	if (ret)
		return ret;
	if (vib->pmic->usid != 9 ||
	    !device_property_read_bool(&vib->pmic->ctrl->dev, "hisilicon,allow-writes"))
		return -EPERM;
	ret = spmi_ext_register_readl(vib->pmic, LRA_MODE, &mode, 1);
	if (ret)
		return dev_err_probe(dev, ret, "LRA mode unavailable\n");
	if (mode != LRA_STANDBY)
		return dev_err_probe(dev, -EBUSY, "LRA mode is %#x\n", mode);
	return 0;
}

static int lya_vibrator_probe(struct i2c_client *client)
{
	static const struct regmap_config config = {
		.reg_bits = 8,
		.val_bits = 8,
		.max_register = RT5112_REVISION,
	};
	struct device *dev = &client->dev;
	struct gpio_desc *enable;
	struct lya_vibrator *vib;
	unsigned int revision, voltage, boost;
	int ret;

	if (!of_machine_is_compatible("huawei,lya") || client->addr != 0x20)
		return -ENODEV;

	vib = devm_kzalloc(dev, sizeof(*vib), GFP_KERNEL);
	if (!vib)
		return -ENOMEM;
	if (!device_property_read_bool(dev, "huawei,disable-haptics")) {
		ret = lya_vibrator_match_lra(dev, vib);
		if (ret)
			return ret;
	}

	enable = devm_gpiod_get(dev, "enable", GPIOD_OUT_HIGH);
	if (IS_ERR(enable))
		return dev_err_probe(dev, PTR_ERR(enable), "RT5112 enable unavailable\n");
	usleep_range(1000, 1500);
	vib->rt5112 = devm_regmap_init_i2c(client, &config);
	if (IS_ERR(vib->rt5112))
		return PTR_ERR(vib->rt5112);
	ret = regmap_read(vib->rt5112, RT5112_REVISION, &revision);
	if (!ret)
		ret = regmap_read(vib->rt5112, RT5112_BOOST_VOLTAGE, &voltage);
	if (!ret)
		ret = regmap_read(vib->rt5112, RT5112_BOOST_ENABLE, &boost);
	if (ret)
		return dev_err_probe(dev, ret, "RT5112 identity/boost read failed\n");
	if (vib->pmic && (boost & RT5112_BOOST_ON))
		return dev_err_probe(dev, -EBUSY, "RT5112 boost already enabled\n");
	if (device_property_read_bool(dev, "huawei,enable-camera-rails")) {
		if (revision != 2)
			return dev_err_probe(dev, -ENODEV, "unexpected RT5112 revision %#x\n", revision);
		ret = rt5112_register_camera_rails(dev, vib->rt5112);
		if (ret)
			return ret;
	}

	vib->dev = dev;
	mutex_init(&vib->lock);
	INIT_DELAYED_WORK(&vib->stop, lya_vibrator_expire);
	i2c_set_clientdata(client, vib);
	if (vib->pmic) {
		ret = lya_vibrator_register_timed_output(vib);
		if (ret)
			return dev_err_probe(dev, ret, "timed-output registration failed\n");
		dev_info(dev, "LRA standby, RT5112 revision %#x voltage %#x enable %#x\n",
			 revision, voltage, boost);
	} else {
		dev_info(dev, "RT5112 revision %#x, camera regulators registered\n", revision);
	}
	return 0;
}

static int lya_vibrator_suspend(struct device *dev)
{
	struct lya_vibrator *vib = dev_get_drvdata(dev);
	int ret;

	if (!vib->pmic)
		return 0;
	mutex_lock(&vib->lock);
	vib->suspended = true;
	cancel_delayed_work(&vib->stop);
	ret = lya_vibrator_stop(vib);
	if (ret)
		vib->suspended = false;
	mutex_unlock(&vib->lock);
	return ret;
}

static int lya_vibrator_resume(struct device *dev)
{
	struct lya_vibrator *vib = dev_get_drvdata(dev);

	if (!vib->pmic)
		return 0;
	mutex_lock(&vib->lock);
	vib->suspended = false;
	mutex_unlock(&vib->lock);
	return 0;
}

static void lya_vibrator_shutdown(struct i2c_client *client)
{
	struct lya_vibrator *vib = i2c_get_clientdata(client);

	if (!vib->pmic)
		return;
	mutex_lock(&vib->lock);
	vib->suspended = true;
	if (lya_vibrator_stop(vib))
		dev_err(vib->dev, "failed to stop vibrator at shutdown\n");
	mutex_unlock(&vib->lock);
	cancel_delayed_work_sync(&vib->stop);
}

static DEFINE_SIMPLE_DEV_PM_OPS(lya_vibrator_pm, lya_vibrator_suspend, lya_vibrator_resume);

static const struct of_device_id lya_vibrator_of_match[] = {
	{ .compatible = "huawei,lya-pmic-vibrator" },
	{}
};
MODULE_DEVICE_TABLE(of, lya_vibrator_of_match);

static struct i2c_driver lya_vibrator_driver = {
	.driver = {
		.name = "lya-pmic-vibrator",
		.of_match_table = lya_vibrator_of_match,
		.dev_groups = lya_vibrator_groups,
		.pm = pm_sleep_ptr(&lya_vibrator_pm),
		.suppress_bind_attrs = true,
	},
	.probe = lya_vibrator_probe,
	.remove = lya_vibrator_shutdown,
	.shutdown = lya_vibrator_shutdown,
};
builtin_i2c_driver(lya_vibrator_driver);
MODULE_LICENSE("GPL");
