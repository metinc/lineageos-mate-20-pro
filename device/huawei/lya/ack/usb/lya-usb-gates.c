// SPDX-License-Identifier: GPL-2.0-only
/* LYA shared parents, USB leaves and opt-in dedicated UFS subsystem branch. */
#include <linux/clk.h>
#include <linux/clk-provider.h>
#include <linux/delay.h>
#include <linux/io.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/of_address.h>
#include <linux/platform_device.h>
#include <linux/slab.h>

#include "lya-usb-gates.h"
#include "lya-usb-gates-core.h"
#include "lya-ufs-clock-core.h"
#include "lya-cfc-clock-core.h"
#include "lya-usb-voltage.h"
#include "lya-ppll2-core.h"

enum lya_gate_node {
	LYA_PLL0 = LYA_USB_CLK_COUNT,
	LYA_SYSBUS,
	LYA_AUTODIV_SYS,
	LYA_AUTODIV_EMMC,
	LYA_SYS_INI,
	LYA_SYS_DIV,
	LYA_USB2_MUX,
	LYA_UFS_SUBSYS,
	LYA_CFC_AT,
	LYA_PLL2,
	LYA_MODEM_IPF,
	LYA_MODEM_PSAM,
	LYA_MODEM_SOCP,
	LYA_GATE_NODES,
};

struct lya_usb_gates;

struct lya_clock {
	struct clk_hw hw;
	struct lya_usb_gates *g;
	struct clk_parent_data parents[2];
	struct clk *pin;
	struct lya_gate_lease lease;
	struct lya_gate_dependencies dependencies;
	unsigned int id;
	int descriptor;
};

struct lya_usb_gates {
	struct device *dev;
	void __iomem *base[3];
	struct clk *osc, *abb;
	struct lya_usb_voltage *voltage;
	struct lya_gate_io io;
	struct lya_clock clocks[LYA_GATE_NODES];
	struct clk_hw_onecell_data *outputs;
	bool transition_failed;
	struct lya_dsi0_clock_owner *dsi0;
	bool cfc_enabled;
	bool ppll2_enabled;
	bool ppll2_held;
	bool ppll2_failed;
	bool modem_enabled;
	void __iomem *pmctrl;
};

/* Single built-in fixed-DT device, no remove callback or sysfs unbind. */
static struct lya_usb_gates *lya_clock_provider;

static void lya_clock_outputs_init(struct lya_usb_gates *g, bool shared)
{
	unsigned int i;

	g->outputs->num = shared ? LYA_SHARED_CLK_COUNT : LYA_USB_CLK_COUNT;
	if (shared && g->cfc_enabled)
		g->outputs->num = LYA_SHARED_CFC_CLK_COUNT;
	if (shared && g->ppll2_enabled)
		g->outputs->num = LYA_SHARED_LDI_CLK_COUNT;
	if (shared && g->modem_enabled)
		g->outputs->num = LYA_SHARED_MODEM_CLK_COUNT;
	for (i = 0; i < LYA_USB_CLK_COUNT; i++)
		g->outputs->hws[i] = i == LYA_USB_CLK_TCXO && !g->abb ?
			ERR_PTR(-ENOENT) : &g->clocks[i].hw;
	if (shared) {
		/* Aliases, not new CCF nodes or a second physical PLL owner. */
		g->outputs->hws[LYA_SHARED_CLK_PPLL0] = &g->clocks[LYA_PLL0].hw;
		g->outputs->hws[LYA_SHARED_CLK_SYS_INI] = &g->clocks[LYA_SYS_INI].hw;
		g->outputs->hws[LYA_SHARED_CLK_UFS_SUBSYS] = &g->clocks[LYA_UFS_SUBSYS].hw;
		if (g->outputs->num >= LYA_SHARED_CFC_CLK_COUNT)
			g->outputs->hws[LYA_SHARED_CLK_CFC_AT] = g->cfc_enabled ?
				&g->clocks[LYA_CFC_AT].hw : ERR_PTR(-ENOENT);
		if (g->outputs->num >= LYA_SHARED_LDI_CLK_COUNT)
			g->outputs->hws[LYA_SHARED_CLK_PPLL2] = g->ppll2_enabled ?
				&g->clocks[LYA_PLL2].hw : ERR_PTR(-ENOENT);
		if (g->modem_enabled) {
			g->outputs->hws[LYA_SHARED_CLK_IPF] = &g->clocks[LYA_MODEM_IPF].hw;
			g->outputs->hws[LYA_SHARED_CLK_PSAM] = &g->clocks[LYA_MODEM_PSAM].hw;
			g->outputs->hws[LYA_SHARED_CLK_SOCP] = &g->clocks[LYA_MODEM_SOCP].hw;
		}
	}
}

