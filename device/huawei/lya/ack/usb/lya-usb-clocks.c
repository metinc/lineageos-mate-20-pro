// SPDX-License-Identifier: GPL-2.0-only
/*
 * Read-only Kirin980 USB handoff audit. This is NOT a clock/PHY provider.
 *
 * Register contract: the measured LYA firmware DT, Huawei dwc3-mar.c,
 * hisi_usb3_31phy.c and the Kirin980 SCTRL/CRGPERIPH/PCTRL headers.
 * In particular, SIDDQ and VREGBYPASS live in SCTRL, not USB_MISC.
 *
 * Do not use syscon_node_to_regmap() here: creating an ACK syscon regmap
 * may attach a clock and deassert a reset. Map only the verified windows,
 * never acquire clocks, regulators, resets or a generic PHY, and perform
 * only the fixed reads below. Device-managed mappings unwind on errors.
 *
 * Integration: CONFIG_HUAWEI_LYA_USB_STATE_AUDIT, depends on OF && HAS_IOMEM.
 * The corresponding DT must leave DWC3 and all active USB/DP drivers off.
 */

#include <linux/bitops.h>
#include <linux/err.h>
#include <linux/io.h>
#include <linux/ioport.h>
#include <linux/kernel.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/of_address.h>
#include <linux/platform_device.h>

#define LYA_AUDIT_PREFIX		"LYA_USB_STATE "
#define LYA_AUDIT_WINDOW_SIZE	0x1000

#define LYA_CRG_BASE		0xfff35000ULL
#define LYA_SCTRL_BASE		0xfff0a000ULL
#define LYA_PCTRL_BASE		0xe8a09000ULL
#define LYA_USB_MISC_BASE		0xff200000ULL

#define LYA_CRG_PERSTAT0		0x00c
#define LYA_CRG_PERSTAT4		0x04c
#define LYA_CRG_PERRSTSTAT4	0x098
#define LYA_USB_HCLK		BIT(25)
#define LYA_USB_ACLK_REF		(BIT(1) | BIT(0))
#define LYA_USB_MISC_RESETS	(BIT(7) | BIT(6))

struct lya_usb_audit_reg {
	u16 offset;
};

struct lya_usb_audit_access {
	u32 perstat0;
	u32 perstat4;
	u32 perrststat4;
};

/* No enable/disable, reset request, interrupt status or data-port reads. */
static const struct lya_usb_audit_reg lya_crg_regs[] = {
	{ 0x008 }, /* PERCLKEN0: latched enables */
	{ 0x00c }, /* PERSTAT0: clock status, USB misc HCLK bit25 */
	{ 0x048 }, /* PERCLKEN4: USB reference/ACLK enables bits0/1 */
	{ 0x04c }, /* PERSTAT4: USB reference/ACLK status bits0/1 */
	{ 0x098 }, /* PERRSTSTAT4: misc/32k resets bits7/6 */
	{ 0x0ac }, /* CLKDIV1: system bus parent select bit0 */
	{ 0x14c }, /* ISOSTAT: USB reference isolation bit25 */
	{ 0x404 }, /* PERI_AUTODIV_ACPU: shared sysbus/emmc0 gates bits5/1 */
};

static const struct lya_usb_audit_reg lya_sctrl_regs[] = {
	{ 0x008 }, /* SCDEEPSLEEPED: USB_INIT_CLK_SEL bit20 */
	{ 0x1b8 }, /* SCPERCLKEN4: USB2 reference enable bit18 */
	{ 0x1bc }, /* SCPERSTAT4: USB2 reference status bit18 */
	{ 0x264 }, /* SCCLKDIV5: USB2 reference mux bit14 */
	{ 0x43c }, /* SCBAKDATA12: shared ABB AP/LPM3 ownership bits0/1 */
	{ 0x600 }, /* USB20PHY_MISC_CTRL0: UTMI clock and VBUS overrides */
	{ 0x604 }, /* USB20PHY_MISC_CTRL1: board eye-diagram parameter */
	{ 0x608 }, /* USB20PHY_MISC_CTRL2: SIDDQ bit0 */
	{ 0x60c }, /* USB20PHY_MISC_CTRL3: VREGBYPASS bit12 */
	{ 0x618 }, /* USB20PHY_MISC_CTRL6: PHY reset bit0/owner bit5 */
};

