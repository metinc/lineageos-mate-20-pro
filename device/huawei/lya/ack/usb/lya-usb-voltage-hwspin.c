// SPDX-License-Identifier: GPL-2.0-only
/* Fixed Kirin980 PCTRL geometry from the working LYA device tree. */
#include <linux/delay.h>
#include <linux/hwspinlock.h>
#include <linux/io.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>

#include "hwspinlock_internal.h"
#include "lya-usb-voltage-core.h"

#define LYA_HWLOCKS 64

struct lya_hwlock {
	void __iomem *address;
	unsigned int id;
};

struct lya_hwlocks {
	struct lya_hwlock info[LYA_HWLOCKS];
	struct hwspinlock_device bank;
};

static int lya_hwlock_try(struct hwspinlock *lock)
{
	struct lya_hwlock *hw = lock->priv;

	writel(lya_uv_lock_command(hw->id), hw->address);
	return lya_uv_lock_owned(hw->id, readl(hw->address + 8));
}

static void lya_hwlock_unlock(struct hwspinlock *lock)
{
	struct lya_hwlock *hw = lock->priv;

	writel(lya_uv_lock_command(hw->id), hw->address + 4);
}

static void lya_hwlock_relax(struct hwspinlock *lock)
{
	ndelay(50);
}

static const struct hwspinlock_ops lya_hwlock_ops = {
	.trylock = lya_hwlock_try,
	.unlock = lya_hwlock_unlock,
	.relax = lya_hwlock_relax,
};

static int lya_hwlocks_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct lya_hwlocks *hw;
	struct resource *resource;
	void __iomem *base;
	unsigned int i;

	if (!of_machine_is_compatible("huawei,lya"))
		return -ENODEV;
	resource = platform_get_resource(pdev, IORESOURCE_MEM, 0);
	if (!resource || resource->start != 0xe8a09000ULL || resource_size(resource) != 0x1000)
		return -EINVAL;
	base = devm_ioremap_resource(dev, resource);
	if (IS_ERR(base))
		return PTR_ERR(base);
	hw = devm_kzalloc(dev, struct_size(hw, bank.lock, LYA_HWLOCKS), GFP_KERNEL);
	if (!hw)
		return -ENOMEM;
	for (i = 0; i < LYA_HWLOCKS; i++) {
		hw->info[i].id = i;
		hw->info[i].address = base + lya_uv_lock_offset(i);
		hw->bank.lock[i].priv = &hw->info[i];
	}
	/* Always accessible PCTRL: no inferred clock/reset or runtime power gate. */
	return devm_hwspin_lock_register(dev, &hw->bank, &lya_hwlock_ops, 0, LYA_HWLOCKS);
}

static const struct of_device_id lya_hwlocks_match[] = {
	{ .compatible = "hisilicon,kirin980-hwspinlock" },
	{ }
};
MODULE_DEVICE_TABLE(of, lya_hwlocks_match);

static struct platform_driver lya_hwlocks_driver = {
	.probe = lya_hwlocks_probe,
	.driver = {
		.name = "kirin980-hwspinlock",
		.of_match_table = lya_hwlocks_match,
		.suppress_bind_attrs = true,
	},
};
builtin_platform_driver(lya_hwlocks_driver);

MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Kirin980 PCTRL hardware spinlocks");
