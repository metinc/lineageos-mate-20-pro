// SPDX-License-Identifier: GPL-2.0-only
/*
 * Kirin980 ABB source clock: the verified shared AP/LPM3 dependency slice.
 * No USB PHY, bus clock, voltage, mux, isolation or reset is changed here.
 * Reference: clk-kirin-common.c hi3xxx_multicore_abb_clkgate_prepare().
 */
#include <linux/clk.h>
#include <linux/clk-provider.h>
#include <linux/delay.h>
#include <linux/hwspinlock.h>
#include <linux/io.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/of_address.h>
#include <linux/platform_device.h>
#include <linux/property.h>
#include <linux/slab.h>
#include <linux/spmi.h>

#include "lya-usb-active-abb.h"

#define LYA_ABB_PMIC_REG		0x3c
#define LYA_ABB_VOTES		0x43c
#define LYA_ABB_LOCK_TIMEOUT_MS	1000

struct lya_abb_clock {
	struct clk_hw hw;
	struct device *dev;
	struct spmi_device *pmic;
	struct hwspinlock *lock;
	void __iomem *sctrl;
	struct lya_abb_state state;
};

static int lya_abb_lock(void *context)
{
	struct lya_abb_clock *abb = context;

	return hwspin_lock_timeout(abb->lock, LYA_ABB_LOCK_TIMEOUT_MS);
}

static void lya_abb_unlock(void *context)
{
	struct lya_abb_clock *abb = context;

	hwspin_unlock(abb->lock);
}

static u32 lya_abb_votes(void *context)
{
	struct lya_abb_clock *abb = context;

	return readl(abb->sctrl + LYA_ABB_VOTES);
}

static int lya_abb_set_votes(void *context, u32 votes)
{
	struct lya_abb_clock *abb = context;

	writel(votes, abb->sctrl + LYA_ABB_VOTES);
	return ((readl(abb->sctrl + LYA_ABB_VOTES) ^ votes) & LYA_ABB_AP) ? -EIO : 0;
}

static int lya_abb_pmic_read(void *context, u8 *value)
{
	struct lya_abb_clock *abb = context;

	return spmi_ext_register_read(abb->pmic, LYA_ABB_PMIC_REG, value, 1);
}

static int lya_abb_pmic_write(void *context, u8 value)
{
	struct lya_abb_clock *abb = context;
	u8 actual;
	int ret;

	ret = spmi_ext_register_write(abb->pmic, LYA_ABB_PMIC_REG, &value, 1);
	if (ret)
		return ret;
	ret = spmi_ext_register_read(abb->pmic, LYA_ABB_PMIC_REG, &actual, 1);
	if (ret)
		return ret;
	return ((actual ^ value) & LYA_ABB_ENABLE) ? -EIO : 0;
}

static const struct lya_abb_io lya_abb_io = {
	.lock = lya_abb_lock,
	.unlock = lya_abb_unlock,
	.votes = lya_abb_votes,
	.set_votes = lya_abb_set_votes,
	.pmic_read = lya_abb_pmic_read,
	.pmic_write = lya_abb_pmic_write,
};

static int lya_abb_prepare(struct clk_hw *hw)
{
	struct lya_abb_clock *abb = container_of(hw, struct lya_abb_clock, hw);
	int ret;

	ret = lya_abb_acquire(&abb->state, &lya_abb_io, abb);
	if (ret)
		return dev_err_probe(abb->dev, ret, "ABB ownership acquisition failed\n");
	/* Reference requires 1ms after releasing hardware lock9. */
	usleep_range(1000, 1100);
	return 0;
}

static void lya_abb_unprepare(struct clk_hw *hw)
{
	struct lya_abb_clock *abb = container_of(hw, struct lya_abb_clock, hw);
	int ret;

	ret = lya_abb_release(&abb->state, &lya_abb_io, abb);
	if (ret)
		dev_err(abb->dev, "ABB release failed (%d); ownership retained, fault=%u\n",
			ret, abb->state.faulted);
}

static const struct clk_ops lya_abb_ops = {
	.prepare = lya_abb_prepare,
	.unprepare = lya_abb_unprepare,
};

static void lya_abb_put_pmic(void *data)
{
	struct spmi_device *pmic = data;

	put_device(&pmic->dev);
}