static bool lya_modem_clock(unsigned int id)
{
	return id == LYA_MODEM_IPF || id == LYA_MODEM_PSAM || id == LYA_MODEM_SOCP;
}

int lya_usb_clocks_health(struct clk *known_output)
{
	struct lya_usb_gates *g = smp_load_acquire(&lya_clock_provider);
	struct clk_hw *hw;
	unsigned int i;

	if (IS_ERR_OR_NULL(known_output))
		return -EINVAL;
	if (!g)
		return -EPROBE_DEFER;
	hw = __clk_get_hw(known_output);
	for (i = 0; i < g->outputs->num; i++)
		if (hw == g->outputs->hws[i])
			return READ_ONCE(g->transition_failed) ? -EIO : 0;
	return -EINVAL;
}
EXPORT_SYMBOL_GPL(lya_usb_clocks_health);
struct clk *lya_dss_sysbus_clock_get(struct clk *known_output)
{
	struct lya_usb_gates *g = smp_load_acquire(&lya_clock_provider);
	int ret = lya_usb_clocks_health(known_output);
	if (ret) return ERR_PTR(ret);
	if (!g || g->outputs->num < LYA_SHARED_CLK_COUNT) return ERR_PTR(-EINVAL);
	return clk_hw_get_clk(&g->clocks[LYA_SYSBUS].hw, NULL);
}
EXPORT_SYMBOL_GPL(lya_dss_sysbus_clock_get);

int lya_ufs_subsystem_clock_health(struct clk *clock)
{
	struct lya_usb_gates *g = smp_load_acquire(&lya_clock_provider);

	if (IS_ERR_OR_NULL(clock))
		return -EINVAL;
	if (!g)
		return -EPROBE_DEFER;
	if (g->outputs->num < LYA_SHARED_CLK_COUNT ||
	    __clk_get_hw(clock) != g->outputs->hws[LYA_SHARED_CLK_UFS_SUBSYS])
		return -EINVAL;
	return READ_ONCE(g->transition_failed) ? -EIO : 0;
}
EXPORT_SYMBOL_GPL(lya_ufs_subsystem_clock_health);

int lya_cfc_clocks_health(struct clk *at, struct clk *apb)
{
	struct lya_usb_gates *g = smp_load_acquire(&lya_clock_provider);
	struct lya_clock *c;

	if (IS_ERR_OR_NULL(at) || IS_ERR_OR_NULL(apb))
		return -EINVAL;
	if (!g)
		return -EPROBE_DEFER;
	if (!g->cfc_enabled || g->outputs->num < LYA_SHARED_CFC_CLK_COUNT ||
	    __clk_get_hw(at) != g->outputs->hws[LYA_SHARED_CLK_CFC_AT] ||
	    __clk_get_hw(apb) != g->outputs->hws[LYA_SHARED_CLK_SYS_INI])
		return -EINVAL;
	c = &g->clocks[LYA_CFC_AT];
	if (READ_ONCE(g->transition_failed) || READ_ONCE(c->lease.poisoned) ||
	    !READ_ONCE(c->lease.pin_held) || !READ_ONCE(c->lease.voltage_held))
		return -EIO;
	if (!lya_cfc_clock_config_valid(&g->io))
		return -ERANGE;
	return lya_cfc_voltage_health(g->voltage);
}
EXPORT_SYMBOL_GPL(lya_cfc_clocks_health);

static u32 lya_ppll2_read_crg(void *context, unsigned int offset)
{
	struct lya_usb_gates *g = context;
	return readl(g->base[LYA_GATE_CRG] + offset);
}

static u32 lya_ppll2_read_pmctrl(void *context, unsigned int offset)
{
	struct lya_usb_gates *g = context;
	return readl(g->pmctrl + offset);
}