static const struct lya_usb_audit_reg lya_pctrl_regs[] = {
	{ 0x010 }, /* PERI_CTRL3: USB TCXO gate bit1 */
	{ 0x064 }, /* PERI_CTRL24: combo reference mux bit25 */
};

static const struct lya_usb_audit_reg lya_misc_regs[] = {
	{ 0x000 }, /* VBUS validity override */
	{ 0x004 }, /* USB3 port disable */
	{ 0x050 }, /* Combo PHY test powerdown */
	{ 0x054 }, /* PHY power-stable/control; no CR transaction issued */
	{ 0x05c }, /* SSC control */
	{ 0x07c }, /* Port/PIPE configuration */
	{ 0x0a0 }, /* Controller/combo reset release bits8/1 */
	{ 0x200 }, /* TCA clock control */
	{ 0x210 }, /* TCA global configuration */
	{ 0x214 }, /* TCA TCPC mux state; no interrupt acknowledgement */
	{ 0x240 }, /* TCA VBUS overrides */
};

static void __iomem *lya_usb_audit_map(struct device *dev, const char *property,
				     resource_size_t expected, bool optional)
{
	struct device_node *np;
	struct resource res;
	void __iomem *base;
	u32 width;
	int ret;

	if (!of_find_property(dev->of_node, property, NULL))
		return optional ? NULL : ERR_PTR(-EINVAL);

	np = of_parse_phandle(dev->of_node, property, 0);
	if (!np)
		return ERR_PTR(-EINVAL);

	ret = of_address_to_resource(np, 0, &res);
	if (ret)
		goto put_node;
	if (resource_type(&res) != IORESOURCE_MEM || res.start != expected ||
	    resource_size(&res) != LYA_AUDIT_WINDOW_SIZE ||
	    of_property_read_bool(np, "big-endian")) {
		ret = -EINVAL;
		goto put_node;
	}
	if (of_find_property(np, "reg-io-width", NULL) &&
	    (of_property_read_u32(np, "reg-io-width", &width) || width != 4)) {
		ret = -EINVAL;
		goto put_node;
	}
	of_node_put(np);

	/* Shared syscon window: map for reads without claiming exclusive use. */
	base = devm_ioremap(dev, res.start, resource_size(&res));
	return base ? base : ERR_PTR(-ENOMEM);

put_node:
	of_node_put(np);
	return ERR_PTR(ret);
}

static void lya_usb_audit_dump(struct device *dev, const char *name,
			       void __iomem *base,
			       const struct lya_usb_audit_reg *regs, size_t count)
{
	size_t i;

	for (i = 0; i < count; i++)
		dev_info(dev, LYA_AUDIT_PREFIX "%s+%03x=%08x\n", name,
			 regs[i].offset, readl(base + regs[i].offset));
}

static bool lya_usb_audit_misc_accessible(void __iomem *crg,
					struct lya_usb_audit_access *state)
{
	state->perstat0 = readl(crg + LYA_CRG_PERSTAT0);
	state->perstat4 = readl(crg + LYA_CRG_PERSTAT4);
	state->perrststat4 = readl(crg + LYA_CRG_PERRSTSTAT4);

	/* Same clock/reset checks as mar's guarded controller accesses. */
	return (state->perstat0 & LYA_USB_HCLK) &&
	       (state->perstat4 & LYA_USB_ACLK_REF) == LYA_USB_ACLK_REF &&
	       !(state->perrststat4 & LYA_USB_MISC_RESETS);
}

