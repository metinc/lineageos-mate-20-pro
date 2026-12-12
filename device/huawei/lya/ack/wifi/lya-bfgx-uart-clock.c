// SPDX-License-Identifier: GPL-2.0-only
/* Kirin 980 UART4 clock and reset for the HI1103 BFGX transport. */
#include <linux/clk-provider.h>
#include <linux/iopoll.h>
#include <linux/module.h>
#include <linux/of_address.h>
#include <linux/platform_device.h>

#define UART4_BIT		BIT(14)
#define UART4_GATE_ENABLE	0x020
#define UART4_GATE_DISABLE	0x024
#define UART4_GATE_STATUS	0x02c
#define UART4_RESET_RELEASE	0x07c
#define UART4_RESET_STATUS	0x080
#define UARTH_MUX		0x0ac
#define UARTH_DIV		0x0b0
#define UARTH_GATE		0x0f4
#define PLL320_GATE		0x0f8
#define PLL320_MUX		0x100

struct lya_bfgx_clock {
	struct clk_hw hw;
	void __iomem *crg;
	unsigned long rate;
};

static int lya_bfgx_clock_enable(struct clk_hw *hw)
{
	struct lya_bfgx_clock *clock = container_of(hw, struct lya_bfgx_clock, hw);
	void __iomem *crg = clock->crg;
	u32 status;
	int ret;

	writel(UART4_BIT, crg + UART4_GATE_ENABLE);
	ret = readl_poll_timeout_atomic(crg + UART4_GATE_STATUS, status,
					status & UART4_BIT, 1, 1000);
	if (!ret) {
		writel(UART4_BIT, crg + UART4_RESET_RELEASE);
		ret = readl_poll_timeout_atomic(crg + UART4_RESET_STATUS, status,
						!(status & UART4_BIT), 1, 1000);
	}
	if (ret)
		writel(UART4_BIT, crg + UART4_GATE_DISABLE);
	return ret;
}

static void lya_bfgx_clock_disable(struct clk_hw *hw)
{
	struct lya_bfgx_clock *clock = container_of(hw, struct lya_bfgx_clock, hw);

	writel(UART4_BIT, clock->crg + UART4_GATE_DISABLE);
}

static unsigned long lya_bfgx_clock_rate(struct clk_hw *hw, unsigned long parent_rate)
{
	return container_of(hw, struct lya_bfgx_clock, hw)->rate;
}

static const struct clk_ops lya_bfgx_clock_ops = {
	.enable = lya_bfgx_clock_enable,
	.disable = lya_bfgx_clock_disable,
	.recalc_rate = lya_bfgx_clock_rate,
};

static int lya_bfgx_clock_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	const struct clk_init_data init = {
		.name = "lya_bfgx_uart4",
		.ops = &lya_bfgx_clock_ops,
	};
	struct lya_bfgx_clock *clock;
	struct device_node *node;
	struct resource crg;
	u32 pll;
	int ret;

	node = of_parse_phandle(dev->of_node, "hisilicon,crg-syscon", 0);
	if (!node)
		return -EINVAL;
	ret = of_address_to_resource(node, 0, &crg);
	of_node_put(node);
	if (ret || crg.start != 0xfff35000 || resource_size(&crg) != 0x1000)
		return -EINVAL;

	clock = devm_kzalloc(dev, sizeof(*clock), GFP_KERNEL);
	if (!clock)
		return -ENOMEM;
	/* Other CRG users own disjoint fields in this mapping. */
	clock->crg = devm_ioremap(dev, crg.start, resource_size(&crg));
	if (!clock->crg)
		return -ENOMEM;
	clock->hw.init = &init;

	/*
	 * Boot firmware can leave UARTH on the 19.2 MHz oscillator, below
	 * the rate required for 4 Mbaud. Use the stock PLL feed and /3
	 * divider. UART4 is the only UARTH consumer in the LYA ACK tree.
	 * Retain the PLL selection shared with PCIe.
	 */
	pll = readl(clock->crg + PLL320_MUX);
	writel(BIT(26) | BIT(10), clock->crg + PLL320_GATE);
	writel(BIT(27) | BIT(11), clock->crg + UARTH_GATE);
	writel(0xf0000000 | (2 << 12), clock->crg + UARTH_DIV);
	writel(BIT(20) | BIT(4), clock->crg + UARTH_MUX);
	if (!(readl(clock->crg + PLL320_GATE) & BIT(10)) ||
	    !(readl(clock->crg + UARTH_GATE) & BIT(11)) ||
	    (readl(clock->crg + UARTH_DIV) & 0xf000) != (2 << 12) ||
	    !(readl(clock->crg + UARTH_MUX) & BIT(4)))
		return dev_err_probe(dev, -EIO, "UART4 clock configuration did not latch\n");
	clock->rate = (pll & BIT(0) ? 1660000000UL : 1920000000UL) / 15;
	ret = devm_clk_hw_register(dev, &clock->hw);
	if (ret)
		return ret;
	dev_info(dev, "UART4 parent rate %lu Hz\n", clock->rate);
	return devm_of_clk_add_hw_provider(dev, of_clk_hw_simple_get, &clock->hw);
}

static const struct of_device_id lya_bfgx_clock_match[] = {
	{ .compatible = "huawei,lya-bfgx-uart-clock" },
	{ }
};
MODULE_DEVICE_TABLE(of, lya_bfgx_clock_match);

static struct platform_driver lya_bfgx_clock_driver = {
	.probe = lya_bfgx_clock_probe,
	.driver = {
		.name = "lya-bfgx-uart-clock",
		.of_match_table = lya_bfgx_clock_match,
	},
};
module_platform_driver(lya_bfgx_clock_driver);
MODULE_LICENSE("GPL");