static void lya_ppll2_write_crg(void *context, unsigned int offset, u32 value)
{
	struct lya_usb_gates *g = context;
	writel(value, g->base[LYA_GATE_CRG] + offset);
}

static bool lya_ppll2_snapshot_valid(struct lya_usb_gates *g)
{
	const struct lya_ppll2_io io = {
		.context = g, .read_crg = lya_ppll2_read_crg,
		.read_pmctrl = lya_ppll2_read_pmctrl,
	};
	return g->ppll2_enabled && g->pmctrl && lya_ppll2_valid(&io);
}

int lya_ldi_ppll2_health(struct clk *clock)
{
	struct lya_usb_gates *g = smp_load_acquire(&lya_clock_provider);

	if (IS_ERR_OR_NULL(clock))
		return -EINVAL;
	if (!g)
		return -EPROBE_DEFER;
	if (!g->ppll2_enabled || __clk_get_hw(clock) != &g->clocks[LYA_PLL2].hw)
		return -EINVAL;
	return READ_ONCE(g->ppll2_held) && !READ_ONCE(g->ppll2_failed) &&
		lya_ppll2_snapshot_valid(g) ? 0 : -EIO;
}
EXPORT_SYMBOL_GPL(lya_ldi_ppll2_health);

static u32 lya_clock_read(void *context, enum lya_gate_block block, unsigned int offset)
{
	struct lya_usb_gates *g = context;

	return readl(g->base[block] + offset);
}

static void lya_clock_write(void *context, enum lya_gate_block block,
			    unsigned int offset, u32 value)
{
	struct lya_usb_gates *g = context;

	writel(value, g->base[block] + offset);
}

static void lya_clock_delay(void *context)
{
	udelay(1);
}

static u64 lya_clock_pll_rate(struct lya_usb_gates *g, u32 *c0, u32 *c1, u32 *st)
{
	u32 second0, second1, secondst;
	unsigned int i;

	/* Read twice to reject a configuration changing while it is sampled. */
	for (i = 0; i < 3; i++) {
		*c0 = readl(g->base[LYA_GATE_SC] + 0x100);
		*c1 = readl(g->base[LYA_GATE_SC] + 0x104);
		*st = readl(g->base[LYA_GATE_SC] + 0x10c);
		second0 = readl(g->base[LYA_GATE_SC] + 0x100);
		second1 = readl(g->base[LYA_GATE_SC] + 0x104);
		secondst = readl(g->base[LYA_GATE_SC] + 0x10c);
		if (!((*c0 ^ second0) & 0x03ffffff) &&
		    !((*c1 ^ second1) & 0x05ffffff) && !((*st ^ secondst) & 15))
			return lya_gates_pll_rate(*c0, *c1, *st, clk_get_rate(g->osc));
	}
	return 0;
}

static int lya_clock_root_valid(struct lya_usb_gates *g)
{
	u32 c0, c1, st;
	u64 rate = lya_clock_pll_rate(g, &c0, &c1, &st);

	/* Only the observed PPLL0 sysbus branch is supported, never reselected. */
	if (!(readl(g->base[LYA_GATE_CRG] + 0x0ac) & 1) ||
	    rate < 1659000000 || rate > 1661000000)
		return -ERANGE;
	return 0;
}

static u8 lya_clock_parent(struct clk_hw *hw)
{
	struct lya_clock *c = container_of(hw, struct lya_clock, hw);

	return !!(readl(c->g->base[LYA_GATE_SC] + 0x264) & (1U << 14));
}

static unsigned long lya_clock_rate(struct clk_hw *hw, unsigned long parent_rate)
{
	struct lya_clock *c = container_of(hw, struct lya_clock, hw);
	u32 c0, c1, st;

	switch (c->id) {
	case LYA_PLL0:
		return lya_clock_pll_rate(c->g, &c0, &c1, &st);
	case LYA_PLL2:
		return lya_ppll2_snapshot_valid(c->g) ? 1920000000UL : 0;
	case LYA_SYSBUS:
		return readl(c->g->base[LYA_GATE_CRG] + 0x0ac) & 1 ? parent_rate / 7 : 0;
	case LYA_SYS_INI:
	case LYA_SYS_DIV:
		return parent_rate / 2;
	case LYA_UFS_SUBSYS:
		return lya_ufs_clock_config_valid(&c->g->io) ? parent_rate / 8 : 0;
	case LYA_CFC_AT:
		return lya_cfc_clock_config_valid(&c->g->io) ? parent_rate / 2 : 0;
	default:
		return parent_rate;
	}
}

