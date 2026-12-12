// SPDX-License-Identifier: GPL-2.0-only
/* Kirin980 BOE AOD/reset/VCI GPIO clock leaves; no shared PLL retuning. */
#include <linux/clk.h>
#include <linux/clk-provider.h>
#include <linux/iopoll.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/of_address.h>
#include <linux/platform_device.h>
#include <linux/slab.h>

#define LYA_PANEL_GPIO_CLOCKS 3

struct lya_panel_gpio_clock {
	struct clk_hw hw;
	struct clk_parent_data parent;
	void __iomem *sctrl;
	u32 offset;
	u32 mask;
	u32 status_offset;
	u32 status_mask;
};

static int lya_gpio_clk_enable(struct clk_hw *hw)
{
	struct lya_panel_gpio_clock *c = container_of(hw, struct lya_panel_gpio_clock, hw);
	u32 value;
	writel(c->mask, c->sctrl + c->offset);
	return readl_poll_timeout_atomic(c->sctrl + c->status_offset, value,
					 value & c->status_mask, 1, 1000);
}

static int lya_gpio_clk_is_enabled(struct clk_hw *hw)
{
	struct lya_panel_gpio_clock *c = container_of(hw, struct lya_panel_gpio_clock, hw);
	u32 value;
	value = readl(c->sctrl + c->status_offset);
	return !!(value & c->status_mask);
}

static void __iomem *lya_panel_gate_map(struct device *dev, const char *property, resource_size_t expected)
{
	struct device_node *node;
	struct resource res;
	void __iomem *base;
	int ret;

	node = of_parse_phandle(dev->of_node, property, 0);
	if (!node)
		return ERR_PTR(-EINVAL);
	ret = of_address_to_resource(node, 0, &res);
	of_node_put(node);
	if (ret || res.start != expected || resource_size(&res) != 0x1000)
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

static int lya_panel_gpio_clocks_probe(struct platform_device *pdev)
{
	static const char * const names[] = {
		"lya_panel_gpio0", "lya_panel_gpio6", "lya_panel_gpio22",
		"lya_camera_gpio4", "lya_camera_gpio17", "lya_camera_gpio2",
		"lya_fingerprint_gpio28",
		"lya_fingerprint_gpio29",
	};
	static const u32 offsets[] = { 0x10, 0x10, 0x160, 0x10, 0x10, 0x10, 0x160, 0x1b0 };
	static const u32 masks[] = {
		BIT(0), BIT(6), BIT(11), BIT(4), BIT(17), BIT(2), BIT(25), BIT(16),
	};
	struct device *dev = &pdev->dev;
	struct clk_hw_onecell_data *outputs;
	struct lya_panel_gpio_clock *c;
	void __iomem *sctrl, *crg;
	struct clk *parent;
	unsigned int i, nr = LYA_PANEL_GPIO_CLOCKS;
	bool camera, fingerprint;
	int ret;

	if (!of_machine_is_compatible("huawei,lya"))
		return -ENODEV;
	sctrl = lya_panel_gate_map(dev, "hisilicon,sctrl-syscon", 0xfff0a000);
	crg = lya_panel_gate_map(dev, "hisilicon,pericrg-syscon", 0xfff35000);
	if (IS_ERR(crg))
		return PTR_ERR(crg);
	if (IS_ERR(sctrl))
		return dev_err_probe(dev, PTR_ERR(sctrl), "sctrl unavailable\n");
	parent = devm_clk_get(dev, "apb");
	if (IS_ERR(parent))
		return dev_err_probe(dev, PTR_ERR(parent), "APB parent unavailable\n");
	camera = of_property_read_bool(dev->of_node, "huawei,camera-gpio-clocks");
	if (camera)
		nr = 6;
	fingerprint = of_property_read_bool(dev->of_node, "huawei,fingerprint-gpio-clocks");
	if (fingerprint)
		nr = ARRAY_SIZE(names);
	outputs = devm_kzalloc(dev, struct_size(outputs, hws, nr), GFP_KERNEL);
	c = devm_kcalloc(dev, nr, sizeof(*c), GFP_KERNEL);
	if (!outputs || !c)
		return -ENOMEM;
	outputs->num = nr;
	for (i = 0; i < nr; i++) {
		struct clk_init_data init = {
			.name = names[i], .ops = &lya_gpio_clk_ops,
			.parent_data = &c[i].parent, .num_parents = 1,
		};

		if (i >= 3 && i <= 5 && !camera) {
			outputs->hws[i] = ERR_PTR(-ENOENT);
			continue;
		}
		c[i].sctrl = i == 2 || i >= 6 ? sctrl : crg;
		c[i].offset = offsets[i];
		c[i].mask = masks[i];
		/* AO GPIO6 (GPIO bank 28) reports its clock in SCPERSTAT1. */
		c[i].status_offset = i == 6 ? 0x17c : offsets[i] + 12;
		c[i].status_mask = i == 6 ? BIT(7) : masks[i];
		c[i].parent.hw = __clk_get_hw(parent);
		c[i].hw.init = &init;
		ret = devm_clk_hw_register(dev, &c[i].hw);
		if (ret)
			return ret;
		outputs->hws[i] = &c[i].hw;
	}
	return devm_of_clk_add_hw_provider(dev, of_clk_hw_onecell_get, outputs);
}

static const struct of_device_id lya_panel_gpio_clocks_match[] = {
	{ .compatible = "huawei,lya-panel-gpio-clocks" }, { }
};
MODULE_DEVICE_TABLE(of, lya_panel_gpio_clocks_match);
static struct platform_driver lya_panel_gpio_clocks_driver = {
	.probe = lya_panel_gpio_clocks_probe,
	.driver = { .name = "lya-panel-gpio-clocks", .of_match_table = lya_panel_gpio_clocks_match },
};
module_platform_driver(lya_panel_gpio_clocks_driver);
MODULE_LICENSE("GPL");