static int lya_abb_clock_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct clk_parent_data parent = { .fw_name = "parent" };
	struct clk_init_data init = {
		.name = "lya_usb_abb",
		.ops = &lya_abb_ops,
		.parent_data = &parent,
		.num_parents = 1,
	};
	struct of_phandle_args lock_args;
	struct lya_abb_clock *abb;
	struct device_node *np;
	struct resource res;
	struct clk *input;
	int id, ret;

	if (!of_machine_is_compatible("huawei,lya"))
		return -ENODEV;
	abb = devm_kzalloc(dev, sizeof(*abb), GFP_KERNEL);
	if (!abb)
		return -ENOMEM;
	abb->dev = dev;
	/* A real oscillator parent, not a made-up USB rate or an orphan clock. */
	input = devm_clk_get(dev, "parent");
	if (IS_ERR(input))
		return dev_err_probe(dev, PTR_ERR(input), "missing ABB input clock\n");
	if (clk_get_rate(input) != 38400000)
		return dev_err_probe(dev, -EINVAL, "LYA ABB parent must be38.4MHz\n");

	np = of_parse_phandle(dev->of_node, "hisilicon,sctrl-syscon", 0);
	if (!np)
		return -EINVAL;
	ret = of_address_to_resource(np, 0, &res);
	if (!ret && (res.start != 0xfff0a000 || resource_size(&res) != 0x1000 ||
		     resource_type(&res) != IORESOURCE_MEM ||
		     of_property_read_bool(np, "big-endian")))
		ret = -EINVAL;
	of_node_put(np);
	if (ret)
		return dev_err_probe(dev, ret, "invalid ABB SCTRL window\n");
	/* Do not acquire unrelated syscon clocks/resets as a mapping side effect. */
	abb->sctrl = devm_ioremap(dev, res.start, resource_size(&res));
	if (!abb->sctrl)
		return -ENOMEM;

	ret = of_parse_phandle_with_args(dev->of_node, "hwlocks", "#hwlock-cells", 0,
					 &lock_args);
	if (ret)
		return ret;
	ret = lock_args.args_count == 1 && lock_args.args[0] == 9 ? 0 : -EINVAL;
	of_node_put(lock_args.np);
	if (ret)
		return dev_err_probe(dev, ret, "ABB requires hardware lock9\n");
	id = of_hwspin_lock_get_id(dev->of_node, 0);
	if (id < 0)
		return dev_err_probe(dev, id, "missing ABB hardware-lock provider\n");
	abb->lock = devm_hwspin_lock_request_specific(dev, id);
	if (!abb->lock)
		return dev_err_probe(dev, -EBUSY, "ABB hardware lock already requested\n");

	np = of_parse_phandle(dev->of_node, "hisilicon,pmic", 0);
	if (!np)
		return -EINVAL;
	abb->pmic = spmi_find_device_by_of_node(np);
	of_node_put(np);
	if (!abb->pmic)
		return -EPROBE_DEFER;
	ret = devm_add_action_or_reset(dev, lya_abb_put_pmic, abb->pmic);
	if (ret)
		return ret;
	if (abb->pmic->usid != 9 ||
	    !device_property_read_bool(&abb->pmic->ctrl->dev, "hisilicon,allow-writes"))
		return dev_err_probe(dev, -EPERM, "ABB needs writable secure PMIC SID9\n");
	if (!device_link_add(dev, &abb->pmic->dev, DL_FLAG_AUTOREMOVE_CONSUMER))
		return -ENOMEM;

	abb->hw.init = &init;
	ret = devm_clk_hw_register(dev, &abb->hw);
	if (ret)
		return ret;
	return devm_of_clk_add_hw_provider(dev, of_clk_hw_simple_get, &abb->hw);
}

static const struct of_device_id lya_abb_clock_match[] = {
	{ .compatible = "hisilicon,kirin980-usb-abb-clock" },
	{ }
};
MODULE_DEVICE_TABLE(of, lya_abb_clock_match);

static struct platform_driver lya_abb_clock_driver = {
	.probe = lya_abb_clock_probe,
	.driver = {
		.name = "kirin980-usb-abb-clock",
		.of_match_table = lya_abb_clock_match,
		/* A failed release may deliberately retain a vote/source. */
		.suppress_bind_attrs = true,
	},
};
builtin_platform_driver(lya_abb_clock_driver);

MODULE_DESCRIPTION("Kirin980 USB shared ABB source clock");
MODULE_LICENSE("GPL");
