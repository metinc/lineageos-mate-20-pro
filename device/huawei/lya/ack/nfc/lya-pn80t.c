// SPDX-License-Identifier: GPL-2.0-only
/* Mate 20 Pro PN80T raw NCI transport. Android owns the NCI stack. */
#include <linux/delay.h>
#include <linux/fs.h>
#include <linux/gpio/consumer.h>
#include <linux/i2c.h>
#include <linux/interrupt.h>
#include <linux/kref.h>
#include <linux/miscdevice.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/poll.h>
#include <linux/slab.h>
#include <linux/spmi.h>
#include <linux/uaccess.h>

#define PN547_SET_PWR _IOW(0xe9, 1, unsigned int)
#define HI6421V700_NFC_VEN 0x2e6
#define NFC_MAX_TRANSFER 512

struct lya_nfc {
	struct i2c_client *client;
	struct spmi_device *pmic;
	struct gpio_desc *irq_gpio;
	struct gpio_desc *download;
	struct miscdevice misc;
	struct kref ref;
	struct mutex lock;
	wait_queue_head_t wait;
	atomic_t events;
	bool opened;
	bool powered;
	bool removed;
};

static void lya_nfc_free(struct kref *ref)
{
	struct lya_nfc *nfc = container_of(ref, struct lya_nfc, ref);

	kfree(nfc);
}

static bool lya_nfc_ready(struct lya_nfc *nfc)
{
	return READ_ONCE(nfc->removed) || !READ_ONCE(nfc->powered) ||
	       gpiod_get_value(nfc->irq_gpio) > 0;
}

static void lya_nfc_wake(struct lya_nfc *nfc)
{
	atomic_inc(&nfc->events);
	wake_up_interruptible(&nfc->wait);
}

static irqreturn_t lya_nfc_irq(int irq, void *data)
{
	struct lya_nfc *nfc = data;

	lya_nfc_wake(nfc);
	return IRQ_HANDLED;
}

/* The live LYA board uses a crystal and switches VEN through the PMIC. */
static int lya_nfc_power(struct lya_nfc *nfc, bool on)
{
	u8 value;
	int ret;

	ret = spmi_ext_register_readl(nfc->pmic, HI6421V700_NFC_VEN, &value, 1);
	if (ret)
		return ret;
	value = on ? value | BIT(0) : value & ~BIT(0);
	ret = spmi_ext_register_writel(nfc->pmic, HI6421V700_NFC_VEN, &value, 1);
	if (ret)
		return ret;
	WRITE_ONCE(nfc->powered, on);
	lya_nfc_wake(nfc);
	msleep(on ? 20 : 60);
	return 0;
}

static int lya_nfc_open(struct inode *inode, struct file *file)
{
	struct lya_nfc *nfc = container_of(file->private_data, struct lya_nfc, misc);
	int ret = 0;

	mutex_lock(&nfc->lock);
	if (nfc->removed) {
		ret = -ENODEV;
	} else if (nfc->opened) {
		ret = -EBUSY;
	} else {
		nfc->opened = true;
		kref_get(&nfc->ref);
		file->private_data = nfc;
	}
	mutex_unlock(&nfc->lock);
	return ret;
}

static int lya_nfc_release(struct inode *inode, struct file *file)
{
	struct lya_nfc *nfc = file->private_data;

	mutex_lock(&nfc->lock);
	if (!nfc->removed && nfc->powered)
		lya_nfc_power(nfc, false);
	nfc->opened = false;
	mutex_unlock(&nfc->lock);
	kref_put(&nfc->ref, lya_nfc_free);
	return 0;
}

static long lya_nfc_ioctl(struct file *file, unsigned int cmd, unsigned long arg)
{
	struct lya_nfc *nfc = file->private_data;
	int ret;

	if (cmd != PN547_SET_PWR)
		return -ENOTTY;
	if (arg > 1)
		return -EINVAL;

	mutex_lock(&nfc->lock);
	ret = nfc->removed ? -ENODEV : lya_nfc_power(nfc, arg);
	mutex_unlock(&nfc->lock);
	return ret;
}

static int lya_nfc_transfer(struct i2c_client *client, u8 *data, size_t len, bool read)
{
	int ret, attempt;

	/* Huawei's PN80T transport retries when the controller NACKs while busy. */
	for (attempt = 0; ; attempt++) {
		ret = read ? i2c_master_recv(client, data, len) :
			      i2c_master_send(client, data, len);
		if (ret != -EREMOTEIO || attempt == 2)
			return ret;
		usleep_range(1000, 2000);
	}
}

static ssize_t lya_nfc_read(struct file *file, char __user *buf, size_t len, loff_t *pos)
{
	struct lya_nfc *nfc = file->private_data;
	u8 data[NFC_MAX_TRANSFER];
	int ret, events;

	if (!len)
		return 0;
	if (len > sizeof(data))
		return -EMSGSIZE;

	for (;;) {
		mutex_lock(&nfc->lock);
		events = atomic_read(&nfc->events);
		if (lya_nfc_ready(nfc))
			break;
		mutex_unlock(&nfc->lock);
		if (file->f_flags & O_NONBLOCK)
			return -EAGAIN;
		ret = wait_event_interruptible(nfc->wait, atomic_read(&nfc->events) != events);
		if (ret)
			return ret;
	}

	if (nfc->removed)
		ret = -ENODEV;
	else if (!nfc->powered)
		ret = -ESHUTDOWN;
	else
		ret = lya_nfc_transfer(nfc->client, data, len, true);
	mutex_unlock(&nfc->lock);
	if (ret > 0 && copy_to_user(buf, data, ret))
		return -EFAULT;
	return ret;
}

