// SPDX-License-Identifier: GPL-2.0-only
/* Normal-world power and IRQ interface for the LYA Goodix optical sensor. */
#include <linux/delay.h>
#include <linux/fs.h>
#include <linux/gpio/consumer.h>
#include <linux/interrupt.h>
#include <linux/ktime.h>
#include <linux/lya-fingerprint-hbm.h>
#include <linux/miscdevice.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/pm_wakeup.h>
#include <linux/property.h>
#include <linux/spmi.h>
#include <linux/uaccess.h>
#include <linux/wait.h>

#define LDO34_ENABLE	0x33
#define LDO34_VSEL	0x76
#define LDO34_ON	BIT(0)
#define LDO34_ECO	BIT(4)
#define LDO34_3300MV	4

/* Huawei's ioctl encodings omit the size and direction of pointer arguments. */
#define FP_ENABLE_IRQ	_IO('f', 1)
#define FP_DISABLE_IRQ	_IO('f', 2)
#define FP_GET_IRQ	_IO('f', 4)
#define FP_SET_WAKELOCK	_IO('f', 5)
#define FP_CHECK_HBM	_IO('f', 8)
#define FP_RESET_HBM	_IO('f', 9)
#define FP_POWEROFF	_IO('f', 10)
#define FP_SET_UD_ID	_IO('f', 12)

/* This board has a single optical sensor and a single TE-producing panel. */
static DEFINE_SPINLOCK(lya_hbm_lock);
static DECLARE_WAIT_QUEUE_HEAD(lya_hbm_wait);
static u64 lya_hbm_arm_ns;
static unsigned int lya_hbm_frames;
static bool lya_hbm_ready;

void lya_fingerprint_hbm_arm(void)
{
	unsigned long flags;

	spin_lock_irqsave(&lya_hbm_lock, flags);
	lya_hbm_arm_ns = ktime_get_ns();
	lya_hbm_frames = 2;
	lya_hbm_ready = false;
	spin_unlock_irqrestore(&lya_hbm_lock, flags);
}

void lya_fingerprint_hbm_cancel(void)
{
	unsigned long flags;

	spin_lock_irqsave(&lya_hbm_lock, flags);
	lya_hbm_arm_ns = 0;
	lya_hbm_frames = 0;
	lya_hbm_ready = false;
	spin_unlock_irqrestore(&lya_hbm_lock, flags);
}

bool lya_fingerprint_hbm_illuminated(void)
{
	unsigned long flags;
	bool illuminated;

	spin_lock_irqsave(&lya_hbm_lock, flags);
	illuminated = lya_hbm_arm_ns && !lya_hbm_frames;
	spin_unlock_irqrestore(&lya_hbm_lock, flags);
	return illuminated;
}

void lya_fingerprint_hbm_te(u64 timestamp_ns)
{
	unsigned long flags;
	bool notify = false;

	spin_lock_irqsave(&lya_hbm_lock, flags);
	if (lya_hbm_frames && timestamp_ns > lya_hbm_arm_ns) {
		lya_hbm_frames--;
		if (!lya_hbm_frames) {
			lya_hbm_ready = true;
			notify = true;
		}
	}
	spin_unlock_irqrestore(&lya_hbm_lock, flags);
	if (notify)
		wake_up_interruptible(&lya_hbm_wait);
}

static bool lya_fp_consume_hbm(void)
{
	unsigned long flags;
	bool ready;

	spin_lock_irqsave(&lya_hbm_lock, flags);
	ready = lya_hbm_ready;
	lya_hbm_ready = false;
	spin_unlock_irqrestore(&lya_hbm_lock, flags);
	return ready;
}

struct lya_fp {
	struct device *dev;
	struct miscdevice misc;
	struct gpio_desc *enable;
	struct gpio_desc *irq_gpio;
	struct mutex lock;
	int irq;
	bool irq_enabled;
	bool wake_on_irq;
	unsigned int sensor_id;
};

static ssize_t irq_show(struct device *dev, struct device_attribute *attr, char *buf)
{
	struct lya_fp *fp = dev_get_drvdata(dev);
	int level = gpiod_get_value_cansleep(fp->irq_gpio);

	return level < 0 ? level : sysfs_emit(buf, "%d\n", level);
}
static DEVICE_ATTR(irq, 0400, irq_show, NULL);

