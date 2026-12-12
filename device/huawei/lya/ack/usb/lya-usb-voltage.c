// SPDX-License-Identifier: GPL-2.0-only
/* Board-specific PMCTRL and HiIPCV230 owner. */
#include <linux/delay.h>
#include <linux/device.h>
#include <linux/hwspinlock.h>
#include <linux/io.h>
#include <linux/iopoll.h>
#include <linux/limits.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/of.h>
#include <linux/of_platform.h>
#include <linux/platform_device.h>

#include "lya-usb-voltage-core.h"
#include "lya-usb-voltage.h"

struct lya_usb_voltage {
	struct device *dev;
	void __iomem *pmctrl;
	void __iomem *ipc;
	struct hwspinlock *hwlock;
	struct mutex mutex;
	struct lya_uv_io io;
	struct lya_uv_state state;
	unsigned int users;
	struct lya_uv_state cfc_state;
	unsigned int cfc_users;
	bool cfc_failed;
	struct lya_ldi_uv_state ldi_state;
	unsigned int ldi_users;
	bool ldi_failed;
};

static u32 lya_voltage_read(void *context, enum lya_uv_block block, unsigned int offset)
{
	struct lya_usb_voltage *v = context;

	return readl((block == LYA_UV_PMCTRL ? v->pmctrl : v->ipc) + offset);
}

static void lya_voltage_write(void *context, enum lya_uv_block block,
			      unsigned int offset, u32 value)
{
	struct lya_usb_voltage *v = context;

	writel(value, (block == LYA_UV_PMCTRL ? v->pmctrl : v->ipc) + offset);
}

static int lya_voltage_lock(void *context)
{
	struct lya_usb_voltage *v = context;

	return hwspin_lock_timeout(v->hwlock, 20);
}

static void lya_voltage_unlock(void *context)
{
	struct lya_usb_voltage *v = context;

	hwspin_unlock(v->hwlock);
}

static void lya_voltage_delay(void *context, unsigned int min_us, unsigned int max_us)
{
	if (min_us == max_us)
		udelay(min_us);
	else
		usleep_range(min_us, max_us);
}

int lya_usb_voltage_enable(struct lya_usb_voltage *v)
{
	int ret = 0;

	mutex_lock(&v->mutex);
	if (v->users == UINT_MAX) {
		ret = -EOVERFLOW;
		goto out;
	}
	if (!v->users) {
		ret = lya_uv_start(&v->io, &v->state);
		if (ret) {
			dev_err(v->dev, "USB voltage request failed: %d, rollback: %d\n",
				ret, v->state.rollback_error);
			goto out;
		}
		dev_info(v->dev, "USB voltage level3 confirmed; saved vote=%u\n",
			 v->state.saved >> 14);
	}
	v->users++;
out:
	mutex_unlock(&v->mutex);
	return ret;
}
EXPORT_SYMBOL_GPL(lya_usb_voltage_enable);

int lya_usb_voltage_disable(struct lya_usb_voltage *v)
{
	int ret = 0;

	mutex_lock(&v->mutex);
	if (v->users > 1) {
		v->users--;
		goto out;
	}
	/* Also permits retrying a previously failed rollback with no live user. */
	ret = lya_uv_stop(&v->io, &v->state);
	if (!ret)
		v->users = 0;
	else
		dev_err(v->dev, "USB voltage restore failed: %d\n", ret);
out:
	mutex_unlock(&v->mutex);
	return ret;
}
EXPORT_SYMBOL_GPL(lya_usb_voltage_disable);

int lya_cfc_voltage_enable(struct lya_usb_voltage *v)
{
	int ret = 0;

	mutex_lock(&v->mutex);
	if (v->cfc_failed) {
		ret = -EIO;
		goto out;
	}
	if (v->cfc_users == UINT_MAX) {
		ret = -EOVERFLOW;
		goto out;
	}
	if (!v->cfc_users) {
		ret = lya_cfc_uv_start(&v->io, &v->cfc_state);
		if (ret) {
			WRITE_ONCE(v->cfc_failed, true);
			dev_err(v->dev, "CFC voltage request failed:%d rollback:%d\n",
				ret, v->cfc_state.rollback_error);
			goto out;
		}
		dev_info(v->dev, "CFC ID19 voltage level3 confirmed; saved=%u\n",
			 v->cfc_state.saved >> 22);
	}
	WRITE_ONCE(v->cfc_users, v->cfc_users + 1);
out:
	mutex_unlock(&v->mutex);
	return ret;
}
EXPORT_SYMBOL_GPL(lya_cfc_voltage_enable);