static int lya_clock_prepare(struct clk_hw *hw)
{
	struct lya_clock *c = container_of(hw, struct lya_clock, hw);
	struct lya_usb_gates *g = c->g;
	int ret;

	if (c->lease.poisoned)
		return -EIO;
	if (c->id == LYA_PLL2) {
		const struct lya_ppll2_io io = {
			.context = g, .read_crg = lya_ppll2_read_crg,
			.read_pmctrl = lya_ppll2_read_pmctrl, .write_crg = lya_ppll2_write_crg,
		};

		if (READ_ONCE(g->ppll2_failed) || !g->ppll2_enabled || !g->pmctrl)
			return -EIO;
		if (!lya_ppll2_reaffirm(&io)) {
			WRITE_ONCE(g->ppll2_failed, true);
			return -EIO;
		}
		WRITE_ONCE(g->ppll2_held, true);
		return 0;
	}
	if (c->id == LYA_PLL0 || c->id == LYA_SYSBUS || c->id == LYA_USB_CLK_HCLK ||
	    c->id == LYA_USB_CLK_ACLK || c->id == LYA_AUTODIV_SYS ||
	    c->id == LYA_AUTODIV_EMMC || c->id == LYA_UFS_SUBSYS || c->id == LYA_CFC_AT ||
	    lya_modem_clock(c->id)) {
		ret = lya_clock_root_valid(g);
		if (ret)
			return ret;
	}
	if (c->id == LYA_USB2_MUX &&
	    clk_hw_get_parent(hw) != clk_hw_get_parent_by_index(hw, lya_clock_parent(hw)))
		return -EAGAIN;
	if (c->id == LYA_CFC_AT) {
		ret = lya_cfc_clock_prepare(&g->io, &c->dependencies, &c->lease);
		if (ret && c->lease.poisoned)
			WRITE_ONCE(g->transition_failed, true);
		return ret;
	}
	if (c->id == LYA_UFS_SUBSYS) {
		ret = lya_ufs_clock_prepare(&g->io, &c->dependencies, &c->lease);
		if (ret && c->lease.poisoned)
			WRITE_ONCE(g->transition_failed, true);
		return ret;
	}
	if (c->descriptor < 0)
		return 0;
	ret = lya_gate_prepare(&g->io, &lya_gate_descs[c->descriptor],
			       &c->dependencies, &c->lease, c->id == LYA_AUTODIV_SYS);
	/* A failed voltage request may itself retain an uncertain firmware vote. */
	if (ret && !lya_modem_clock(c->id))
		WRITE_ONCE(g->transition_failed, true);
	if (ret && (c->lease.gate.held || c->lease.poisoned))
		dev_err(g->dev, "clock%u enable failed:%d; retained resources parent=%u voltage=%u\n",
			c->id, ret, c->lease.pin_held, c->lease.voltage_held);
	return ret;
}

static void lya_clock_unprepare(struct clk_hw *hw)
{
	struct lya_clock *c = container_of(hw, struct lya_clock, hw);
	int ret;

	if (c->id == LYA_PLL2) {
		/* Never disable inherited firmware or other clients' PLL votes. */
		WRITE_ONCE(c->g->ppll2_held, false);
		return;
	}

	if (c->id == LYA_CFC_AT) {
		ret = lya_cfc_clock_unprepare(&c->dependencies, &c->lease);
		if (ret)
			WRITE_ONCE(c->g->transition_failed, true);
		return;
	}
	if (c->id == LYA_UFS_SUBSYS) {
		ret = lya_ufs_clock_unprepare(&c->g->io, &c->dependencies, &c->lease);
		if (ret)
			WRITE_ONCE(c->g->transition_failed, true);
		return;
	}
	if (c->descriptor < 0)
		return;
	ret = lya_gate_unprepare(&c->g->io, &lya_gate_descs[c->descriptor],
			         &c->dependencies, &c->lease);
	if (ret) {
		if (!lya_modem_clock(c->id))
			WRITE_ONCE(c->g->transition_failed, true);
		dev_err(c->g->dev, "clock%u release failed:%d; retained resources parent=%u voltage=%u\n",
			c->id, ret, c->lease.pin_held, c->lease.voltage_held);
	}
}

