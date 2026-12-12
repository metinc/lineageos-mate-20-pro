// SPDX-License-Identifier: GPL-2.0-only
/* LYA I2C7/GPIO1/GPIO26 leaves. No mux/divider or shared PLL retuning. */
#include <linux/clk.h>
#include <linux/clk-provider.h>
#include <linux/io.h>
#include <linux/iopoll.h>
#include <linux/module.h>
#include <linux/of_address.h>
#include <linux/platform_device.h>
#include <linux/reset-controller.h>
#include <linux/soc/hisilicon/lya-usb-gates.h>

#define LYA_TOUCH_CLOCKS 3

struct lya_touch_resources;
struct lya_touch_clock {
	struct clk_hw hw;
	struct lya_touch_resources *resources;
	struct clk_parent_data parent;
	unsigned int id;
};

struct lya_touch_resources {
	void __iomem *crg, *sctrl;
	struct clk *pll, *apb;
	struct lya_touch_clock clocks[LYA_TOUCH_CLOCKS];
	struct clk_hw_onecell_data *outputs;
	struct reset_controller_dev reset;
};

static unsigned long lya_touch_rate(struct clk_hw *hw, unsigned long parent_rate)
{
	struct lya_touch_clock *clock = container_of(hw, struct lya_touch_clock, hw);
	struct lya_touch_resources *r = clock->resources;
	unsigned int divisor;

	if (clock->id)
		return parent_rate;
	/* Live LYA DT: I2C mux bit13 -> div_i2c; div parent mux bit0 -> PPLL0. */
	if (!(readl(r->crg + 0xac) & BIT(13)) || !(readl(r->crg + 0x100) & BIT(0)))
		return 0;
	divisor = ((readl(r->crg + 0xe8) >> 4) & 15) + 1;
	return parent_rate / 5 / divisor;
}

static int lya_touch_prepare(struct clk_hw *hw)
{
	struct lya_touch_clock *clock = container_of(hw, struct lya_touch_clock, hw);
	struct lya_touch_resources *r = clock->resources;
	int ret;

	if (clock->id)
		return 0;
	ret = lya_usb_clocks_health(r->pll);
	if (ret)
		return ret;
	if (!lya_touch_rate(hw, clk_get_rate(r->pll)))
		return -ERANGE;
	/* GT_CLK_320M_PLL is a hiword-mask gate, not a W1 set/clear leaf. */
	writel(BIT(26) | BIT(10), r->crg + 0xf8);
	return (readl(r->crg + 0xf8) & BIT(10)) ? 0 : -EIO;
}

static void __iomem *lya_touch_gate(struct lya_touch_clock *clock, u32 *mask)
{
	struct lya_touch_resources *r = clock->resources;

	if (clock->id == 2) {
		*mask = BIT(21);
		return r->sctrl + 0x160;
	}
	*mask = clock->id ? BIT(1) : BIT(31);
	return r->crg + 0x10;
}

static int lya_touch_enable(struct clk_hw *hw)
{
	struct lya_touch_clock *clock = container_of(hw, struct lya_touch_clock, hw);
	u32 mask, status;
	void __iomem *gate = lya_touch_gate(clock, &mask);

	writel(mask, gate);
	return readl_poll_timeout_atomic(gate + 12, status, (status & mask), 1, 1000);
}

static int lya_touch_enabled(struct clk_hw *hw)
{
	struct lya_touch_clock *clock = container_of(hw, struct lya_touch_clock, hw);
	u32 mask;
	void __iomem *gate = lya_touch_gate(clock, &mask);

	return !!(readl(gate + 12) & mask);
}

/* Keep the leaves on during bring-up; runtime power gating is not ported yet. */
static const struct clk_ops lya_touch_clock_ops = {
	.prepare = lya_touch_prepare,
	.enable = lya_touch_enable,
	.is_enabled = lya_touch_enabled,
	.recalc_rate = lya_touch_rate,
};

static int lya_touch_reset_set(struct reset_controller_dev *rcdev,
			       unsigned long id, bool assert)
{
	struct lya_touch_resources *r = container_of(rcdev, struct lya_touch_resources, reset);
	u32 status;

	if (id)
		return -EINVAL;
	writel(BIT(14), r->crg + (assert ? 0x60 : 0x64));
	return readl_poll_timeout(r->crg + 0x68, status,
				 !!(status & BIT(14)) == assert, 1, 1000);
}

