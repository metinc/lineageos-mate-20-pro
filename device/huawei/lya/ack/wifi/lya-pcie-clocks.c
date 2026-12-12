// SPDX-License-Identifier: GPL-2.0-only
/* LYA PCIe clock leaves. Parents and inherited divider settings are retained. */
#include <linux/bitops.h>
#include <linux/clk.h>
#include <linux/clk-provider.h>
#include <linux/err.h>
#include <linux/io.h>
#include <linux/iopoll.h>
#include <linux/module.h>
#include <linux/of_address.h>
#include <linux/platform_device.h>
#include <linux/slab.h>
#include <linux/soc/hisilicon/lya-usb-gates.h>

#define PCIE_CLOCKS 4
#define LYA_PCIE_AXI_NOMINAL 207500000UL
#define LYA_PCIE_AXI_TOLERANCE 1000UL
enum { PCIE_PHY_APB, PCIE_SYS_APB, PCIE_AXI, PCIE_AUX };

struct lya_pcie_clocks;
struct lya_pcie_clock {
	struct clk_hw hw;
	struct clk_parent_data parent;
	struct lya_pcie_clocks *clocks;
	unsigned int id;
};

struct lya_pcie_clocks {
	void __iomem *crg;
	void __iomem *mmc1;
	struct clk *pll;
	struct clk *sys;
	struct lya_pcie_clock clock[PCIE_CLOCKS];
	struct clk_hw_onecell_data *outputs;
};

static unsigned long lya_pcie_rate(struct clk_hw *hw, unsigned long parent)
{
	struct lya_pcie_clock *c = container_of(hw, struct lya_pcie_clock, hw);
	u32 div = readl(c->clocks->crg + 0xb4);

	switch (c->id) {
	case PCIE_PHY_APB:
		if (!(readl(c->clocks->crg + 0x100) & BIT(0)))
			return 0;
		return parent / 5 / (((div >> 6) & 0xf) + 1);
	case PCIE_SYS_APB:
		if (!(readl(c->clocks->crg + 0xac) & BIT(0)))
			return 0;
		return parent / 7;
	case PCIE_AXI:
		if (!(div & BIT(5)))
			return 0;
		return parent / ((div & 0x1f) + 1);
	default:
		return parent;
	}
}

static int lya_pcie_prepare(struct clk_hw *hw)
{
	struct lya_pcie_clock *c = container_of(hw, struct lya_pcie_clock, hw);
	struct lya_pcie_clocks *r = c->clocks;
	unsigned long rate;
	int ret;

	if (c->id == PCIE_AUX)
		return 0;
	ret = lya_usb_clocks_health(r->pll);
	if (ret)
		return ret;
	rate = lya_pcie_rate(hw, clk_get_rate(r->pll));
	if (!rate || (c->id == PCIE_AXI &&
	    (rate < LYA_PCIE_AXI_NOMINAL - LYA_PCIE_AXI_TOLERANCE ||
	     rate > LYA_PCIE_AXI_NOMINAL + LYA_PCIE_AXI_TOLERANCE)))
		return -ERANGE;
	if (c->id == PCIE_PHY_APB) {
		/* Retain parent leaves: they are potentially shared. */
		writel(BIT(26) | BIT(10), r->crg + 0xf8);
		writel(BIT(29) | BIT(13), r->crg + 0xf8);
		writel(BIT(12), r->crg + 0x30);
		if ((readl(r->crg + 0xf8) & (BIT(10) | BIT(13))) !=
		    (BIT(10) | BIT(13)) || !(readl(r->crg + 0x3c) & BIT(12)))
			return -EIO;
	} else if (c->id == PCIE_AXI) {
		writel(BIT(31) | BIT(15), r->crg + 0xfc);
		writel(BIT(4), r->crg + 0x50);
		if (!(readl(r->crg + 0xfc) & BIT(15)) ||
		    !(readl(r->crg + 0x5c) & BIT(4)))
			return -EIO;
	}
	return 0;
}

static int lya_pcie_enable(struct clk_hw *hw)
{
	struct lya_pcie_clock *c = container_of(hw, struct lya_pcie_clock, hw);
	void __iomem *base = c->id == PCIE_AUX ? c->clocks->crg + 0x420 :
						 c->clocks->mmc1 + 0x300;
	u32 mask = c->id == PCIE_AUX ? BIT(8) : BIT(3 - c->id);
	u32 status;

	writel(mask, base);
	return readl_poll_timeout_atomic(base + 0xc, status, status & mask, 1, 1000);
}

static void lya_pcie_disable(struct clk_hw *hw)
{
	struct lya_pcie_clock *c = container_of(hw, struct lya_pcie_clock, hw);
	void __iomem *base = c->id == PCIE_AUX ? c->clocks->crg + 0x420 :
						 c->clocks->mmc1 + 0x300;
	u32 mask = c->id == PCIE_AUX ? BIT(8) : BIT(3 - c->id);

	writel(mask, base + 4);
}