static ssize_t ud_fingerprint_chip_info_show(struct device *dev,
					     struct device_attribute *attr, char *buf)
{
	struct lya_fp *fp = dev_get_drvdata(dev);
	unsigned int id = READ_ONCE(fp->sensor_id);

	if (id == 0x1204)
		return sysfs_emit(buf, "GOODIX1204--NN\n");
	return sysfs_emit(buf, "NA--NN\n");
}
static DEVICE_ATTR(ud_fingerprint_chip_info, 0400, ud_fingerprint_chip_info_show, NULL);

static struct attribute *lya_fp_attrs[] = {
	&dev_attr_irq.attr,
	&dev_attr_ud_fingerprint_chip_info.attr,
	NULL,
};
ATTRIBUTE_GROUPS(lya_fp);

static irqreturn_t lya_fp_irq(int irq, void *data)
{
	struct lya_fp *fp = data;

	if (READ_ONCE(fp->wake_on_irq))
		pm_wakeup_event(fp->dev, 1000);
	sysfs_notify(&fp->dev->kobj, NULL, "irq");
	return IRQ_HANDLED;
}

static long lya_fp_ioctl(struct file *file, unsigned int cmd, unsigned long arg)
{
	struct lya_fp *fp = container_of(file->private_data, struct lya_fp, misc);
	unsigned int __user *value = (unsigned int __user *)arg;
	unsigned int input;
	bool enable;
	int level;
	long waited;

	switch (cmd) {
	case FP_ENABLE_IRQ:
	case FP_DISABLE_IRQ:
		enable = cmd == FP_ENABLE_IRQ;
		mutex_lock(&fp->lock);
		if (enable != fp->irq_enabled) {
			if (enable)
				enable_irq(fp->irq);
			else
				disable_irq(fp->irq);
			fp->irq_enabled = enable;
		}
		mutex_unlock(&fp->lock);
		return 0;
	case FP_GET_IRQ:
		level = gpiod_get_value_cansleep(fp->irq_gpio);
		return level < 0 ? level : put_user((unsigned int)level, value);
	case FP_SET_WAKELOCK:
		if (get_user(input, value))
			return -EFAULT;
		WRITE_ONCE(fp->wake_on_irq, input == 1);
		return 0;
	case FP_CHECK_HBM:
		waited = wait_event_interruptible_timeout(lya_hbm_wait,
					lya_fp_consume_hbm(), msecs_to_jiffies(550));
		if (waited < 0)
			return waited;
		return waited ? 0 : -EFAULT;
	case FP_RESET_HBM:
		lya_fp_consume_hbm();
		return 0;
	case FP_POWEROFF:
		return gpiod_set_value_cansleep(fp->enable, 0);
	case FP_SET_UD_ID:
		if (get_user(input, value))
			return -EFAULT;
		WRITE_ONCE(fp->sensor_id, input);
		return 0;
	default:
		return -ENOTTY;
	}
}

static const struct file_operations lya_fp_fops = {
	.owner = THIS_MODULE,
	.open = nonseekable_open,
	.unlocked_ioctl = lya_fp_ioctl,
	.compat_ioctl = compat_ptr_ioctl,
};

static int lya_fp_pmic_update(struct spmi_device *pmic, u16 reg, u8 mask, u8 value)
{
	u8 old, readback;
	int ret;

	ret = spmi_ext_register_readl(pmic, reg, &old, 1);
	if (ret)
		return ret;
	value = (old & ~mask) | value;
	if (old != value) {
		ret = spmi_ext_register_writel(pmic, reg, &value, 1);
		if (ret)
			return ret;
	}
	ret = spmi_ext_register_readl(pmic, reg, &readback, 1);
	if (ret)
		return ret;
	return ((readback ^ value) & mask) ? -EIO : 0;
}

