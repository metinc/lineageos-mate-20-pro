// SPDX-License-Identifier: GPL-2.0-only
/* Initial cold-boot Kirin980 variant. Native HS/PM/recovery follow bring-up. */
#include <linux/clk.h>
#include <linux/dma-mapping.h>
#include <linux/interrupt.h>
#include <linux/iopoll.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/of_address.h>
#include <linux/of_irq.h>
#include <linux/platform_device.h>
#include <linux/pm_runtime.h>
#include <linux/pm.h>
#include <linux/regulator/consumer.h>
#include <linux/soc/hisilicon/lya-usb-gates.h>
#include <linux/spmi.h>
#include <scsi/scsi_device.h>
#include "ufshcd-pltfrm.h"
#include "lya-ufs-host-ack.h"
#include "lya-ufs-link-ack.h"
#include "lya-ufs-pmic-ack.h"
#include "lya-ufs-mphy-image.h"

struct lya_ufs_platform {
	struct device *dev;
	struct mutex lock;
	struct lya_ufs_soc_ack soc;
	struct lya_ufs_host_ack host;
	struct lya_ufs_link_ack link;
	struct clk *parent;
	void __iomem *sctrl;
	bool parent_held, exited, link_prepared, link_ready;
	bool vcc_vote, vcc_uncertain;
	bool experimental_hs, experimental_pm;
	bool pm_prepared, pm_suspended, pm_disabled;
	u32 pm_phy_clock;
	unsigned int pm_ref_select;
};

/* Stop DMA before either a clock release or the core's devres unwind. */
static void lya_platform_stop(struct lya_ufs_platform *p)
{
	struct ufs_hba *hba = p->host.hba;
	u32 value;

	ufshcd_writel(hba, 0, REG_INTERRUPT_ENABLE);
	ufshcd_readl(hba, REG_INTERRUPT_ENABLE);
	ufshcd_writel(hba, 0, REG_CONTROLLER_ENABLE);
	if (readl_poll_timeout(hba->mmio_base + REG_CONTROLLER_ENABLE, value,
			       !(value & CONTROLLER_ENABLE), 10, 25000))
		panic("LYA UFS HCI stop unconfirmed; retaining DMA memory and clocks");
	/* Also valid before request_irq: the IRQ number has already been mapped. */
	synchronize_irq(hba->irq);
}

static int lya_platform_init(struct ufs_hba *hba)
{
	struct lya_ufs_platform *p = dev_get_platdata(hba->dev);
	int ret;

	if (!p)
		return -EINVAL;
	ufshcd_set_variant(hba, p);
	p->host.hba = p->link.hba = hba;
	hba->quirks |= UFSHCD_QUIRK_PRE_LINK_ERRORS_FATAL |
		UFSHCD_QUIRK_VOPS_ERRORS_FATAL | UFSHCD_QUIRK_BROKEN_AUTO_HIBERN8;
	/* Initial diagnostics hold all resources; no clock scaling or gating. */
	hba->caps = 0;
	hba->rpm_lvl = UFS_PM_LVL_0;
	hba->spm_lvl = p->experimental_pm ? UFS_PM_LVL_3 : UFS_PM_LVL_0;
	hba->vcc_off_delay_us = 20000;
	mutex_lock(&p->lock);
	ret = clk_prepare_enable(p->parent);
	if (ret)
		goto out;
	p->parent_held = true;
	/* The fixed parent is reserved before accessing the inherited HCI. */
	lya_platform_stop(p);
	p->link.phy_options.rhold = !!(readl(p->sctrl + 8) & BIT(22));
	ret = lya_ufs_host_ack_init(&p->host);
out:
	mutex_unlock(&p->lock);
	return ret;
}

static void lya_platform_exit(struct ufs_hba *hba)
{
	struct lya_ufs_platform *p = ufshcd_get_variant(hba);

	if (!p || p->exited)
		return;
	mutex_lock(&p->lock);
	if (p->parent_held)
		lya_platform_stop(p);
	if (p->soc.subsystem_clock_held) {
		/* HCI is now stopped. A poisoned provider retains its own pins. */
		clk_disable_unprepare(p->soc.subsystem_clock);
		p->soc.subsystem_clock_held = false;
	}
	if (p->parent_held) {
		clk_disable_unprepare(p->parent);
		p->parent_held = false;
	}
	p->exited = true;
	mutex_unlock(&p->lock);
}

