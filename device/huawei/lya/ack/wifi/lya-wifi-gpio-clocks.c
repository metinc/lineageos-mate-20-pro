// SPDX-License-Identifier: GPL-2.0-only
/* Kirin980 LYA always-on GPIO clock leaves, distinct from touch/I2C leaves. */
#include <linux/clk.h>
#include <linux/clk-provider.h>
#include <linux/iopoll.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/of_address.h>
#include <linux/platform_device.h>
#include <linux/slab.h>

#define LYA_WIFI_GPIO_CLOCKS 4

struct lya_wifi_gpio_clock {
	struct clk_hw hw;
	struct clk_parent_data parent;
	void __iomem *sctrl;
	u32 offset;
	u32 mask;
};

static int lya_gpio_clk_enable(struct clk_hw *hw)
{
	struct lya_wifi_gpio_clock *c = container_of(hw, struct lya_wifi_gpio_clock, hw);
	u32 value;
	writel(c->mask, c->sctrl + c->offset);
	return readl_poll_timeout_atomic(c->sctrl + c->offset + 12, value,
					 value & c->mask, 1, 1000);
}

static int lya_gpio_clk_is_enabled(struct clk_hw *hw)
{
	struct lya_wifi_gpio_clock *c = container_of(hw, struct lya_wifi_gpio_clock, hw);
	u32 value;
	value = readl(c->sctrl + c->offset + 12);
	return !!(value & c->mask);
}

static void __iomem *lya_wifi_sctrl_map(struct device *dev)
{
	struct device_node *node;
	struct resource res;
	void __iomem *base;
	int ret;

	node = of_parse_phandle(dev->of_node, "hisilicon,sctrl-syscon", 0);
	if (!node)
		return ERR_PTR(-EINVAL);
	ret = of_address_to_resource(node, 0, &res);
	of_node_put(node);
	if (ret || res.start != 0xfff0a000 || resource_size(&res) != 0x1000)
		return ERR_PTR(-EINVAL);
	/* Shared with existing LYA providers; gate writes use W1-set bits. */
	base = devm_ioremap(dev, res.start, resource_size(&res));
	return base ?: ERR_PTR(-ENOMEM);
}

/* Gates stay on during bring-up; disabling must account for shared firmware. */
static const struct clk_ops lya_gpio_clk_ops = {
	.enable = lya_gpio_clk_enable,
	.is_enabled = lya_gpio_clk_is_enabled,
};

static int lya_wifi_gpio_clocks_probe(struct platform_device *pdev)
{
	static const char * const names[] = {
		"lya_wifi_gpio25", "lya_wifi_gpio31", "lya_wifi_gpio32", "lya_wifi_gpio33",
	};
	static const u32 offsets[] = { 0x160, 0x1b0, 0x1b0, 0x1b0 };
	static const u32 masks[] = { BIT(14), BIT(19), BIT(20), BIT(21) };
	struct device *dev = &pdev->dev;
	struct clk_hw_onecell_data *outputs;
	struct lya_wifi_gpio_clock *c;
	void __iomem *sctrl;
	struct clk *parent;
	unsigned int i;
	int ret;

	if (!of_machine_is_compatible("huawei,lya"))
		return -ENODEV;
	sctrl = lya_wifi_sctrl_map(dev);
	if (IS_ERR(sctrl))
		return dev_err_probe(dev, PTR_ERR(sctrl), "sctrl unavailable\n");
	parent = devm_clk_get(dev, "apb");
	if (IS_ERR(parent))
		return dev_err_probe(dev, PTR_ERR(parent), "APB parent unavailable\n");
	outputs = devm_kzalloc(dev, struct_size(outputs, hws, LYA_WIFI_GPIO_CLOCKS), GFP_KERNEL);
	c = devm_kcalloc(dev, LYA_WIFI_GPIO_CLOCKS, sizeof(*c), GFP_KERNEL);
	if (!outputs || !c)
		return -ENOMEM;
	outputs->num = LYA_WIFI_GPIO_CLOCKS;
	for (i = 0; i < LYA_WIFI_GPIO_CLOCKS; i++) {
		struct clk_init_data init = {
			.name = names[i], .ops = &lya_gpio_clk_ops,
			.parent_data = &c[i].parent, .num_parents = 1,
		};

		c[i].sctrl = sctrl;
		c[i].offset = offsets[i];
		c[i].mask = masks[i];
		c[i].parent.hw = __clk_get_hw(parent);
		c[i].hw.init = &init;
		ret = devm_clk_hw_register(dev, &c[i].hw);
		if (ret)
			return ret;
		outputs->hws[i] = &c[i].hw;
	}
	return devm_of_clk_add_hw_provider(dev, of_clk_hw_onecell_get, outputs);
}

static const struct of_device_id lya_wifi_gpio_clocks_match[] = {
	{ .compatible = "huawei,lya-wifi-gpio-clocks" }, { }
};
MODULE_DEVICE_TABLE(of, lya_wifi_gpio_clocks_match);
static struct platform_driver lya_wifi_gpio_clocks_driver = {
	.probe = lya_wifi_gpio_clocks_probe,
	.driver = { .name = "lya-wifi-gpio-clocks", .of_match_table = lya_wifi_gpio_clocks_match },
};
module_platform_driver(lya_wifi_gpio_clocks_driver);
MODULE_LICENSE("GPL");