static int lya_usb_state_audit_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct lya_usb_audit_access state;
	void __iomem *crg, *sctrl, *pctrl, *misc;
	u32 deep, usb2mux, abb, siddq, bypass, phy, tcxo, combo;
	size_t i;

	if (!of_machine_is_compatible("huawei,lya"))
		return -ENODEV;

	crg = lya_usb_audit_map(dev, "hisilicon,pericrg-syscon",
			      LYA_CRG_BASE, false);
	if (IS_ERR(crg))
		return dev_err_probe(dev, PTR_ERR(crg), "invalid audit CRG window\n");
	sctrl = lya_usb_audit_map(dev, "hisilicon,sctrl-syscon",
				LYA_SCTRL_BASE, false);
	if (IS_ERR(sctrl))
		return dev_err_probe(dev, PTR_ERR(sctrl), "invalid audit SCTRL window\n");
	pctrl = lya_usb_audit_map(dev, "hisilicon,pctrl-syscon",
				LYA_PCTRL_BASE, false);
	if (IS_ERR(pctrl))
		return dev_err_probe(dev, PTR_ERR(pctrl), "invalid audit PCTRL window\n");
	misc = lya_usb_audit_map(dev, "hisilicon,usb-misc-syscon",
			       LYA_USB_MISC_BASE, true);
	if (IS_ERR(misc))
		return dev_err_probe(dev, PTR_ERR(misc), "invalid audit USB misc window\n");

	dev_info(dev, LYA_AUDIT_PREFIX "v1 read-only; no USB enable\n");
	lya_usb_audit_dump(dev, "CRG", crg, lya_crg_regs, ARRAY_SIZE(lya_crg_regs));
	lya_usb_audit_dump(dev, "SC", sctrl, lya_sctrl_regs, ARRAY_SIZE(lya_sctrl_regs));
	lya_usb_audit_dump(dev, "PC", pctrl, lya_pctrl_regs, ARRAY_SIZE(lya_pctrl_regs));

	deep = readl(sctrl + 0x008);
	usb2mux = readl(sctrl + 0x264);
	abb = readl(sctrl + 0x43c);
	siddq = readl(sctrl + 0x608);
	bypass = readl(sctrl + 0x60c);
	phy = readl(sctrl + 0x618);
	tcxo = readl(pctrl + 0x010);
	combo = readl(pctrl + 0x064);
	dev_info(dev, LYA_AUDIT_PREFIX "boot_ref=%s combo_mux=%u\n",
		 deep & BIT(20) ? "PAD" : "ABB", !!(combo & BIT(25)));
	dev_info(dev, LYA_AUDIT_PREFIX "usb2_mux=%u tcxo_gate=%u\n",
		 !!(usb2mux & BIT(14)), !!(tcxo & BIT(1)));
	dev_info(dev, LYA_AUDIT_PREFIX "ABB_votes AP=%u LPM3=%u\n",
		 !!(abb & BIT(0)), !!(abb & BIT(1)));
	dev_info(dev, LYA_AUDIT_PREFIX "SIDDQ=%u VREGBYPASS=%u\n",
		 !!(siddq & BIT(0)), !!(bypass & BIT(12)));
	dev_info(dev, LYA_AUDIT_PREFIX "USB2_resetn=%u ASP_owner=%u\n",
		 !!(phy & BIT(0)), !!(phy & BIT(5)));
	dev_info(dev, LYA_AUDIT_PREFIX "PMIC gate/DVFS voltage not sampled\n");

	if (!misc) {
		dev_info(dev, LYA_AUDIT_PREFIX "MISC skipped: no phandle\n");
		return 0;
	}
	for (i = 0; i < ARRAY_SIZE(lya_misc_regs); i++) {
		/* Recheck just before every access: no ownership is acquired. */
		if (!lya_usb_audit_misc_accessible(crg, &state)) {
			dev_info(dev, LYA_AUDIT_PREFIX "MISC skipped at %03x\n",
				 lya_misc_regs[i].offset);
			dev_info(dev, LYA_AUDIT_PREFIX "guard %08x/%08x/%08x\n",
				 state.perstat0, state.perstat4, state.perrststat4);
			return 0;
		}
		dev_info(dev, LYA_AUDIT_PREFIX "MISC+%03x=%08x\n",
			 lya_misc_regs[i].offset, readl(misc + lya_misc_regs[i].offset));
	}
	dev_info(dev, LYA_AUDIT_PREFIX "done; samples are not atomic\n");
	return 0;
}

static const struct of_device_id lya_usb_state_audit_match[] = {
	{ .compatible = "hisilicon,kirin980-usb-state-audit" },
	{ }
};
MODULE_DEVICE_TABLE(of, lya_usb_state_audit_match);

static struct platform_driver lya_usb_state_audit_driver = {
	.probe = lya_usb_state_audit_probe,
	.driver = {
		.name = "kirin980-usb-state-audit",
		.of_match_table = lya_usb_state_audit_match,
	},
};
module_platform_driver(lya_usb_state_audit_driver);

MODULE_DESCRIPTION("Read-only Kirin980 USB clock/reset/PHY handoff audit");
MODULE_LICENSE("GPL");
