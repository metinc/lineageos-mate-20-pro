// SPDX-License-Identifier: GPL-2.0-only
/* Fixed-sink diagnostic glue. Activate the PHY before DWC3's first ID read. */
#include <linux/io.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/of_address.h>
#include <linux/of_platform.h>
#include <linux/phy/phy.h>
#include <linux/platform_device.h>
#include <linux/pm.h>
#include <linux/workqueue.h>
#include <linux/power_supply.h>
#include <linux/notifier.h>
#include <linux/pm_wakeup.h>
#include <linux/alarmtimer.h>
#include <linux/lya-pmic-vbus.h>
#include "lya-usb2-phy.h"
#if IS_ENABLED(CONFIG_HUAWEI_LYA_BATTERY_POWER)
#include <linux/lya-battery-providers.h>
#endif

#define LYA_DWC3_GUCTL1	0xc11c
#define LYA_DWC3_GSNPSID	0xc120
#define LYA_DWC3_FORCE20	BIT(26)

struct lya_usb2_glue {
	struct phy *phy;
	struct device *dev;
	struct lya_coul_observer *source_coul;
	struct power_supply *source_usb;
	struct wakeup_source *source_wake;
	struct alarm source_retry_alarm;
	ktime_t source_retry_deadline;
	bool source_retry_armed;
	unsigned int source_retry_wakes;
	struct lya_pmic_vbus *vbus_events;
	struct notifier_block source_notifier;
	unsigned int source_seen_epoch;
	bool source_irq_armed;
	struct delayed_work source_work;
	struct mutex source_lock;
	bool source_managed, source_child, source_stopping, source_pm, source_recheck, source_present, source_needs_halt;
	bool source_fcp_probed, source_fcp;
	u32 source_stopped_dctl, source_stopped_dsts;
	enum lya_bc12_type source_kind;
	unsigned int source_generation, source_bias_sequence;
	bool source_bias_valid;
	struct lya_bc12_snapshot source_bias;
	int source_error;
	bool initialized;
	bool powered;
	bool suspended, faulted, system_pm;
	resource_size_t core_ctrl;
	u32 core_id;
};

static bool lya_usb2_string(struct device_node *np, const char *name,
			    const char *expected)
{
	const char *value;

	return !of_property_read_string(np, name, &value) && !strcmp(value, expected);
}

/* Return a held child reference, accepting exactly one fixed-device child. */
static struct device_node *lya_usb2_child(struct device_node *np)
{
	struct device_node *child, *selected = NULL, *phy, *child_phy;

	for_each_available_child_of_node(np, child) {
		if (selected || !of_device_is_compatible(child, "snps,dwc3")) {
			of_node_put(selected);
			of_node_put(child);
			return ERR_PTR(-EINVAL);
		}
		selected = of_node_get(child);
	}
	if (!selected)
		return ERR_PTR(-ENODEV);
	if (!lya_usb2_string(selected, "dr_mode", "peripheral") ||
	    !lya_usb2_string(selected, "maximum-speed", "high-speed") ||
	    !lya_usb2_string(selected, "phy_type", "utmi_wide") ||
	    !lya_usb2_string(selected, "snps,hsphy_interface", "utmi") ||
	    !lya_usb2_string(selected, "phy-names", "usb2-phy") ||
	    of_property_count_strings(selected, "phy-names") != 1 ||
	    of_count_phandle_with_args(selected, "phys", "#phy-cells") != 1 ||
	    of_find_property(selected, "usb-role-switch", NULL) ||
	    of_find_property(selected, "extcon", NULL))
		goto invalid;
	phy = of_parse_phandle(np, "phys", 0);
	child_phy = of_parse_phandle(selected, "phys", 0);
	if (!phy || phy != child_phy ||
	    !of_device_is_compatible(phy, "hisilicon,kirin980-usb2-phy")) {
		of_node_put(phy);
		of_node_put(child_phy);
		goto invalid;
	}
	of_node_put(phy);
	of_node_put(child_phy);
	return selected;
invalid:
	of_node_put(selected);
	return ERR_PTR(-EINVAL);
}

static int lya_usb2_drop(struct device *dev, struct lya_usb2_glue *g)
{
	int ret;

	if (g->powered) {
		ret = phy_power_off(g->phy);
		if (ret)
			return ret;
		g->powered = false;
	}
	if (g->initialized) {
		ret = phy_exit(g->phy);
		if (ret) {
			dev_err(dev, "LYA_USB2 release=%d; provider retained resources\n", ret);
			return ret;
		}
		g->initialized = false;
	}
	return 0;
}

/* Called only before child probe or while its PM callback has stopped it.
 * The parent must re-establish PHY/clock ownership before mapping the core.
 */
