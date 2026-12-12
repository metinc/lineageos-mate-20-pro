// SPDX-License-Identifier: GPL-2.0-only
/* LYA cold-handoff USB2 experiment; no DP, ASP, TCPC or VBUS-source driver. */
#include <linux/clk.h>
#include <linux/delay.h>
#include <linux/io.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/of_address.h>
#include <linux/phy/phy.h>
#include <linux/platform_device.h>
#include <linux/regulator/consumer.h>
#include <linux/soc/hisilicon/lya-usb-gates.h>

#include "lya-usb2-phy-core.h"
#include "lya-usb2-phy.h"
#include "lya-usb2-bc12.h"

struct lya_usb2_phy {
	struct device *dev;
	void __iomem *base[3];
	struct clk *clocks[LYA_U2_CLOCKS];
	struct regulator *supply;
	struct lya_u2_state state;
	bool clock_fault, bc12_held;
	u32 bc12_saved_ctrl0;
};

static bool lya_usb2_misc_accessible(struct lya_usb2_phy *p)
{
	void __iomem *crg = p->base[LYA_U2_CRG];

	return (readl(crg + 0x00c) & LYA_U2_HCLK_BIT) &&
	       (readl(crg + 0x04c) & LYA_U2_ACLK_REF) == LYA_U2_ACLK_REF &&
	       !(readl(crg + 0x098) & LYA_U2_RESETS);
}

static bool lya_usb2_read_allowed(unsigned int bank, u32 off)
{
	switch (bank) {
	case LYA_U2_CRG:
		return off == 0x008 || off == 0x00c || off == 0x048 ||
		       off == 0x04c || off == 0x098;
	case LYA_U2_SC:
		return off == 0x1b8 || off == 0x1bc || off == 0x600 ||
		       off == 0x604 || off == 0x608 || off == 0x60c || off == 0x610 || off == 0x618;
	case LYA_U2_MISC:
		return off == 0x000 || off == 0x004 || off == 0x07c || off == 0x0a0 ||
		       off == LYA_BC_CTRL0 || off == LYA_BC_CTRL1 || off == LYA_BC_STS0;
	default:
		return false;
	}
}

static int lya_usb2_read(void *ctx, unsigned int bank, u32 off, u32 *value)
{
	struct lya_usb2_phy *p = ctx;

	if (!lya_usb2_read_allowed(bank, off))
		return -EINVAL;
	if (bank == LYA_U2_MISC && !lya_usb2_misc_accessible(p))
		return -EHOSTDOWN;
	*value = readl(p->base[bank] + off);
	return 0;
}

static u32 lya_usb2_write_mask(unsigned int bank, u32 off)
{
	if (bank == LYA_U2_SC) {
		switch (off) {
		case 0x600: return BIT(5) | BIT(6) | BIT(8) | BIT(9);
		case 0x604: return ~0U;
		case 0x608: return BIT(0);
		case 0x60c: return BIT(3) | BIT(4) | BIT(12);
		case 0x618: return BIT(0);
		case LYA_BC_CTRL2: return LYA_BC_BIAS;
		}
	} else if (bank == LYA_U2_MISC) {
		switch (off) {
		case 0x000: return BIT(6) | BIT(7);
		case 0x004: return BIT(1);
		case LYA_BC_CTRL0: return LYA_BC_SUSPEND_N | LYA_BC_DM_PULL;
		case LYA_BC_CTRL1: return LYA_BC_MODE;
		case 0x07c: return 0xf0;
		case 0x0a0: return LYA_U2_CTRL_N | LYA_U2_COMBO_N;
		}
	}
	return 0;
}

static int lya_usb2_write(void *ctx, unsigned int bank, u32 off, u32 value)
{
	struct lya_usb2_phy *p = ctx;
	u32 mask, old;
	int ret;

	if (bank == LYA_U2_CRG) {
		if ((off != 0x090 && off != 0x094) || value != LYA_U2_RESETS)
			return -EINVAL;
	} else {
		mask = lya_usb2_write_mask(bank, off);
		if (!mask)
			return -EINVAL;
		ret = lya_usb2_read(ctx, bank, off, &old);
		if (ret)
			return ret;
		if ((old ^ value) & ~mask)
			return -EPERM;
		/* No code path may release the combo PHY. */
		if (bank == LYA_U2_MISC && off == 0x0a0 && (value & LYA_U2_COMBO_N))
			return -EPERM;
	}
	writel(value, p->base[bank] + off);
	return 0;
}

