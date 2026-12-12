// SPDX-License-Identifier: GPL-2.0-only
/* Enable the LYA HI1103 PMU 32 kHz gate using the Huawei clock definition. */
#include <linux/clk.h>
#include <linux/clk-provider.h>
#include <linux/device.h>
#include <linux/err.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/slab.h>
#include <linux/spmi.h>

#define LYA_PMU_32KB_REG 0x46
#define LYA_PMU_32KB_ENABLE BIT(0)

struct lya_wifi_32k {
	struct clk_hw hw;
	struct spmi_device *pmic;
};

static int lya_wifi_32k_prepare(struct clk_hw *hw)
{
	struct lya_wifi_32k *clock = container_of(hw, struct lya_wifi_32k, hw);
	u8 value;
	int ret;

	ret = spmi_ext_register_read(clock->pmic, LYA_PMU_32KB_REG, &value, 1);
	if (ret)
		return ret;
	if (value & LYA_PMU_32KB_ENABLE)
		return 0;
	/* This PMIC register is the reference clk_pmu32kb gate. Preserve the
	 * other bits and leave the gate enabled for other firmware consumers.
	 */
	value |= LYA_PMU_32KB_ENABLE;
	ret = spmi_ext_register_write(clock->pmic, LYA_PMU_32KB_REG, &value, 1);
	if (ret)
		return ret;
	ret = spmi_ext_register_read(clock->pmic, LYA_PMU_32KB_REG, &value, 1);
	if (ret)
		return ret;
	return value & LYA_PMU_32KB_ENABLE ? 0 : -EIO;
}

static const struct clk_ops lya_wifi_32k_ops = {
	.prepare = lya_wifi_32k_prepare,
};

static void lya_wifi_32k_put_pmic(void *data)
{
	struct spmi_device *pmic = data;

	put_device(&pmic->dev);
}

static int lya_wifi_32k_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct clk_parent_data parent = { .fw_name = "osc32k" };
	struct clk_init_data init = {
		.name = "lya_wifi_pmu32kb",
		.ops = &lya_wifi_32k_ops,
		.parent_data = &parent,
		.num_parents = 1,
	};
	struct device_node *node;
	struct lya_wifi_32k *clock;
	struct clk *osc;
	int ret;

	if (!of_machine_is_compatible("huawei,lya"))
		return -ENODEV;
	osc = devm_clk_get(dev, "osc32k");
	if (IS_ERR(osc))
		return dev_err_probe(dev, PTR_ERR(osc), "32 kHz oscillator\n");
	if (clk_get_rate(osc) != 32764)
		return -EINVAL;
	clock = devm_kzalloc(dev, sizeof(*clock), GFP_KERNEL);
	if (!clock)
		return -ENOMEM;
	node = of_parse_phandle(dev->of_node, "hisilicon,pmic", 0);
	if (!node)
		return -EINVAL;
	clock->pmic = spmi_find_device_by_of_node(node);
	of_node_put(node);
	if (!clock->pmic)
		return -EPROBE_DEFER;
	ret = devm_add_action_or_reset(dev, lya_wifi_32k_put_pmic, clock->pmic);
	if (ret)
		return ret;
	if (clock->pmic->usid != 9)
		return -EINVAL;
	clock->hw.init = &init;
	ret = devm_clk_hw_register(dev, &clock->hw);
	if (ret)
		return ret;
	return devm_of_clk_add_hw_provider(dev, of_clk_hw_simple_get, &clock->hw);
}

static const struct of_device_id lya_wifi_32k_match[] = {
	{ .compatible = "huawei,lya-wifi-pmu32kb-adopt" }, { }
};

static struct platform_driver lya_wifi_32k_driver = {
	.probe = lya_wifi_32k_probe,
	.driver = { .name = "lya-wifi-pmu32kb", .of_match_table = lya_wifi_32k_match },
};
builtin_platform_driver(lya_wifi_32k_driver);