static ssize_t lya_nfc_write(struct file *file, const char __user *buf, size_t len, loff_t *pos)
{
	struct lya_nfc *nfc = file->private_data;
	u8 data[NFC_MAX_TRANSFER];
	int ret;

	if (!len)
		return 0;
	if (len > sizeof(data))
		return -EMSGSIZE;
	if (copy_from_user(data, buf, len))
		return -EFAULT;

	mutex_lock(&nfc->lock);
	if (nfc->removed)
		ret = -ENODEV;
	else if (!nfc->powered)
		ret = -ESHUTDOWN;
	else
		ret = lya_nfc_transfer(nfc->client, data, len, false);
	mutex_unlock(&nfc->lock);
	return ret;
}

static __poll_t lya_nfc_poll(struct file *file, poll_table *wait)
{
	struct lya_nfc *nfc = file->private_data;
	__poll_t events = 0;

	poll_wait(file, &nfc->wait, wait);
	mutex_lock(&nfc->lock);
	if (nfc->removed || !nfc->powered)
		events = EPOLLHUP;
	else if (lya_nfc_ready(nfc))
		events = EPOLLIN | EPOLLRDNORM;
	mutex_unlock(&nfc->lock);
	return events;
}

static const struct file_operations lya_nfc_fops = {
	.owner = THIS_MODULE,
	.open = lya_nfc_open,
	.release = lya_nfc_release,
	.read = lya_nfc_read,
	.write = lya_nfc_write,
	.unlocked_ioctl = lya_nfc_ioctl,
	.compat_ioctl = lya_nfc_ioctl,
	.poll = lya_nfc_poll,
};

static void lya_nfc_put(void *data)
{
	struct lya_nfc *nfc = data;

	kref_put(&nfc->ref, lya_nfc_free);
}

static void lya_nfc_put_pmic(void *data)
{
	struct spmi_device *pmic = data;

	put_device(&pmic->dev);
}

static int lya_nfc_probe(struct i2c_client *client)
{
	struct device *dev = &client->dev;
	struct device_node *node;
	struct lya_nfc *nfc;
	int irq, ret;

	if (!of_machine_is_compatible("huawei,lya") ||
	    !i2c_check_functionality(client->adapter, I2C_FUNC_I2C))
		return -ENODEV;

	nfc = kzalloc(sizeof(*nfc), GFP_KERNEL);
	if (!nfc)
		return -ENOMEM;
	kref_init(&nfc->ref);
	ret = devm_add_action_or_reset(dev, lya_nfc_put, nfc);
	if (ret)
		return ret;
	mutex_init(&nfc->lock);
	init_waitqueue_head(&nfc->wait);
	atomic_set(&nfc->events, 0);
	nfc->client = client;

	node = of_parse_phandle(dev->of_node, "hisilicon,pmic", 0);
	if (!node)
		return -EINVAL;
	nfc->pmic = spmi_find_device_by_of_node(node);
	of_node_put(node);
	if (!nfc->pmic)
		return -EPROBE_DEFER;
	ret = devm_add_action_or_reset(dev, lya_nfc_put_pmic, nfc->pmic);
	if (ret)
		return ret;
	if (nfc->pmic->usid != 9 ||
	    !device_property_read_bool(&nfc->pmic->ctrl->dev, "hisilicon,allow-writes"))
		return -EPERM;

	nfc->download = devm_gpiod_get(dev, "download", GPIOD_OUT_LOW);
	if (IS_ERR(nfc->download))
		return dev_err_probe(dev, PTR_ERR(nfc->download), "download GPIO\n");
	nfc->irq_gpio = devm_gpiod_get(dev, "irq", GPIOD_IN);
	if (IS_ERR(nfc->irq_gpio))
		return dev_err_probe(dev, PTR_ERR(nfc->irq_gpio), "IRQ GPIO\n");
	if (gpiod_cansleep(nfc->irq_gpio))
		return -EINVAL;
	irq = gpiod_to_irq(nfc->irq_gpio);
	if (irq < 0)
		return dev_err_probe(dev, irq, "IRQ mapping\n");
	ret = devm_request_irq(dev, irq, lya_nfc_irq, IRQF_TRIGGER_RISING, dev_name(dev), nfc);
	if (ret)
		return dev_err_probe(dev, ret, "IRQ request\n");

	nfc->misc = (struct miscdevice){
		.minor = MISC_DYNAMIC_MINOR, .name = "pn544", .fops = &lya_nfc_fops,
		.parent = dev, .mode = 0600,
	};
	i2c_set_clientdata(client, nfc);
	return misc_register(&nfc->misc);
}

static void lya_nfc_remove(struct i2c_client *client)
{
	struct lya_nfc *nfc = i2c_get_clientdata(client);

	misc_deregister(&nfc->misc);
	mutex_lock(&nfc->lock);
	if (nfc->powered)
		lya_nfc_power(nfc, false);
	WRITE_ONCE(nfc->removed, true);
	lya_nfc_wake(nfc);
	mutex_unlock(&nfc->lock);
}

static const struct of_device_id lya_nfc_match[] = {
	{ .compatible = "huawei,lya-pn80t" }, { }
};
MODULE_DEVICE_TABLE(of, lya_nfc_match);

static struct i2c_driver lya_nfc_driver = {
	.probe = lya_nfc_probe,
	.remove = lya_nfc_remove,
	.driver = {
		.name = "lya-pn80t",
		.of_match_table = lya_nfc_match,
		.suppress_bind_attrs = true,
	},
};
builtin_i2c_driver(lya_nfc_driver);
MODULE_LICENSE("GPL");