static int lya_usb2_clock(void *ctx, unsigned int clock, bool on)
{
	struct lya_usb2_phy *p = ctx;
	void __iomem *base;
	unsigned long rate;
	u32 latch, status, mask;
	int ret;

	if (clock >= LYA_U2_CLOCKS)
		return -EINVAL;
	if (!on) {
		clk_disable_unprepare(p->clocks[clock]);
	} else {
		rate = clk_get_rate(p->clocks[clock]);
		if (!rate || ((clock == LYA_U2_REF || clock == LYA_U2_REF2) &&
			      rate != 19200000))
			return -ERANGE;
		ret = clk_prepare_enable(p->clocks[clock]);
		if (ret)
			return ret;
	}
	base = p->base[clock == LYA_U2_REF2 ? LYA_U2_SC : LYA_U2_CRG];
	latch = clock == LYA_U2_HCLK ? 0x008 : clock == LYA_U2_REF2 ? 0x1b8 : 0x048;
	status = latch + 4;
	mask = clock == LYA_U2_HCLK ? BIT(25) : clock == LYA_U2_REF2 ? BIT(18) :
	       clock == LYA_U2_ACLK ? BIT(1) : BIT(0);
	if (!!(readl(base + latch) & mask) != on ||
	    !!(readl(base + status) & mask) != on)
		p->clock_fault = true;
	/* Keep CCF reference accounting separate from hardware health. */
	return 0;
}

static int lya_usb2_health(void *ctx)
{
	struct lya_usb2_phy *p = ctx;
	int ret = lya_usb_clocks_health(p->clocks[LYA_U2_HCLK]);

	return ret ? ret : p->clock_fault ? -EUCLEAN : 0;
}

static int lya_usb2_supply(void *ctx, bool on)
{
	struct lya_usb2_phy *p = ctx;

	return on ? regulator_enable(p->supply) : regulator_disable(p->supply);
}

static int lya_usb2_voltage(void *ctx)
{
	struct lya_usb2_phy *p = ctx;
	int ret = regulator_is_enabled(p->supply);

	/* This diagnostic adopts the known enabled 3.2V LDO; no voltage writes. */
	if (ret <= 0)
		return ret < 0 ? ret : -ENODEV;
	return regulator_get_voltage(p->supply);
}

static void lya_usb2_delay(void *ctx, unsigned int usec)
{
	if (usec < 1000)
		udelay(usec);
	else
		usleep_range(usec, usec + 1000);
}

static void lya_usb2_stage(void *ctx, unsigned int stage)
{
	struct lya_usb2_phy *p = ctx;

	dev_info(p->dev, "LYA_USB2 stage=%u combo=reset experiment=cold-usb2\n", stage);
}

static const struct lya_u2_io lya_usb2_io = {
	.read = lya_usb2_read,
	.write = lya_usb2_write,
	.clock = lya_usb2_clock,
	.supply = lya_usb2_supply,
	.voltage = lya_usb2_voltage,
	.health = lya_usb2_health,
	.delay = lya_usb2_delay,
	.stage = lya_usb2_stage,
};

static int lya_usb2_init(struct phy *phy)
{
	struct lya_usb2_phy *p = phy_get_drvdata(phy);
	int ret = lya_u2_start(&p->state);

	if (ret)
		dev_err(p->dev, "LYA_USB2 init=%d cleanup=%d retained=%d\n",
			ret, p->state.cleanup_error, p->state.faulted);
	return ret;
}

/* PHY mutex held by the core or explicit source wrapper. A revoked source
 * can retain uncertain bias/resources, but must never touch USB_MISC after a
 * failed clock/reset check. A later exit must obey the same containment rule.
 */
static int lya_usb2_bc12_release(struct lya_usb2_phy *p)
{
	int ret;

	if (!p->bc12_held)
		return 0;
	if (!p->state.active || !p->state.leased)
		ret = -EHOSTDOWN;
	else
		ret = lya_usb2_health(p) ?: lya_u2_access(&p->state);
	if (!ret)
		ret = lya_bc12_cleanup(&p->state, p->bc12_saved_ctrl0);
	if (ret) {
		p->state.faulted = true;
		p->state.cleanup_error = ret;
		return ret;
	}
	p->bc12_held = false;
	return 0;
}

static int lya_usb2_exit(struct phy *phy)
{
	struct lya_usb2_phy *p = phy_get_drvdata(phy);
	int ret;

	ret = lya_usb2_bc12_release(p);
	if (ret)
		return ret;
	ret = lya_u2_stop(&p->state);

	if (ret)
		dev_err(p->dev, "LYA_USB2 containment=%d resources retained\n", ret);
	return ret;
}

static int lya_usb2_power_on(struct phy *phy)
{
	struct lya_usb2_phy *p = phy_get_drvdata(phy);

	return p->state.active && !p->state.faulted ? 0 : -EIO;
}