static int lya_touch_reset_assert(struct reset_controller_dev *rcdev, unsigned long id)
{
	return lya_touch_reset_set(rcdev, id, true);
}

static int lya_touch_reset_deassert(struct reset_controller_dev *rcdev, unsigned long id)
{
	return lya_touch_reset_set(rcdev, id, false);
}

static const struct reset_control_ops lya_touch_reset_ops = {
	.assert = lya_touch_reset_assert,
	.deassert = lya_touch_reset_deassert,
};

static void __iomem *lya_touch_map(struct device *dev, const char *property,
				 resource_size_t expected)
{
	struct device_node *np = of_parse_phandle(dev->of_node, property, 0);
	struct resource res;
	int ret;

	if (!np)
		return ERR_PTR(-EINVAL);
	ret = of_address_to_resource(np, 0, &res);
	of_node_put(np);
	if (ret || res.start != expected || resource_size(&res) != 0x1000)
		return ERR_PTR(-EINVAL);
	/* Shared syscon: map without claiming a second exclusive resource. */
	return devm_ioremap(dev, res.start, resource_size(&res)) ?: ERR_PTR(-ENOMEM);
}

static int lya_touch_resources_probe(struct platform_device *pdev)
{
	static const char * const names[] = { "lya_i2c7", "lya_gpio1", "lya_gpio26" };
	struct device *dev = &pdev->dev;
	struct lya_touch_resources *r;
	unsigned int i;
	int ret;

	if (!of_machine_is_compatible("huawei,lya"))
		return -ENODEV;
	r = devm_kzalloc(dev, sizeof(*r), GFP_KERNEL);
	if (!r)
		return -ENOMEM;
	r->crg = lya_touch_map(dev, "hisilicon,pericrg-syscon", 0xfff35000);
	if (IS_ERR(r->crg))
		return PTR_ERR(r->crg);
	r->sctrl = lya_touch_map(dev, "hisilicon,sctrl-syscon", 0xfff0a000);
	if (IS_ERR(r->sctrl))
		return PTR_ERR(r->sctrl);
	r->pll = devm_clk_get(dev, "pll0");
	if (IS_ERR(r->pll))
		return dev_err_probe(dev, PTR_ERR(r->pll), "PPLL0 unavailable\n");
	r->apb = devm_clk_get(dev, "apb");
	if (IS_ERR(r->apb))
		return PTR_ERR(r->apb);
	r->outputs = devm_kzalloc(dev, struct_size(r->outputs, hws, LYA_TOUCH_CLOCKS), GFP_KERNEL);
	if (!r->outputs)
		return -ENOMEM;
	r->outputs->num = LYA_TOUCH_CLOCKS;
	for (i = 0; i < LYA_TOUCH_CLOCKS; i++) {
		struct lya_touch_clock *clock = &r->clocks[i];
		struct clk_init_data init = {
			.name = names[i], .ops = &lya_touch_clock_ops,
			.parent_data = &clock->parent, .num_parents = 1,
			.flags = CLK_GET_RATE_NOCACHE,
		};

		clock->resources = r;
		clock->id = i;
		clock->parent.hw = __clk_get_hw(i ? r->apb : r->pll);
		clock->hw.init = &init;
		ret = devm_clk_hw_register(dev, &clock->hw);
		if (ret)
			return ret;
		r->outputs->hws[i] = &clock->hw;
	}
	ret = devm_of_clk_add_hw_provider(dev, of_clk_hw_onecell_get, r->outputs);
	if (ret)
		return ret;
	r->reset.owner = THIS_MODULE;
	r->reset.ops = &lya_touch_reset_ops;
	r->reset.of_node = dev->of_node;
	r->reset.nr_resets = 1;
	return devm_reset_controller_register(dev, &r->reset);
}

static const struct of_device_id lya_touch_resources_match[] = {
	{ .compatible = "huawei,lya-touch-resources" }, { }
};
MODULE_DEVICE_TABLE(of, lya_touch_resources_match);

static struct platform_driver lya_touch_resources_driver = {
	.probe = lya_touch_resources_probe,
	.driver = { .name = "lya-touch-resources", .of_match_table = lya_touch_resources_match,
		    .suppress_bind_attrs = true },
};
builtin_platform_driver(lya_touch_resources_driver);
MODULE_LICENSE("GPL");
