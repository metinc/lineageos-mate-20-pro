/* SPDX-License-Identifier: GPL-2.0-only */
/* Private composite CCF clock: live 320m mux, always-on gates, /5, PTP
 * divider and PCTRL leaf. Adopt once and retain for the built-in client.
 * Never reselect a shared mux, change its divider or turn these gates off.
 */
struct lya_dsi0_pctrl {
	struct clk_hw hw;
	struct clk_parent_data parent;
	struct clk *clock, *pin;
	struct lya_dsi0_clock_owner *dsi;
	unsigned int mux, div;
	bool parent_pinned, held, faulted;
};
static int lya_dsi0_pctrl_valid(struct lya_dsi0_pctrl *p)
{
	struct lya_usb_gates *g = p->dsi->g;
	void __iomem *crg = g->base[LYA_GATE_CRG];
	if (p->faulted || !p->dsi->client) return -EIO;
	if ((readl(crg + 0x100) & 1) != p->mux ||
	    (readl(crg + 0xd8) & 15) != p->div) return -ERANGE;
	if ((readl(crg + 0xf8) & ((1U << 10) | (1U << 5))) !=
	    ((1U << 10) | (1U << 5)) ||
	    !(readl(crg + 0x28) & (1U << 31)) ||
	    !(readl(crg + 0x2c) & (1U << 31))) return -EBUSY;
	return lya_usb_clocks_health(p->dsi->clocks[0].pin);
}
static unsigned long lya_dsi0_pctrl_rate(struct clk_hw *hw, unsigned long rate)
{
	struct lya_dsi0_pctrl *p = container_of(hw, struct lya_dsi0_pctrl, hw);
	return lya_dsi0_pctrl_valid(p) ? 0 : rate / 5 / (p->div + 1);
}
static int lya_dsi0_pctrl_prepare(struct clk_hw *hw)
{
	struct lya_dsi0_pctrl *p = container_of(hw, struct lya_dsi0_pctrl, hw);
	int ret = lya_dsi0_pctrl_valid(p);
	if (ret) return ret;
	if (!p->parent_pinned) {
		ret = clk_prepare_enable(p->pin);
		if (ret) return ret;
		p->parent_pinned = true;
	}
	ret = lya_dsi0_pctrl_valid(p);
	if (ret) p->faulted = true;
	return ret;
}
static const struct clk_ops lya_dsi0_pctrl_ops = {
	.prepare = lya_dsi0_pctrl_prepare, .recalc_rate = lya_dsi0_pctrl_rate,
};
static int lya_dsi0_pctrl_register(struct lya_dsi0_clock_owner *d)
{
	struct lya_dsi0_pctrl *p;
	struct clk_init_data init = { .name = "lya_dsi0_pctrl",
		.ops = &lya_dsi0_pctrl_ops, .num_parents = 1,
		.flags = CLK_GET_RATE_NOCACHE | CLK_IGNORE_UNUSED | CLK_SET_RATE_NO_REPARENT };
	struct lya_usb_gates *g = d->g;
	int ret;
	p = devm_kzalloc(g->dev, sizeof(*p), GFP_KERNEL);
	if (!p) return -ENOMEM;
	p->dsi = d;
	p->mux = readl(g->base[LYA_GATE_CRG] + 0x100) & 1;
	p->div = readl(g->base[LYA_GATE_CRG] + 0xd8) & 15;
	if (!p->mux && !g->ppll2_enabled) return -EINVAL;
	p->parent.hw = &g->clocks[p->mux ? LYA_PLL0 : LYA_PLL2].hw;
	init.parent_data = &p->parent; p->hw.init = &init;
	ret = devm_clk_hw_register(g->dev, &p->hw);
	if (ret) return ret;
	p->clock = clk_hw_get_clk(&p->hw, NULL);
	if (IS_ERR(p->clock)) return PTR_ERR(p->clock);
	ret = devm_add_action_or_reset(g->dev, lya_clock_put, p->clock);
	if (ret) return ret;
	p->pin = clk_hw_get_clk(&g->clocks[p->mux ? LYA_PLL0 : LYA_PLL2].hw, NULL);
	if (IS_ERR(p->pin)) return PTR_ERR(p->pin);
	ret = devm_add_action_or_reset(g->dev, lya_clock_put, p->pin);
	if (ret) return ret;
	d->pctrl = p;
	return 0;
}
int lya_dsi0_pctrl_initialize(struct clk *clock, void *client)
{
	struct lya_dsi0_clock_owner *d = lya_dsi0_find(clock);
	struct lya_dsi0_pctrl *p;
	unsigned long rate;
	unsigned int before, count;
	int ret;
	if (IS_ERR(d)) return PTR_ERR(d);
	mutex_lock(&d->mutex);
	p = d->pctrl;
	if (!p || !client || d->client != client) { ret = -EINVAL; goto out; }
	ret = lya_dsi0_ready(d);
	if (ret) goto out;
	if (d->state.faulted || d->state.off || d->state.held != 7 || p->faulted) {
		ret = -EIO; goto out;
	}
	if (!p->held) {
		ret = clk_prepare_enable(p->clock);
		if (ret) goto fail;
		p->held = true;
	}
	ret = lya_dsi0_pctrl_valid(p);
	if (ret) goto fail;
	rate = clk_get_rate(p->clock);
	/* Huawei installed single-DSI command panel: uncompressed pxl_clk_rate,
	 * not the divided LDI pixel clock. Never use the nominal 80MHz vote. */
	ret = lya_boe_pctrl_stop_count(rate, &count);
	if (ret) goto fail;
	before = readl(d->g->base[LYA_GATE_PC] + 0x78);
	writel(count, d->g->base[LYA_GATE_PC] + 0x78);
	if (readl(d->g->base[LYA_GATE_PC] + 0x78) != count) { ret = -EIO; goto fail; }
	dev_info(d->g->dev, "DSI0 PCTRL stop count %u->%u rate=%luHz mux=%u div=%u held=1\n",
		before, count, rate, p->mux, p->div + 1);
	goto out;
fail:
	p->faulted = true; /* Keep the leaf and extra parent references pinned. */
out:
	mutex_unlock(&d->mutex);
	return ret;
}
EXPORT_SYMBOL_GPL(lya_dsi0_pctrl_initialize);