int lya_usb2_phy_check(struct phy *phy, bool active)
{
	struct lya_usb2_phy *p = phy_get_drvdata(phy);
	struct lya_u2_state *s = &p->state;
	int ret;

	mutex_lock(&phy->mutex);
	if (s->faulted) {
		ret = -EIO;
		goto out;
	}
	if (active ? (!s->active || !s->leased || !phy->init_count || !phy->power_count) :
		(s->active || s->leased || phy->init_count || phy->power_count)) {
		ret = -EBUSY;
		goto out;
	}
	ret = s->io->health(s->ctx);
	if (!ret)
		ret = active ? lya_u2_access(s) : lya_u2_cold(s);
out:
	mutex_unlock(&phy->mutex);
	return ret;
}
EXPORT_SYMBOL_GPL(lya_usb2_phy_check);

/* Sole caller is the glue before of_platform_populate(), never on resume or
 * a running gadget. Generic PHY mutex excludes concurrent PHY operations.
 */
int lya_usb2_phy_bc12_diagnostic(struct phy *phy, const struct lya_bc12_vbus *vbus,
				  enum lya_bc12_type *type)
{
	struct lya_usb2_phy *p = phy_get_drvdata(phy);
	int ret;

	mutex_lock(&phy->mutex);
	*type = LYA_BC12_UNKNOWN;
	if (phy->init_count != 1 || phy->power_count != 1)
		ret = -EBUSY;
	else
		ret = lya_usb2_health(p) ?: lya_bc12_detect(&p->state, vbus, type);
	mutex_unlock(&phy->mutex);
	return ret;
}
EXPORT_SYMBOL_GPL(lya_usb2_phy_bc12_diagnostic);

int lya_usb2_phy_bc12_begin(struct phy *phy, const struct lya_bc12_vbus *vbus,
			 enum lya_bc12_type *type)
{
	struct lya_usb2_phy *p = phy_get_drvdata(phy);
	int ret;

	mutex_lock(&phy->mutex);
	*type = LYA_BC12_UNKNOWN;
	if (phy->init_count != 1 || phy->power_count != 1 || p->bc12_held)
		ret = -EBUSY;
	else
		ret = lya_usb2_health(p) ?: lya_bc12_detect(&p->state, vbus, type);
	if (!ret && *type == LYA_BC12_DCP) {
		ret = lya_bc12_dcp_hold(&p->state, vbus, &p->bc12_saved_ctrl0);
		if (!ret)
			p->bc12_held = true;
	}
	if (ret)
		*type = LYA_BC12_UNKNOWN;
	mutex_unlock(&phy->mutex);
	return ret;
}
EXPORT_SYMBOL_GPL(lya_usb2_phy_bc12_begin);

int lya_usb2_phy_bc12_check(struct phy *phy, const struct lya_bc12_vbus *vbus,
			  struct lya_bc12_snapshot *snapshot)
{
	struct lya_usb2_phy *p = phy_get_drvdata(phy);
	int ret;

	mutex_lock(&phy->mutex);
	if (phy->init_count != 1 || phy->power_count != 1 || !p->bc12_held)
		ret = -EBUSY;
	else
		ret = lya_usb2_health(p) ?: lya_bc12_dcp_check(&p->state, vbus, snapshot);
	mutex_unlock(&phy->mutex);
	return ret;
}
EXPORT_SYMBOL_GPL(lya_usb2_phy_bc12_check);

int lya_usb2_phy_bc12_end(struct phy *phy)
{
	struct lya_usb2_phy *p = phy_get_drvdata(phy);
	int ret = 0;

	mutex_lock(&phy->mutex);
	if (p->bc12_held) {
		if (phy->init_count != 1 || phy->power_count != 1)
			ret = -EBUSY;
		else
			ret = lya_usb2_bc12_release(p);
	}
	mutex_unlock(&phy->mutex);
	return ret;
}
EXPORT_SYMBOL_GPL(lya_usb2_phy_bc12_end);


static int lya_usb2_set_mode(struct phy *phy, enum phy_mode mode, int submode)
{
	return mode == PHY_MODE_USB_DEVICE && !submode ? 0 : -EOPNOTSUPP;
}

static const struct phy_ops lya_usb2_ops = {
	.init = lya_usb2_init,
	.exit = lya_usb2_exit,
	.power_on = lya_usb2_power_on,
	.set_mode = lya_usb2_set_mode,
	.owner = THIS_MODULE,
};