static int lya_usb2_core_prepare(struct device *dev, struct lya_usb2_glue *g)
{
	void __iomem *core;
	u32 id, old, value;
	int ret = lya_usb2_phy_check(g->phy, true);

	if (ret)
		return ret;
	core = ioremap(g->core_ctrl, 8);
	if (!core)
		return -ENOMEM;
	id = readl(core + LYA_DWC3_GSNPSID - LYA_DWC3_GUCTL1);
	if (((id >> 16) != 0x3331 && (id >> 16) != 0x5533) ||
	    (g->core_id && id != g->core_id)) {
		ret = -ENODEV;
		goto out;
	}
	old = readl(core);
	writel(old | LYA_DWC3_FORCE20, core);
	value = readl(core);
	if (value != (old | LYA_DWC3_FORCE20)) {
		ret = -EIO;
		goto out;
	}
	g->core_id = id;
	dev_info(dev, "LYA_USB2 core id=%08x GUCTL1=%08x; USB2 clock restored\n", id, value);
out:
	iounmap(core);
	return ret;
}

static int lya_usb2_get(struct device *dev, struct lya_usb2_glue *g)
{
	int ret;

	if (g->faulted)
		return -EIO;
	if (!g->initialized) {
		ret = phy_set_mode(g->phy, PHY_MODE_USB_DEVICE);
		if (ret)
			return ret;
		ret = phy_init(g->phy);
		if (ret)
			return ret;
		g->initialized = true;
	}
	if (!g->powered) {
		ret = phy_power_on(g->phy);
		if (ret)
			return ret;
		g->powered = true;
	}
	return lya_usb2_core_prepare(dev, g);
}

#if IS_ENABLED(CONFIG_HUAWEI_LYA_BATTERY_POWER)
static int lya_usb2_vbus_read(void *ctx, bool *present)
{
	return lya_battery_vbus_read(ctx, present);
}
#endif

static int lya_usb2_initial_bc12(struct device *dev, struct phy *phy,
				 enum lya_bc12_type *type)
{
#if IS_ENABLED(CONFIG_HUAWEI_LYA_BATTERY_POWER)
	struct lya_coul_observer *coul = devm_lya_battery_coul_get(dev);
	struct lya_bc12_vbus vbus = { .read = lya_usb2_vbus_read };

	*type = LYA_BC12_UNKNOWN;
	if (IS_ERR(coul))
		return PTR_ERR(coul);
	vbus.ctx = coul;
	return lya_usb2_phy_bc12_diagnostic(phy, &vbus, type);
#else
	*type = LYA_BC12_UNKNOWN;
	return -EOPNOTSUPP;
#endif
}

#include "lya-usb2-source.inc"

static int lya_usb2_glue_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct device_node *child;
	struct lya_usb2_glue *g;
	struct resource res;
	enum lya_bc12_type initial_type;
	int ret;

	if (!of_machine_is_compatible("huawei,lya") ||
	    !of_property_read_bool(dev->of_node, "hisilicon,experimental-cold-usb2") ||
	    !lya_usb2_string(dev->of_node, "phy-names", "usb2-phy") ||
	    of_property_count_strings(dev->of_node, "phy-names") != 1 ||
	    of_count_phandle_with_args(dev->of_node, "phys", "#phy-cells") != 1)
		return -ENODEV;
	child = lya_usb2_child(dev->of_node);
	if (IS_ERR(child))
		return dev_err_probe(dev, PTR_ERR(child), "invalid fixed USB2 child\n");
	ret = of_address_to_resource(child, 0, &res);
	if (!ret && (resource_type(&res) != IORESOURCE_MEM ||
		     res.start != 0xff100000ULL || resource_size(&res) != 0x100000 ||
		     of_property_read_bool(child, "big-endian")))
		ret = -EINVAL;
	of_node_put(child);
	if (ret)
		return ret;
	g = devm_kzalloc(dev, sizeof(*g), GFP_KERNEL);
	if (!g)
		return -ENOMEM;
	g->phy = devm_phy_get(dev, "usb2-phy");
	if (IS_ERR(g->phy))
		return dev_err_probe(dev, PTR_ERR(g->phy), "USB2 PHY unavailable\n");
	g->dev = dev;
	platform_set_drvdata(pdev, g);
	g->core_ctrl = res.start + LYA_DWC3_GUCTL1;
	g->system_pm = of_property_read_bool(dev->of_node, "hisilicon,system-sleep-cold-reentry");
	g->source_managed = of_property_read_bool(dev->of_node, "hisilicon,bc12-source-managed");
	ret = lya_usb2_get(dev, g);
	if (ret)
		goto drop;
	if (g->source_managed) {
		if (of_property_read_bool(dev->of_node, "hisilicon,initial-bc12-diagnostic")) {
			ret = -EINVAL;
			goto drop;
		}
		ret = lya_source_init(g);
		if (ret)
			goto drop;
		WRITE_ONCE(g->source_irq_armed, true);
		queue_delayed_work(system_freezable_wq, &g->source_work, 0);
		return 0;
	}
	/* Diagnostic classification is boot-only. Remove all detection bias before
	 * the child can probe; never interpret this observation as a live contract.
	 * In particular no DCP/CDP VDP_SRC is retained or charging current raised.
	 */
	if (of_property_read_bool(dev->of_node, "hisilicon,initial-bc12-diagnostic")) {
		ret = lya_usb2_initial_bc12(dev, g->phy, &initial_type);
		dev_info(dev, "LYA_USB2 initial_bc12=%u result=%d diagnostic=1 allowance_unchanged=1\n",
			 initial_type, ret);
		if (ret && ret != -ENOLINK && ret != -ETIMEDOUT)
			goto drop;
		/* A clean timeout/absent source may still enumerate normally. Failed
		 * cleanup latches a PHY fault and must prevent controller startup.
		 */
		ret = lya_usb2_phy_check(g->phy, true);
		if (ret)
			goto drop;
	}
	/* Parent holds a PHY reference for this boot; child uses normal refcounts. */
	ret = of_platform_populate(dev->of_node, NULL, NULL, dev);
	if (ret) {
		of_platform_depopulate(dev);
		goto drop;
	}
	return 0;