static const struct clk_ops lya_clock_ops = {
	.prepare = lya_clock_prepare,
	.unprepare = lya_clock_unprepare,
	.recalc_rate = lya_clock_rate,
};

static const struct clk_ops lya_mux_ops = {
	.prepare = lya_clock_prepare,
	.recalc_rate = lya_clock_rate,
	.get_parent = lya_clock_parent,
};

/* Called under CCF's recursive prepare lock; no enable callback takes it. */
static int lya_clock_parent_get(void *context)
{
	struct lya_clock *c = context;

	return clk_prepare_enable(c->pin);
}

static void lya_clock_parent_put(void *context)
{
	struct lya_clock *c = context;

	clk_disable_unprepare(c->pin);
}

static int lya_clock_voltage_get(void *context)
{
	struct lya_clock *c = context;

	return c->id == LYA_CFC_AT ? lya_cfc_voltage_enable(c->g->voltage) :
		lya_usb_voltage_enable(c->g->voltage);
}

static int lya_clock_voltage_put(void *context)
{
	struct lya_clock *c = context;

	return c->id == LYA_CFC_AT ? lya_cfc_voltage_disable(c->g->voltage) :
		lya_usb_voltage_disable(c->g->voltage);
}

static void lya_clock_put(void *data)
{
	clk_put(data);
}

static int lya_clock_add(struct lya_usb_gates *g, unsigned int id, const char *name,
			 int parent_id, const char *input, int descriptor)
{
	struct lya_clock *c = &g->clocks[id];
	struct clk_init_data init = {
		.name = name,
		.ops = id == LYA_USB2_MUX ? &lya_mux_ops : &lya_clock_ops,
		.flags = CLK_GET_RATE_NOCACHE | CLK_IGNORE_UNUSED | CLK_SET_RATE_NO_REPARENT,
		.num_parents = id == LYA_USB2_MUX ? 2 : 1,
		.parent_data = c->parents,
	};
	struct clk_hw *parent_hw;
	int ret;

	c->id = id;
	c->g = g;
	c->descriptor = descriptor;
	c->dependencies = (struct lya_gate_dependencies) {
		.context = c, .parent_get = lya_clock_parent_get, .parent_put = lya_clock_parent_put,
		.voltage_get = lya_clock_voltage_get, .voltage_put = lya_clock_voltage_put,
	};
	if (input)
		c->parents[0].fw_name = input;
	else
		c->parents[0].hw = &g->clocks[parent_id].hw;
	if (id == LYA_USB2_MUX)
		c->parents[1].hw = &g->clocks[LYA_SYS_INI].hw;
	c->hw.init = &init;
	ret = devm_clk_hw_register(g->dev, &c->hw);
	if (ret)
		return ret;
	parent_hw = clk_hw_get_parent(&c->hw);
	if (!parent_hw)
		return -EPROBE_DEFER;
	if (descriptor < 0 && id != LYA_UFS_SUBSYS && id != LYA_CFC_AT)
		return 0;
	c->pin = clk_hw_get_clk(parent_hw, NULL);
	if (IS_ERR(c->pin))
		return PTR_ERR(c->pin);
	return devm_add_action_or_reset(g->dev, lya_clock_put, c->pin);
}

static void __iomem *lya_clock_map(struct device *dev, const char *property, u64 address)
{
	struct device_node *np = of_parse_phandle(dev->of_node, property, 0);
	struct resource resource;
	int ret;

	if (!np)
		return ERR_PTR(-EINVAL);
	ret = of_address_to_resource(np, 0, &resource);
	if (!ret && (resource.start != address || resource_size(&resource) != 0x1000 ||
		     resource_type(&resource) != IORESOURCE_MEM ||
		     of_property_read_bool(np, "big-endian")))
		ret = -EINVAL;
	of_node_put(np);
	if (ret)
		return ERR_PTR(ret);
	/* Shared windows: never invoke syscon clock/reset side effects. */
	return devm_ioremap(dev, resource.start, resource_size(&resource));
}