static int lya_platform_hce(struct ufs_hba *hba, enum ufs_notify_change_status status)
{
	struct lya_ufs_platform *p = ufshcd_get_variant(hba);
	int ret;

	mutex_lock(&p->lock);
	ret = lya_ufs_host_ack_hce_notify(&p->host, status);
	mutex_unlock(&p->lock);
	return ret;
}

static int lya_platform_link(struct ufs_hba *hba, enum ufs_notify_change_status status)
{
	struct lya_ufs_platform *p = ufshcd_get_variant(hba);
	int ret = -EPROTO;

	mutex_lock(&p->lock);
	/* Core EH exits without hardware recovery until its WLUN exists. */
	if (READ_ONCE(hba->ufs_device_wlun) ||
	    p->host.phase != LYA_UFS_HOST_HCE_READY || p->soc.faulted)
		goto out;
	if (status == PRE_CHANGE && !p->link_prepared) {
		dev_info(p->dev, "LYA UFS M-PHY setup and 6144-word upload starting\n");
		ret = lya_ufs_link_ack_pre(&p->link);
		if (!ret)
			p->link_prepared = true;
	} else if (status == POST_CHANGE && p->link_prepared && !p->link_ready) {
		ret = lya_ufs_link_ack_post(&p->link);
		if (!ret) {
			p->link_ready = true;
			dev_info(p->dev, "LYA UFS link ready; device discovery next\n");
		}
	}
out:
	if (ret)
		p->soc.faulted = true;
	mutex_unlock(&p->lock);
	return ret;
}

static int lya_platform_reset(struct ufs_hba *hba)
{
	struct lya_ufs_platform *p = ufshcd_get_variant(hba);
	int ret = -EOPNOTSUPP;

	mutex_lock(&p->lock);
	/* Core's initial device reset only; later EH needs full SoC recovery. */
	if (p->host.phase == LYA_UFS_HOST_SOC_READY && !p->soc.faulted)
		ret = lya_ufs_soc_ack_device_reset(&p->soc);
	if (ret)
		p->soc.faulted = true;
	mutex_unlock(&p->lock);
	return ret;
}

static int lya_platform_dma(struct ufs_hba *hba)
{
	/* Core allocates coherent descriptors and maps payloads via DMA API. */
	return dma_set_mask_and_coherent(hba->dev, DMA_BIT_MASK(32));
}

static int lya_platform_negotiate(struct ufs_hba *hba,
		const struct ufs_pa_layer_attr *maximum, struct ufs_pa_layer_attr *agreed)
{
	struct ufs_host_params params;
	struct lya_ufs_platform *p = ufshcd_get_variant(hba);

	ufshcd_init_host_params(&params);

	if (!p->experimental_hs) {
		params.desired_working_mode = UFS_PWM_MODE;
		params.pwm_rx_gear = params.pwm_tx_gear = 1;
	}
	/* Opt-in HS uses ACK defaults: gear <= 3, two lanes, FAST, rate B.
	 * Those match the live LYA DT including broken-fastauto. */
	return ufshcd_negotiate_pwr_params(&params, maximum, agreed);
}

static int lya_platform_power(struct ufs_hba *hba, enum ufs_notify_change_status status,
			      struct ufs_pa_layer_attr *power)
{
	struct lya_ufs_platform *p = ufshcd_get_variant(hba);
	int ret = 0;

	mutex_lock(&p->lock);
	if (!power || !p->link_ready || p->soc.faulted ||
	    (status != PRE_CHANGE && status != POST_CHANGE))
		ret = -EOPNOTSUPP;
	else if (p->experimental_hs) {
		if (!power->gear_rx || power->gear_rx > 3 || !power->gear_tx ||
		    power->gear_tx > 3 || power->hs_rate != PA_HS_MODE_B ||
		    power->pwr_rx != FAST_MODE || power->pwr_tx != FAST_MODE)
			ret = -EOPNOTSUPP;
		else if (status == PRE_CHANGE)
			ret = lya_ufs_link_ack_hs_pre(&p->link);
	} else if (power->gear_rx != 1 || power->gear_tx != 1 ||
		   power->pwr_rx != SLOW_MODE || power->pwr_tx != SLOW_MODE)
		ret = -EOPNOTSUPP;
	if (ret)
		p->soc.faulted = true;
	mutex_unlock(&p->lock);
	return ret;
}

