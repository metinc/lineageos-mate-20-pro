/* SPDX-License-Identifier: GPL-2.0-only */
/* Included by the MEDIA1 power broker. One private CCF tree; lifetime pins,
 * immutable installed mux/dividers and checked source-order gate enables.
 * No cold reset, rate change or gate release is implemented here.
 */
enum { DM_PLL0, DM_ANOC, DM_ACLK, DM_PNOC, DM_PCLK, DM_MDIV, DM_MBUF,
	DM_MPDIV, DM_MPCLK, DM_MAXI, DM_MCFG, DM_EDIV, DM_EDC, DM_COUNT };
struct lya_dss_clock {
	struct clk_hw hw;
	struct clk_parent_data parent;
	struct clk *clock, *pin;
	struct lya_dss_power *p;
	unsigned int id;
	bool pinned, held;
};
struct lya_dss_clocks {
	struct lya_dss_clock c[DM_COUNT];
	unsigned int edc, mm, mp;
	bool faulted;
};
/* set/latch/status for W1S leaves; hiword gates are in CLKDIV9. */
struct lya_dss_clock_field { unsigned int set, latch, status, bit; bool hiword, sctrl; };
static const struct lya_dss_clock_field dm_fields[DM_COUNT] = {
	{0x1b0,0x1b8,0x1bc,6,false,true},
	{0x10,0x18,0x1c,17}, {0,8,12,19},
	{0x10,0x18,0x1c,18}, {0,8,12,14},
	{0x84,0x84,0x84,14,true}, {0x20,0x28,0x2c,0},
	{0x84,0x84,0x84,15,true}, {0x20,0x28,0x2c,1},
	{0x20,0x28,0x2c,4}, {0x20,0x28,0x2c,5},
	{0x84,0x84,0x84,7,true}, {0,8,12,15},
};
static int dm_config(struct lya_dss_power *p)
{
	struct lya_dss_clocks *d = p->clocks;
	if (!d || d->faulted || !p->state.dss.held || !p->parents_held) return -EIO;
	if ((readl(p->media+0x68)&0x3ff)!=d->edc ||
	    (readl(p->media+0x88)&15)!=(d->mm&15) ||
	    (readl(p->media+0x7c)&0xfc00)!=(d->mm&0xfc00) ||
	    (readl(p->media+0x78)&3)!=d->mp) return -ERANGE;
	return 0;
}
static bool dm_gate(struct lya_dss_clock *c)
{
	const struct lya_dss_clock_field *f=&dm_fields[c->id];
	void __iomem *base=f->sctrl ? c->p->sctrl : c->p->media;
	unsigned int bit=1U<<f->bit;
	return (readl(base+f->latch)&bit) && (readl(base+f->status)&bit);
}
static unsigned long dm_rate(struct clk_hw *hw,unsigned long rate)
{
	struct lya_dss_clock *c=container_of(hw,struct lya_dss_clock,hw);
	struct lya_dss_clocks *d=c->p->clocks;
	if (dm_config(c->p)) return 0;
	if (c->id==DM_MDIV) return rate/(((d->mm>>10)&63)+1);
	if (c->id==DM_MPDIV) return rate/(d->mp+1);
	if (c->id==DM_EDIV) return rate/((d->edc&63)+1);
	return rate;
}
static int dm_prepare(struct clk_hw *hw)
{
	struct lya_dss_clock *c=container_of(hw,struct lya_dss_clock,hw);
	const struct lya_dss_clock_field *f=&dm_fields[c->id];
	struct lya_dss_power *p=c->p;
	void __iomem *base=f->sctrl ? p->sctrl : p->media;
	unsigned int i,bit=1U<<f->bit;
	int ret=dm_config(p);
	if (ret) return ret;
	if (!c->pinned) {
		ret=clk_prepare_enable(c->pin);
		if (ret) return ret;
		c->pinned=true;
	}
	if (!dm_gate(c)) {
		/* Adopt a fully-on gate without pulses; otherwise source W1S/hiword
		 * enable only. Never clear another client's bit or undo on failure. */
		writel(bit | (f->hiword ? bit<<16 : 0),base+f->set);
		for(i=0;i<100 && !dm_gate(c);i++) udelay(1);
		if (i==100) { p->clocks->faulted=true; return -ETIMEDOUT; }
	}
	return 0;
}
static const struct clk_ops dm_ops={.prepare=dm_prepare,.recalc_rate=dm_rate};
static void dm_put(void *clock) { clk_put(clock); }
static int dm_register(struct lya_dss_power *p)
{
	static const char *const names[]={"lya_dss_media_pll0","lya_dss_anoc","lya_dss_aclk",
		"lya_dss_pnoc","lya_dss_pclk","lya_dss_mmdiv","lya_dss_mmbuf",
		"lya_dss_mpdiv","lya_dss_mpclk","lya_dss_maxi","lya_dss_mcfg",
		"lya_dss_ediv","lya_dss_edc"};
	static const int parents[]={-1,DM_PLL0,DM_ANOC,-2,DM_PNOC,-3,DM_MDIV,
		DM_MDIV,DM_MPDIV,DM_MBUF,DM_PNOC,-4,DM_EDIV};
	struct lya_dss_clocks *d;
	unsigned int i,em,mm;
	int ret;
	d=devm_kzalloc(p->dev,sizeof(*d),GFP_KERNEL);
	if(!d) return -ENOMEM;
	d->edc=readl(p->media+0x68)&0x3ff;
	d->mm=(readl(p->media+0x88)&15)|(readl(p->media+0x7c)&0xfc00);
	d->mp=readl(p->media+0x78)&3;
	em=d->edc>>6;mm=d->mm&15;
	dev_info(p->dev,"DSS clock config edc=%#x mmbuf=%#x pdiv=%u\n",d->edc,d->mm,d->mp+1);
	/* Installed one-hot muxes: PPLL0 or checked PPLL2. Never substitute a
	 * nominal PPLL3 frequency or reselect unsupported live firmware state. */
	if ((em!=2 && em!=4) || (mm!=2 && mm!=4)) return -ERANGE;
	p->clocks=d;
	for(i=0;i<DM_COUNT;i++) {
		struct lya_dss_clock *c=&d->c[i];
		struct clk_hw *parent;
		struct clk_init_data init={.ops=&dm_ops,.num_parents=1,
			.flags=CLK_GET_RATE_NOCACHE|CLK_IGNORE_UNUSED|CLK_SET_RATE_NO_REPARENT};
		int par=parents[i];
		if(par==-3 || par==-4) par=(par==-3 ? mm : em)==2 ? DM_PLL0 : -5;
		parent=par>=0 ? &d->c[par].hw : __clk_get_hw(par==-1 ? p->ppll0 : par==-2 ? p->sysbus : p->ppll2);
		c->p=p;c->id=i;c->parent.hw=parent;
		init.name=names[i];init.parent_data=&c->parent;c->hw.init=&init;
		ret=devm_clk_hw_register(p->dev,&c->hw);if(ret) goto fail;
		c->clock=clk_hw_get_clk(&c->hw,NULL);if(IS_ERR(c->clock)) {ret=PTR_ERR(c->clock);goto fail;}
		ret=devm_add_action_or_reset(p->dev,dm_put,c->clock);if(ret) goto fail;
		c->pin=clk_hw_get_clk(parent,NULL);if(IS_ERR(c->pin)) {ret=PTR_ERR(c->pin);goto fail;}
		ret=devm_add_action_or_reset(p->dev,dm_put,c->pin);if(ret) goto fail;
	}
	return 0;
fail:
	d->faulted=true;
	return ret;
}
static int dm_pin(struct lya_dss_power *p)
{
	/* Source common MMBUF -> AXI -> PCLK, then EDC; dependent helper leaves
	 * follow. Existing LDI owner retains pixel clock/voltage separately. */
	static const unsigned int order[]={DM_MBUF,DM_ACLK,DM_PCLK,DM_EDC,DM_MPCLK,DM_MAXI,DM_MCFG};
	unsigned int i,j;
	int ret;
	if (!p->clocks) { ret=dm_register(p);if(ret) return ret; }
	ret=dm_config(p);if(ret) goto fail;
	for(i=0;i<ARRAY_SIZE(order);i++) {
		struct lya_dss_clock *c=&p->clocks->c[order[i]];
		if (!c->held) {
			ret=clk_prepare_enable(c->clock);if(ret) goto fail;
			c->held=true;
		}
	}
	for(j=0;j<DM_COUNT;j++) {
		if (!dm_gate(&p->clocks->c[j]) || !clk_get_rate(p->clocks->c[j].clock)) {ret=-EIO;goto fail;}
	}
	dev_info(p->dev,"DSS clocks pinned edc=%luHz mmbuf=%luHz pclk=%luHz faulted=0\n",
		clk_get_rate(p->clocks->c[DM_EDC].clock),clk_get_rate(p->clocks->c[DM_MBUF].clock),
		clk_get_rate(p->clocks->c[DM_PCLK].clock));
	return 0;
fail:
	p->clocks->faulted=true;
	return ret;
}