int lya_cfc_voltage_disable(struct lya_usb_voltage *v)
{
	int ret = 0;

	mutex_lock(&v->mutex);
	if (v->cfc_users > 1) {
		WRITE_ONCE(v->cfc_users, v->cfc_users - 1);
		goto out;
	}
	ret = lya_cfc_uv_stop(&v->io, &v->cfc_state);
	if (!ret)
		WRITE_ONCE(v->cfc_users, 0);
	else
		WRITE_ONCE(v->cfc_failed, true);
out:
	mutex_unlock(&v->mutex);
	return ret;
}
EXPORT_SYMBOL_GPL(lya_cfc_voltage_disable);

int lya_cfc_voltage_health(struct lya_usb_voltage *v)
{
	u32 vote, status;

	if (!READ_ONCE(v->cfc_users) || READ_ONCE(v->cfc_failed))
		return -EIO;
	vote = readl(v->pmctrl + LYA_UV_VOTE);
	status = readl(v->pmctrl + LYA_UV_STATUS);
	return (vote & LYA_CFC_UV_MASK) == LYA_CFC_UV_MASK &&
		((status >> 28) & 3) == 3 && !(status & LYA_PERI_TEMPERATURE_INHIBIT) ? 0 : -EIO;
}
EXPORT_SYMBOL_GPL(lya_cfc_voltage_health);

int lya_ldi_voltage_enable(struct lya_usb_voltage *v)
{
	int ret = 0;

	mutex_lock(&v->mutex);
	if (v->ldi_failed) {
		ret = -EIO;
	} else if (v->ldi_users == UINT_MAX) {
		ret = -EOVERFLOW;
	} else {
		if (!v->ldi_users) {
			ret = lya_ldi_uv_start(&v->io, &v->ldi_state);
			if (ret)
				WRITE_ONCE(v->ldi_failed, true);
		}
		if (!ret)
			WRITE_ONCE(v->ldi_users, v->ldi_users + 1);
	}
	mutex_unlock(&v->mutex);
	return ret;
}
EXPORT_SYMBOL_GPL(lya_ldi_voltage_enable);

int lya_ldi_voltage_disable(struct lya_usb_voltage *v)
{
	int ret = 0;

	mutex_lock(&v->mutex);
	if (v->ldi_users > 1) {
		WRITE_ONCE(v->ldi_users, v->ldi_users - 1);
	} else {
		ret = lya_ldi_uv_stop(&v->io, &v->ldi_state);
		if (!ret)
			WRITE_ONCE(v->ldi_users, 0);
		else
			WRITE_ONCE(v->ldi_failed, true);
	}
	mutex_unlock(&v->mutex);
	return ret;
}
EXPORT_SYMBOL_GPL(lya_ldi_voltage_disable);

int lya_ldi_voltage_health(struct lya_usb_voltage *v)
{
	u32 vote, status;

	if (!READ_ONCE(v->ldi_users) || READ_ONCE(v->ldi_failed))
		return -EIO;
	vote = readl(v->pmctrl + LYA_UV_VOTE);
	status = readl(v->pmctrl + LYA_UV_STATUS);
	return (vote & LYA_LDI_UV_MASK) >= LYA_LDI_UV_LEVEL1 &&
		((status >> 28) & 3) >= 1 ? 0 : -EIO;
}
EXPORT_SYMBOL_GPL(lya_ldi_voltage_health);

static void lya_voltage_put_device(void *data)
{
	put_device(data);
}