static int lya_fp_prepare_supply(struct device *dev)
{
	struct device_node *np;
	struct spmi_device *pmic;
	int ret;

	np = of_parse_phandle(dev->of_node, "hisilicon,pmic", 0);
	if (!np)
		return -EINVAL;
	pmic = spmi_find_device_by_of_node(np);
	of_node_put(np);
	if (!pmic)
		return -EPROBE_DEFER;

	/* Stock LDO34 is always on. GPIO53 isolates the load on fault. */
	if (pmic->usid != 9 ||
	    !device_property_read_bool(&pmic->ctrl->dev, "hisilicon,allow-writes")) {
		ret = -EPERM;
		goto out;
	}
	ret = lya_fp_pmic_update(pmic, LDO34_VSEL, GENMASK(2, 0), LDO34_3300MV);
	if (!ret)
		ret = lya_fp_pmic_update(pmic, LDO34_ENABLE, LDO34_ON | LDO34_ECO, LDO34_ON);
out:
	put_device(&pmic->dev);
	return ret;
}

static void lya_fp_power_off(void *data)
{
	struct lya_fp *fp = data;

	gpiod_set_value_cansleep(fp->enable, 0);
}

static void lya_fp_wakeup_disable(void *data)
{
	device_init_wakeup(data, false);
}

static void lya_fp_remove_misc(void *data)
{
	misc_deregister(data);
}

static int lya_fp_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct lya_fp *fp;
	int ret;

	if (!of_machine_is_compatible("huawei,lya"))
		return -ENODEV;

	fp = devm_kzalloc(dev, sizeof(*fp), GFP_KERNEL);
	if (!fp)
		return -ENOMEM;
	fp->dev = dev;
	mutex_init(&fp->lock);
	platform_set_drvdata(pdev, fp);

	fp->irq_gpio = devm_gpiod_get(dev, "irq", GPIOD_IN);
	if (IS_ERR(fp->irq_gpio))
		return dev_err_probe(dev, PTR_ERR(fp->irq_gpio), "sensor IRQ GPIO\n");
	fp->irq = gpiod_to_irq(fp->irq_gpio);
	if (fp->irq < 0)
		return dev_err_probe(dev, fp->irq, "sensor IRQ mapping\n");
	fp->enable = devm_gpiod_get(dev, "enable", GPIOD_ASIS);
	if (IS_ERR(fp->enable))
		return dev_err_probe(dev, PTR_ERR(fp->enable), "sensor load switch GPIO\n");

	ret = device_init_wakeup(dev, true);
	if (ret)
		return ret;
	ret = devm_add_action_or_reset(dev, lya_fp_wakeup_disable, dev);
	if (ret)
		return ret;
	ret = devm_request_threaded_irq(dev, fp->irq, NULL, lya_fp_irq,
				       IRQF_TRIGGER_RISING | IRQF_ONESHOT | IRQF_NO_AUTOEN,
				       "fingerprint", fp);
	if (ret)
		return dev_err_probe(dev, ret, "sensor interrupt\n");

	ret = lya_fp_prepare_supply(dev);
	if (ret)
		return dev_err_probe(dev, ret, "sensor LDO34\n");
	ret = gpiod_direction_output(fp->enable, 1);
	if (ret)
		return dev_err_probe(dev, ret, "sensor load switch enable\n");
	ret = devm_add_action_or_reset(dev, lya_fp_power_off, fp);
	if (ret)
		return ret;
	/* Stock's 10 ms startup interval. SPI2, reset and CS belong to firmware. */
	msleep(10);
	ret = gpiod_get_value_cansleep(fp->enable);
	if (ret != 1)
		return dev_err_probe(dev, ret < 0 ? ret : -EIO, "sensor load switch readback\n");

	fp->misc = (struct miscdevice) {
		.minor = MISC_DYNAMIC_MINOR,
		.name = "fingerprint",
		.fops = &lya_fp_fops,
		.parent = dev,
		.mode = 0600,
	};
	ret = misc_register(&fp->misc);
	if (ret)
		return ret;
	ret = devm_add_action_or_reset(dev, lya_fp_remove_misc, &fp->misc);
	if (ret)
		return ret;
	dev_info(dev, "fingerprint power and IRQ interface ready\n");
	return 0;
}

static const struct of_device_id lya_fp_match[] = {
	{ .compatible = "huawei,lya-goodix1204" },
	{ }
};

static struct platform_driver lya_fp_driver = {
	.probe = lya_fp_probe,
	.driver = {
		.name = "lya-fingerprint",
		.of_match_table = lya_fp_match,
		.dev_groups = lya_fp_groups,
		.suppress_bind_attrs = true,
	},
};
builtin_platform_driver(lya_fp_driver);