static void __iomem *lya_usb2_map_shared(struct device *dev, const char *name,
				       resource_size_t expected)
{
	struct device_node *np;
	struct resource res;
	void __iomem *base;
	u32 width;
	int ret;

	np = of_parse_phandle(dev->of_node, name, 0);
	if (!np)
		return ERR_PTR(-EINVAL);
	ret = of_address_to_resource(np, 0, &res);
	if (!ret && (resource_type(&res) != IORESOURCE_MEM ||
		     res.start != expected || resource_size(&res) != 0x1000 ||
		     of_property_read_bool(np, "big-endian")))
		ret = -EINVAL;
	if (!ret && of_find_property(np, "reg-io-width", NULL) &&
	    (of_property_read_u32(np, "reg-io-width", &width) || width != 4))
		ret = -EINVAL;
	of_node_put(np);
	if (ret)
		return ERR_PTR(ret);
	/* Shared CRG/SCTRL: the CCF provider owns different fields. */
	base = devm_ioremap(dev, res.start, resource_size(&res));
	return base ? base : ERR_PTR(-ENOMEM);
}

static int lya_usb2_probe(struct platform_device *pdev)
{
	static const char * const names[] = {
		"hclk_usb3otg", "aclk_usb3otg", "clk_usb3phy_ref", "clk_usb2phy_ref",
	};
	struct device *dev = &pdev->dev;
	struct lya_usb2_phy *p;
	struct phy_provider *provider;
	struct resource *res;
	struct phy *phy;
	unsigned int i;
	u32 cells;

	if (!of_machine_is_compatible("huawei,lya") ||
	    !of_property_read_bool(dev->of_node, "hisilicon,experimental-cold-usb2"))
		return -ENODEV;
	if (of_property_read_u32(dev->of_node, "#phy-cells", &cells) || cells)
		return -EINVAL;
	p = devm_kzalloc(dev, sizeof(*p), GFP_KERNEL);
	if (!p)
		return -ENOMEM;
	p->dev = dev;
	p->state.io = &lya_usb2_io;
	p->state.ctx = p;
	if (of_property_read_u32(dev->of_node, "hisilicon,eye-diagram-param",
				 &p->state.eye) || p->state.eye != 0x00fdfee4)
		return dev_err_probe(dev, -EINVAL, "requires measured LYA device eye value\n");
	p->base[LYA_U2_CRG] = lya_usb2_map_shared(dev, "hisilicon,pericrg-syscon",
					       0xfff35000ULL);
	if (IS_ERR(p->base[LYA_U2_CRG]))
		return PTR_ERR(p->base[LYA_U2_CRG]);
	p->base[LYA_U2_SC] = lya_usb2_map_shared(dev, "hisilicon,sctrl-syscon",
					      0xfff0a000ULL);
	if (IS_ERR(p->base[LYA_U2_SC]))
		return PTR_ERR(p->base[LYA_U2_SC]);
	res = platform_get_resource(pdev, IORESOURCE_MEM, 0);
	if (!res || res->start != 0xff200000ULL || resource_size(res) != 0x1000 ||
	    of_property_read_bool(dev->of_node, "big-endian"))
		return -EINVAL;
	p->base[LYA_U2_MISC] = devm_ioremap_resource(dev, res);
	if (IS_ERR(p->base[LYA_U2_MISC]))
		return PTR_ERR(p->base[LYA_U2_MISC]);
	p->supply = devm_regulator_get(dev, "usb-phy");
	if (IS_ERR(p->supply))
		return dev_err_probe(dev, PTR_ERR(p->supply), "USB PHY LDO23 unavailable\n");
	for (i = 0; i < LYA_U2_CLOCKS; i++) {
		p->clocks[i] = devm_clk_get(dev, names[i]);
		if (IS_ERR(p->clocks[i]))
			return dev_err_probe(dev, PTR_ERR(p->clocks[i]), "clock %s unavailable\n",
					     names[i]);
	}
	phy = devm_phy_create(dev, NULL, &lya_usb2_ops);
	if (IS_ERR(phy))
		return PTR_ERR(phy);
	phy_set_drvdata(phy, p);
	provider = devm_of_phy_provider_register(dev, of_phy_simple_xlate);
	return PTR_ERR_OR_ZERO(provider);
}

static const struct of_device_id lya_usb2_match[] = {
	{ .compatible = "hisilicon,kirin980-usb2-phy" },
	{ }
};
MODULE_DEVICE_TABLE(of, lya_usb2_match);

static struct platform_driver lya_usb2_driver = {
	.probe = lya_usb2_probe,
	.driver = {
		.name = "lya-usb2-phy",
		.of_match_table = lya_usb2_match,
		.suppress_bind_attrs = true,
	},
};
module_platform_driver(lya_usb2_driver);
MODULE_DESCRIPTION("LYA experimental cold-handoff USB2 PHY/reset owner");
MODULE_LICENSE("GPL");