drop:
	lya_usb2_drop(dev, g);
	return ret;
}

static void lya_usb2_glue_teardown(struct platform_device *pdev)
{
	struct lya_usb2_glue *g = platform_get_drvdata(pdev);

	if (lya_source_stop(g)) {
		dev_err(&pdev->dev, "source withdrawal failed; resources retained\n");
		return;
	}
	of_platform_depopulate(&pdev->dev);
	lya_usb2_drop(&pdev->dev, g);
}

/* Child DWC3 stops DMA/IRQs and drops its references first. Parent owns the
 * final PHY exit and cold initialization before child resume can touch MMIO.
 */
static int lya_usb2_glue_suspend(struct device *dev)
{
	struct lya_usb2_glue *g = dev_get_drvdata(dev);
	int ret, restore;

	if (!g->system_pm)
		return -EBUSY;
	if (g->faulted)
		return -EIO;
	if (g->suspended)
		return 0;
	if (g->source_managed) {
		ret = lya_usb2_phy_bc12_end(g->phy);
		if (ret)
			goto fault;
	}
	ret = lya_usb2_drop(dev, g);
	if (ret)
		goto fault;
	ret = lya_usb2_phy_check(g->phy, false);
	if (ret) {
		/* A remaining owner prevents cold shutdown. Reacquire our votes
		 * before PM rolls the child back; do not claim a completed exit. */
		restore = lya_usb2_get(dev, g);
		if (restore) {
			ret = restore;
			goto fault;
		}
		return ret;
	}
	g->suspended = true;
	dev_info(dev, "LYA_USB2 system suspend: PHY exited, clocks/reset verified\n");
	return 0;
fault:
	g->faulted = true;
	lya_source_pm_fault(g, ret);
	dev_err(dev, "LYA_USB2 suspend failed=%d; uncertain resources retained\n", ret);
	return ret;
}

static int lya_usb2_glue_resume(struct device *dev)
{
	struct lya_usb2_glue *g = dev_get_drvdata(dev);
	int ret;

	if (g->faulted)
		return -EIO;
	if (!g->suspended)
		return -EINVAL;
	ret = lya_usb2_get(dev, g);
	if (ret) {
		g->faulted = true;
		lya_source_pm_fault(g, ret);
		dev_err(dev, "LYA_USB2 resume failed=%d; resources retained\n", ret);
		return ret;
	}
	g->suspended = false;
	dev_info(dev, "LYA_USB2 system resume: PHY/core ready before child\n");
	return 0;
}

static const struct dev_pm_ops lya_usb2_glue_pm = {
	.prepare = lya_usb2_glue_prepare,
	.complete = lya_usb2_glue_complete,
	.suspend = lya_usb2_glue_suspend,
	.resume = lya_usb2_glue_resume,
	.freeze = lya_usb2_glue_suspend,
	.thaw = lya_usb2_glue_resume,
	.poweroff = lya_usb2_glue_suspend,
	.restore = lya_usb2_glue_resume,
};

static const struct of_device_id lya_usb2_glue_match[] = {
	{ .compatible = "hisilicon,kirin980-usb2-dwc3" },
	{ }
};
MODULE_DEVICE_TABLE(of, lya_usb2_glue_match);

static struct platform_driver lya_usb2_glue_driver = {
	.probe = lya_usb2_glue_probe,
	.remove = lya_usb2_glue_teardown,
	.shutdown = lya_usb2_glue_teardown,
	.driver = {
		.name = "lya-usb2-glue",
		.of_match_table = lya_usb2_glue_match,
		.pm = &lya_usb2_glue_pm,
		.dev_groups = lya_usb_source_groups,
		.suppress_bind_attrs = true,
	},
};
module_platform_driver(lya_usb2_glue_driver);
MODULE_DESCRIPTION("LYA fixed-peripheral experimental USB2 DWC3 glue");
MODULE_LICENSE("GPL");