static struct lya_usb_voltage *devm_lya_voltage_get(struct device *consumer,
						  const char *property)
{
	struct device_node *node;
	struct platform_device *pdev;
	struct lya_usb_voltage *v;
	int ret;

	node = of_parse_phandle(consumer->of_node, property, 0);
	if (!node)
		return ERR_PTR(-EINVAL);
	if (!of_device_is_compatible(node, "hisilicon,kirin980-usb-voltage")) {
		of_node_put(node);
		return ERR_PTR(-EINVAL);
	}
	pdev = of_find_device_by_node(node);
	of_node_put(node);
	if (!pdev)
		return ERR_PTR(-EPROBE_DEFER);
	v = platform_get_drvdata(pdev);
	if (!v) {
		put_device(&pdev->dev);
		return ERR_PTR(-EPROBE_DEFER);
	}
	if (!device_link_add(consumer, &pdev->dev, DL_FLAG_AUTOREMOVE_CONSUMER)) {
		put_device(&pdev->dev);
		return ERR_PTR(-ENOMEM);
	}
	ret = devm_add_action_or_reset(consumer, lya_voltage_put_device, &pdev->dev);
	return ret ? ERR_PTR(ret) : v;
}

struct lya_usb_voltage *devm_lya_usb_voltage_get(struct device *consumer)
{
	return devm_lya_voltage_get(consumer, "hisilicon,usb-voltage");
}
EXPORT_SYMBOL_GPL(devm_lya_usb_voltage_get);

struct lya_usb_voltage *devm_lya_cfc_voltage_get(struct device *consumer)
{
	return devm_lya_voltage_get(consumer, "hisilicon,cfc-voltage");
}
EXPORT_SYMBOL_GPL(devm_lya_cfc_voltage_get);

struct lya_usb_voltage *devm_lya_ldi_voltage_get(struct device *consumer)
{
	return devm_lya_voltage_get(consumer, "hisilicon,ldi-voltage");
}
EXPORT_SYMBOL_GPL(devm_lya_ldi_voltage_get);

#include "lya-modem-mailbox-owner.inc"

static int lya_voltage_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct lya_usb_voltage *v;
	struct resource *resource;
	int id;

	if (!of_machine_is_compatible("huawei,lya"))
		return -ENODEV;
	v = devm_kzalloc(dev, sizeof(*v), GFP_KERNEL);
	if (!v)
		return -ENOMEM;
	/* All LYA IPC clients share this mapping. */
	resource = platform_get_resource_byname(pdev, IORESOURCE_MEM, "pmctrl");
	if (!resource || resource->start != 0xfff31000ULL || resource_size(resource) != 0x1000)
		return -EINVAL;
	v->pmctrl = devm_ioremap_resource(dev, resource);
	if (IS_ERR(v->pmctrl))
		return PTR_ERR(v->pmctrl);
	resource = platform_get_resource_byname(pdev, IORESOURCE_MEM, "ipc");
	if (!resource || resource->start != 0xe896b000ULL || resource_size(resource) != 0x1000)
		return -EINVAL;
	v->ipc = devm_ioremap_resource(dev, resource);
	if (IS_ERR(v->ipc))
		return PTR_ERR(v->ipc);
	id = of_hwspin_lock_get_id(dev->of_node, 0);
	if (id < 0)
		return dev_err_probe(dev, id, "cannot resolve USB voltage hwlock\n");
	if (id != 19)
		return dev_err_probe(dev, -EINVAL, "USB voltage requires hwlock19\n");
	v->hwlock = devm_hwspin_lock_request_specific(dev, id);
	if (!v->hwlock)
		return dev_err_probe(dev, -EBUSY, "USB voltage hwlock19 unavailable\n");
	v->dev = dev;
	mutex_init(&v->mutex);
	v->io = (struct lya_uv_io) {
		.context = v, .read = lya_voltage_read, .write = lya_voltage_write,
		.lock = lya_voltage_lock, .unlock = lya_voltage_unlock,
		.delay = lya_voltage_delay,
	};
	platform_set_drvdata(pdev, v);
	dev_info(dev, "USB voltage owner ready; no vote or IPC sent at probe\n");
	return 0;
}

static const struct of_device_id lya_voltage_match[] = {
	{ .compatible = "hisilicon,kirin980-usb-voltage" },
	{ }
};
MODULE_DEVICE_TABLE(of, lya_voltage_match);

static struct platform_driver lya_voltage_driver = {
	.probe = lya_voltage_probe,
	.driver = {
		.name = "kirin980-usb-voltage",
		.of_match_table = lya_voltage_match,
		.suppress_bind_attrs = true,
	},
};
builtin_platform_driver(lya_voltage_driver);

MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("LYA USB voltage and AVS mailbox13 owner");