static long lya_pcie_round_rate(struct clk_hw *hw, unsigned long rate,
				unsigned long *parent_rate)
{
	struct lya_pcie_clock *c = container_of(hw, struct lya_pcie_clock, hw);
	unsigned long actual = *parent_rate / 8;

	if (c->id != PCIE_AXI || rate != LYA_PCIE_AXI_NOMINAL ||
	    actual < LYA_PCIE_AXI_NOMINAL - LYA_PCIE_AXI_TOLERANCE ||
	    actual > LYA_PCIE_AXI_NOMINAL + LYA_PCIE_AXI_TOLERANCE)
		return -ERANGE;
	return actual;
}

static int lya_pcie_set_rate(struct clk_hw *hw, unsigned long rate,
			     unsigned long parent_rate)
{
	struct lya_pcie_clock *c = container_of(hw, struct lya_pcie_clock, hw);
	void __iomem *reg = c->clocks->crg + 0xb4;
	int ret;

	if (c->id != PCIE_AXI || rate != parent_rate / 8 ||
	    rate < LYA_PCIE_AXI_NOMINAL - LYA_PCIE_AXI_TOLERANCE ||
	    rate > LYA_PCIE_AXI_NOMINAL + LYA_PCIE_AXI_TOLERANCE)
		return -ERANGE;
	ret = lya_usb_clocks_health(c->clocks->pll);
	if (ret)
		return ret;
	/* Kirin980 CLKDIV3: select PPLL0 and divide by eight. Hiword mask
	 * limits the write to this PCIe mux and divider; other fields are shared.
	 */
	writel((0x3fU << 16) | 0x27, reg);
	return (readl(reg) & 0x3f) == 0x27 ? 0 : -EIO;
}

static const struct clk_ops lya_pcie_clock_ops = {
	.prepare = lya_pcie_prepare,
	.enable = lya_pcie_enable,
	.disable = lya_pcie_disable,
	.round_rate = lya_pcie_round_rate,
	.set_rate = lya_pcie_set_rate,
	.recalc_rate = lya_pcie_rate,
};

static void __iomem *lya_clock_map(struct device *dev, const char *prop,
				   resource_size_t addr)
{
	struct device_node *node = of_parse_phandle(dev->of_node, prop, 0);
	struct resource res;
	int ret;

	if (!node)
		return ERR_PTR(-EINVAL);
	ret = of_address_to_resource(node, 0, &res);
	of_node_put(node);
	if (ret || res.start != addr || resource_size(&res) < 0x1000)
		return ERR_PTR(-EINVAL);
	return devm_ioremap(dev, res.start, 0x1000) ?: ERR_PTR(-ENOMEM);
}

static int lya_pcie_clocks_probe(struct platform_device *pdev)
{
	static const char * const names[PCIE_CLOCKS] = {
		"lya_pcie_phy_apb", "lya_pcie_sys_apb", "lya_pcie_axi", "lya_pcie_aux"
	};
	struct device *dev = &pdev->dev;
	struct lya_pcie_clocks *r;
	unsigned int i;
	int ret;

	if (!of_machine_is_compatible("huawei,lya"))
		return -ENODEV;
	r = devm_kzalloc(dev, sizeof(*r), GFP_KERNEL);
	if (!r)
		return -ENOMEM;
	r->crg = lya_clock_map(dev, "huawei,pericrg", 0xfff35000);
	if (IS_ERR(r->crg))
		return PTR_ERR(r->crg);
	r->mmc1 = lya_clock_map(dev, "huawei,mmc1-crg", 0xfc186000);
	if (IS_ERR(r->mmc1))
		return PTR_ERR(r->mmc1);
	r->pll = devm_clk_get(dev, "pll0");
	if (IS_ERR(r->pll))
		return dev_err_probe(dev, PTR_ERR(r->pll), "PPLL0\n");
	r->sys = devm_clk_get(dev, "sys_ini");
	if (IS_ERR(r->sys))
		return dev_err_probe(dev, PTR_ERR(r->sys), "system clock\n");
	r->outputs = devm_kzalloc(dev, struct_size(r->outputs, hws, PCIE_CLOCKS), GFP_KERNEL);
	if (!r->outputs)
		return -ENOMEM;
	r->outputs->num = PCIE_CLOCKS;
	for (i = 0; i < PCIE_CLOCKS; i++) {
		struct lya_pcie_clock *c = &r->clock[i];
		struct clk_init_data init = {
			.name = names[i], .ops = &lya_pcie_clock_ops,
			.parent_data = &c->parent, .num_parents = 1,
			.flags = CLK_GET_RATE_NOCACHE,
		};

		c->clocks = r;
		c->id = i;
		c->parent.hw = __clk_get_hw(i == PCIE_AUX ? r->sys : r->pll);
		c->hw.init = &init;
		ret = devm_clk_hw_register(dev, &c->hw);
		if (ret)
			return ret;
		r->outputs->hws[i] = &c->hw;
	}
	return devm_of_clk_add_hw_provider(dev, of_clk_hw_onecell_get, r->outputs);
}

static const struct of_device_id lya_pcie_clocks_match[] = {
	{ .compatible = "huawei,lya-pcie-clocks" }, { }
};

static struct platform_driver lya_pcie_clocks_driver = {
	.probe = lya_pcie_clocks_probe,
	.driver = { .name = "lya-pcie-clocks", .of_match_table = lya_pcie_clocks_match },
};
builtin_platform_driver(lya_pcie_clocks_driver);
