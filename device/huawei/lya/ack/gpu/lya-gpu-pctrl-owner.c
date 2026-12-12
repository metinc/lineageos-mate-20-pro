// SPDX-License-Identifier: GPL-2.0-only
/* Fixed Kirin980 PCTRL geometry from the working LYA device tree. */
#include <linux/delay.h>
#include <linux/hwspinlock.h>
#include <linux/io.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/of.h>
#include <linux/of_platform.h>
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
	void __iomem *base;
	struct mutex gpu_lock;
	u32 gpu_saved;
	bool gpu_active;
	bool gpu_faulted;
	struct hwspinlock_device bank;
};

#if IS_ENABLED(CONFIG_HUAWEI_LYA_GPU_RESOURCES)
#include <linux/soc/hisilicon/lya-gpu-pctrl.h>
#define LYA_GPU_PCTRL_CTRL93 0x234U
#define LYA_GPU_PCTRL_SLEEP_MASK 0x3fffeU

static void lya_gpu_pctrl_put(void *data)
{
	put_device(data);
}

struct lya_hwlocks *devm_lya_gpu_pctrl_get(struct device *consumer)
{
	struct device_node *node;
	struct platform_device *pdev;
	struct lya_hwlocks *hw;
	int ret;

	node = of_parse_phandle(consumer->of_node, "hisilicon,gpu-pctrl", 0);
	if (!node)
		return ERR_PTR(-EINVAL);
	if (!of_device_is_compatible(node, "hisilicon,kirin980-hwspinlock")) {
		of_node_put(node);
		return ERR_PTR(-EINVAL);
	}
	pdev = of_find_device_by_node(node);
	of_node_put(node);
	if (!pdev)
		return ERR_PTR(-EPROBE_DEFER);
	hw = platform_get_drvdata(pdev);
	if (!hw) {
		put_device(&pdev->dev);
		return ERR_PTR(-EPROBE_DEFER);
	}
	if (!device_link_add(consumer, &pdev->dev, DL_FLAG_AUTOREMOVE_CONSUMER)) {
		put_device(&pdev->dev);
		return ERR_PTR(-ENOMEM);
	}
	ret = devm_add_action_or_reset(consumer, lya_gpu_pctrl_put, &pdev->dev);
	return ret ? ERR_PTR(ret) : hw;
}
EXPORT_SYMBOL_GPL(devm_lya_gpu_pctrl_get);

/* Exclusive local owner of the GPU sleep bits. No other PCTRL bits change.
 * The original setting is restored only after GPU power-off succeeds.
 */
int lya_gpu_pctrl_set(struct lya_hwlocks *hw, bool enable)
{
	u32 value, expected;
	int ret = 0;

	if (!hw)
		return -EINVAL;
	mutex_lock(&hw->gpu_lock);
	if (hw->gpu_faulted) {
		ret = -EIO;
		goto out;
	}
	if (hw->gpu_active == enable)
		goto out;
	value = readl(hw->base + LYA_GPU_PCTRL_CTRL93);
	if (enable) {
		hw->gpu_saved = value & LYA_GPU_PCTRL_SLEEP_MASK;
		expected = 0;
	} else {
		if (value & LYA_GPU_PCTRL_SLEEP_MASK) {
			ret = -EAGAIN;
			goto fault;
		}
		expected = hw->gpu_saved;
	}
	writel((value & ~LYA_GPU_PCTRL_SLEEP_MASK) | expected,
	       hw->base + LYA_GPU_PCTRL_CTRL93);
	value = readl(hw->base + LYA_GPU_PCTRL_CTRL93);
	if ((value & LYA_GPU_PCTRL_SLEEP_MASK) != expected) {
		ret = -EIO;
		goto fault;
	}
	hw->gpu_active = enable;
	goto out;
fault:
	hw->gpu_faulted = true;
out:
	mutex_unlock(&hw->gpu_lock);
	return ret;
}
EXPORT_SYMBOL_GPL(lya_gpu_pctrl_set);
#endif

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
	int ret;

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
	hw->base = base;
	mutex_init(&hw->gpu_lock);
	for (i = 0; i < LYA_HWLOCKS; i++) {
		hw->info[i].id = i;
		hw->info[i].address = base + lya_uv_lock_offset(i);
		hw->bank.lock[i].priv = &hw->info[i];
	}
	/* Always accessible PCTRL: no inferred clock/reset or runtime power gate. */
	ret = devm_hwspin_lock_register(dev, &hw->bank, &lya_hwlock_ops, 0, LYA_HWLOCKS);
	if (ret)
		return ret;
	platform_set_drvdata(pdev, hw);
	return 0;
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