#include "lya-ufs-pm.inc"

static void lya_platform_scsi(struct scsi_device *sdev)
{
	sdev->rpm_autosuspend = 0;
}

static const struct ufs_hba_variant_ops lya_platform_vops = {
	.name = "kirin980-lya", .init = lya_platform_init, .exit = lya_platform_exit,
	.set_dma_mask = lya_platform_dma, .hce_enable_notify = lya_platform_hce,
	.link_startup_notify = lya_platform_link, .device_reset = lya_platform_reset,
	.negotiate_pwr_mode = lya_platform_negotiate, .pwr_change_notify = lya_platform_power,
	.suspend = lya_platform_suspend, .resume = lya_platform_resume,
	.config_scsi_dev = lya_platform_scsi,
};

static void lya_supplier_put(void *data)
{
	put_device(data);
}

static void lya_vcc_put(void *data)
{
	struct lya_ufs_platform *p = data;

	/* No count is inferred after an adoption read error. Keep its exclusive
	 * handle until reboot rather than issuing an unbalanced disable/put.
	 */
	if (p->vcc_uncertain || (p->vcc_vote && regulator_disable(p->soc.vcc))) {
		dev_err(p->dev, "LYA UFS retaining uncertain exclusive VCC handle until reboot\n");
		return;
	}
	regulator_put(p->soc.vcc);
}

static bool lya_resource(struct resource *r, resource_size_t start, resource_size_t size)
{
	return r && resource_type(r) == IORESOURCE_MEM && r->start == start && resource_size(r) == size;
}