#include "lya-dsi0-clocks-owner.inc"

static int lya_clocks_probe(struct platform_device *pdev)
{
	static const char * const properties[] = {
		"hisilicon,pericrg-syscon", "hisilicon,sctrl-syscon", "hisilicon,pctrl-syscon"
	};
	static const u64 addresses[] = { 0xfff35000, 0xfff0a000, 0xe8a09000 };
	struct device *dev = &pdev->dev;
	struct lya_usb_gates *g;
	u32 c0, c1, st;
	u64 rate;
	int ret, i;

	if (!of_machine_is_compatible("huawei,lya"))
		return -ENODEV;
	if (smp_load_acquire(&lya_clock_provider))
		return -EBUSY;
	g = devm_kzalloc(dev, sizeof(*g), GFP_KERNEL);
	if (!g)
		return -ENOMEM;
	g->dev = dev;
	for (i = 0; i < 3; i++) {
		g->base[i] = lya_clock_map(dev, properties[i], addresses[i]);
		if (IS_ERR_OR_NULL(g->base[i]))
			return dev_err_probe(dev, g->base[i] ? PTR_ERR(g->base[i]) : -ENOMEM,
					     "invalid USB clock window%u\n", i);
	}
	g->osc = devm_clk_get(dev, "osc");
	if (IS_ERR(g->osc))
		return dev_err_probe(dev, PTR_ERR(g->osc), "missing real oscillator\n");
	if (clk_get_rate(g->osc) != 38400000)
		return dev_err_probe(dev, -EINVAL, "oscillator must be 38.4MHz\n");
	g->abb = devm_clk_get_optional(dev, "abb");
	if (IS_ERR(g->abb))
		return dev_err_probe(dev, PTR_ERR(g->abb), "ABB source not ready\n");
	if (g->abb && clk_get_rate(g->abb) != 38400000)
		return -EINVAL;
	g->voltage = devm_lya_usb_voltage_get(dev);
	if (IS_ERR(g->voltage))
		return dev_err_probe(dev, PTR_ERR(g->voltage), "USB voltage supplier not ready\n");
	g->io = (struct lya_gate_io) {
		.context = g, .read = lya_clock_read, .write = lya_clock_write, .delay = lya_clock_delay,
	};
	rate = lya_clock_pll_rate(g, &c0, &c1, &st);
	dev_info(dev, "PPLL0 ctrl0=%08x ctrl1=%08x status=%08x derived=%lluHz sysbus=%08x\n",
		 c0, c1, st, rate, readl(g->base[LYA_GATE_CRG] + 0x0ac));
	ret = lya_clock_root_valid(g);
	if (ret)
		return dev_err_probe(dev, ret, "unsupported or unstable PPLL0/sysbus state\n");
	g->cfc_enabled = of_property_read_bool(dev->of_node, "hisilicon,enable-cfc-clock");
	g->ppll2_enabled = of_property_read_bool(dev->of_node, "hisilicon,enable-ldi-ppll2");
	g->modem_enabled = of_property_read_bool(dev->of_node, "hisilicon,enable-modem-clocks");
	if (g->cfc_enabled && !of_device_is_compatible(dev->of_node, "hisilicon,kirin980-usb-ufs-clocks"))
		return dev_err_probe(dev, -EINVAL, "CFC requires the shared clock provider\n");
	if (g->modem_enabled && !of_device_is_compatible(dev->of_node, "hisilicon,kirin980-usb-ufs-clocks"))
		return dev_err_probe(dev, -EINVAL, "modem requires the shared clock provider\n");
	if (g->ppll2_enabled) {
		if (!of_device_is_compatible(dev->of_node, "hisilicon,kirin980-usb-ufs-clocks"))
			return -EINVAL;
		g->pmctrl = lya_clock_map(dev, "hisilicon,ldi-pmctrl-syscon", 0xfff31000);
		if (IS_ERR(g->pmctrl))
			return PTR_ERR(g->pmctrl);
	}
	g->outputs = devm_kzalloc(dev, struct_size(g->outputs, hws, LYA_SHARED_MODEM_CLK_COUNT), GFP_KERNEL);
	if (!g->outputs)
		return -ENOMEM;
	/* Register real parents before consumers; no prepare or register write. */
#define ADD(id, name, parent, input, desc) do { \
	ret = lya_clock_add(g, id, name, parent, input, desc); \
	if (ret) return dev_err_probe(dev, ret, "cannot register " name "\n"); \
} while (0)
	ADD(LYA_PLL0, "lya_usb_ppll0", 0, "osc", -1);
	ADD(LYA_SYSBUS, "lya_usb_sysbus", LYA_PLL0, NULL, -1);
	ADD(LYA_AUTODIV_SYS, "lya_usb_autodiv_sysbus", LYA_SYSBUS, NULL, 5);
	ADD(LYA_AUTODIV_EMMC, "lya_usb_autodiv_emmc", LYA_AUTODIV_SYS, NULL, 6);
	ADD(LYA_SYS_INI, "lya_usb_sys_ini", 0, "osc", -1);
	ADD(LYA_SYS_DIV, "lya_usb_sys_div", 0, "osc", -1);
	ADD(LYA_USB2_MUX, "lya_usb2_ref_mux", LYA_SYS_DIV, NULL, -1);
	ADD(LYA_USB_CLK_HCLK, "lya_usb_hclk", LYA_SYSBUS, NULL, 0);
	if (g->abb)
		ADD(LYA_USB_CLK_TCXO, "lya_usb_tcxo", 0, "abb", 1);
	ADD(LYA_USB_CLK_ACLK, "lya_usb_aclk", LYA_AUTODIV_EMMC, NULL, 2);
	ADD(LYA_USB_CLK_REF, "lya_usb_ref", LYA_SYS_INI, NULL, 3);
	ADD(LYA_USB_CLK_USB2REF, "lya_usb2_ref", LYA_USB2_MUX, NULL, 4);
	if (of_device_is_compatible(dev->of_node, "hisilicon,kirin980-usb-ufs-clocks"))
		ADD(LYA_UFS_SUBSYS, "lya_ufs_subsys", LYA_PLL0, NULL, -1);
	if (g->cfc_enabled)
		ADD(LYA_CFC_AT, "lya_cfc_at", LYA_AUTODIV_SYS, NULL, -1);
	if (g->ppll2_enabled)
		ADD(LYA_PLL2, "lya_ldi_ppll2", 0, "osc", -1);
	if (g->modem_enabled) {
		ADD(LYA_MODEM_IPF, "lya_modem_ipf", LYA_SYSBUS, NULL, LYA_GATE_DESC_IPF);
		ADD(LYA_MODEM_PSAM, "lya_modem_psam", LYA_SYSBUS, NULL, LYA_GATE_DESC_PSAM);
		ADD(LYA_MODEM_SOCP, "lya_modem_socp", LYA_SYSBUS, NULL, LYA_GATE_DESC_SOCP);
	}