static int lya_platform_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct device_node *np, *rail, *regulators, *vcc;
	struct spmi_device *supplier;
	struct lya_ufs_platform *p;
	struct resource window;
	struct of_phandle_args irq;
	bool valid;
	int ret, cleanup;

	if (!of_machine_is_compatible("huawei,lya") ||
	    !of_property_read_bool(dev->of_node, "hisilicon,experimental-cold-ufs") || dev->platform_data)
		return -EINVAL;
	ret = of_irq_parse_one(dev->of_node, 0, &irq);
	if (ret)
		return ret;
	valid = irq.args_count == 3 && irq.args[0] == 0 && irq.args[1] == 278 &&
		irq.args[2] == 4 && of_device_is_compatible(irq.np, "arm,gic-v3");
	of_node_put(irq.np);
	if (!valid)
		return -EINVAL;
	if (!lya_resource(platform_get_resource(pdev, IORESOURCE_MEM, 0), 0xff3c0000, 0x20000) ||
	    !lya_resource(platform_get_resource(pdev, IORESOURCE_MEM, 1), 0xff3e0000, 0x1000) ||
	    of_property_present(dev->of_node, "vcc-supply") ||
	    of_property_present(dev->of_node, "freq-table-hz") ||
	    of_property_present(dev->of_node, "operating-points-v2"))
		return -EINVAL;
	p = devm_kzalloc(dev, sizeof(*p), GFP_KERNEL);
	if (!p)
		return -ENOMEM;
	p->dev = dev;
	p->experimental_hs = of_property_read_bool(dev->of_node,
					       "hisilicon,experimental-ufs-hs");
	p->experimental_pm = of_property_read_bool(dev->of_node,
					       "hisilicon,system-sleep-hibern8");
	mutex_init(&p->lock);
	p->soc.lifecycle_lock = &p->lock;
	p->host.soc = p->link.soc = &p->soc;
	p->link.firmware = lya_mphy_image;
	p->link.firmware_words = ARRAY_SIZE(lya_mphy_image);
	p->link.tx_equalizer = 35;
	p->link.broken_clk_gate_bypass = true;
	p->soc.vcc_policy.reset_retry_max = 3;
	p->soc.sys = devm_platform_ioremap_resource(pdev, 1);
	if (IS_ERR(p->soc.sys))
		return PTR_ERR(p->soc.sys);
	np = of_parse_phandle(dev->of_node, "hisilicon,sctrl-syscon", 0);
	if (!np)
		return -EINVAL;
	ret = of_address_to_resource(np, 0, &window);
	valid = !of_property_read_bool(np, "big-endian");
	of_node_put(np);
	if (ret || !valid || !lya_resource(&window, 0xfff0a000, 0x1000))
		return -EINVAL;
	p->sctrl = devm_ioremap(dev, window.start, resource_size(&window));
	if (!p->sctrl)
		return -ENOMEM;
	p->soc.subsystem_clock = devm_clk_get(dev, "subsystem");
	if (IS_ERR(p->soc.subsystem_clock))
		return PTR_ERR(p->soc.subsystem_clock);
	ret = lya_ufs_subsystem_clock_health(p->soc.subsystem_clock);
	if (ret)
		return ret;
	p->parent = devm_clk_get(dev, "parent");
	if (IS_ERR(p->parent))
		return PTR_ERR(p->parent);
	ret = lya_usb_clocks_health(p->parent);
	if (ret)
		return ret;
	if (clk_get_rate(p->parent) < 1659000000 || clk_get_rate(p->parent) > 1661000000)
		return -ERANGE;
	np = of_parse_phandle(dev->of_node, "hisilicon,pmic", 0);
	if (!np)
		return -EINVAL;
	regulators = of_get_child_by_name(np, "regulators");
	rail = of_get_child_by_name(regulators, "ldo15");
	vcc = of_parse_phandle(dev->of_node, "lya-vcc-supply", 0);
	valid = rail && rail == vcc &&
		of_device_is_compatible(np, "hisilicon,hi6421v700-lya-usb-ufs-active");
	of_node_put(vcc); of_node_put(rail); of_node_put(regulators);
	supplier = valid ? spmi_find_device_by_of_node(np) : NULL;
	of_node_put(np);
	if (!valid)
		return -EINVAL;
	if (!supplier)
		return -EPROBE_DEFER;
	ret = devm_add_action_or_reset(dev, lya_supplier_put, &supplier->dev);
	if (ret)
		return ret;
	if (!device_link_add(dev, &supplier->dev, DL_FLAG_AUTOREMOVE_CONSUMER))
		return -ENOMEM;
	p->soc.pmic = lya_ufs_pmic_map(supplier);
	if (IS_ERR(p->soc.pmic))
		return PTR_ERR(p->soc.pmic);
	p->soc.vcc = regulator_get_exclusive(dev, "lya-vcc");
	if (IS_ERR(p->soc.vcc))
		return PTR_ERR(p->soc.vcc);
	ret = regulator_is_enabled(p->soc.vcc);
	p->vcc_vote = ret > 0;
	p->vcc_uncertain = ret < 0;
	cleanup = devm_add_action_or_reset(dev, lya_vcc_put, p);
	if (cleanup)
		return cleanup;
	if (ret <= 0)
		return ret ? ret : -ENODEV;
	ret = regulator_get_voltage(p->soc.vcc);
	if (ret != 2950000)
		return ret < 0 ? ret : -ERANGE;
	dev->platform_data = p;
	ret = ufshcd_pltfrm_init(pdev, &lya_platform_vops);
	if (ret) {
		if (p->host.hba)
			lya_platform_exit(p->host.hba);
		dev->platform_data = NULL;
		dev_set_drvdata(dev, NULL);
		return ret;
	}
	pm_runtime_forbid(dev);
	dev_info(dev, "LYA UFS cold-boot driver active; %s, DMA32, no runtime PM\n",
		 p->experimental_hs ? "HS requested" : "PWM G1");
	return 0;
}

static const struct of_device_id lya_platform_match[] = {
	{ .compatible = "huawei,lya-kirin980-ufs" }, { }
};
MODULE_DEVICE_TABLE(of, lya_platform_match);
static struct platform_driver lya_platform_driver = {
	.probe = lya_platform_probe,
	.driver = { .name = "ufs-kirin980-lya", .of_match_table = lya_platform_match,
		.suppress_bind_attrs = true, .pm = pm_sleep_ptr(&lya_ufs_pm_ops) },
};
builtin_platform_driver(lya_platform_driver);
MODULE_DESCRIPTION("Experimental cold-boot Kirin980 LYA UFS variant");
MODULE_LICENSE("GPL");