#undef ADD
	if (of_property_read_bool(dev->of_node, "hisilicon,enable-dsi0-resources")) {
		if (!of_device_is_compatible(dev->of_node, "hisilicon,kirin980-usb-ufs-clocks"))
			return -EINVAL;
		ret = lya_dsi0_clocks_register(g);
		if (ret) return ret;
	}
	lya_clock_outputs_init(g, of_device_is_compatible(dev->of_node,
					"hisilicon,kirin980-usb-ufs-clocks"));
	dev_info(dev, "USB clock graph ready; no gate, mux, PLL or voltage changed at probe\n");
	ret = devm_of_clk_add_hw_provider(dev, of_clk_hw_onecell_get, g->outputs);
	if (!ret)
		smp_store_release(&lya_clock_provider, g);
	return ret;
}

static const struct of_device_id lya_clocks_match[] = {
	{ .compatible = "hisilicon,kirin980-usb-ufs-clocks" },
	{ .compatible = "hisilicon,kirin980-usb-clocks" },
	{ }
};
MODULE_DEVICE_TABLE(of, lya_clocks_match);

static struct platform_driver lya_clocks_driver = {
	.probe = lya_clocks_probe,
	.driver = {
		.name = "kirin980-usb-clocks", .of_match_table = lya_clocks_match,
		.suppress_bind_attrs = true,
	},
};
builtin_platform_driver(lya_clocks_driver);

MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("LYA checked USB clocks with real shared parents");
