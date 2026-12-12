/* SPDX-License-Identifier: GPL-2.0-only */
/* Included by the sole PERICRG CCF owner, after its parent helpers. */
#include <linux/mutex.h>
#include <linux/lya-dsi0-resources.h>
#include "lya-dsi-resources-core.h"
struct lya_dsi0_clock_owner;
struct lya_dsi0_pctrl;
struct lya_dsi0_clock {
	struct clk_hw hw;
	struct clk_parent_data parent;
	struct clk *clock, *pin;
	struct lya_dsi0_clock_owner *owner;
	unsigned int id;
	bool parent_pinned, owned;
};
struct lya_dsi0_clock_owner {
	struct lya_usb_gates *g;
	struct lya_dsi0_pctrl *pctrl;
	struct mutex mutex;
	struct lya_dsi0_clock clocks[4]; /* REF, CFG, APB, internal cfgbus divider */
	struct lya_dsi_resource_state state;
	void *client;
	int (*ready)(void *);
	int (*quiet)(void *);
	unsigned int cfgdiv;
	bool cfgdiv_valid, adopting, failed;
};
static const struct lya_gate_desc lya_dsi0_gate_descs[] = {
	{LYA_GATE_CRG,0x30,0x34,0x38,0x3c,1U<<29,false,false,0},
	{LYA_GATE_CRG,0x30,0x34,0x38,0x3c,1U<<28,false,false,0},
	{LYA_GATE_CRG,0x50,0x54,0x58,0x5c,1U<<28,false,false,0},
};
static unsigned long lya_dsi0_rate(struct clk_hw *hw, unsigned long rate)
{
	struct lya_dsi0_clock *c=container_of(hw,struct lya_dsi0_clock,hw);
	if(c->id==3) return rate/((readl(c->owner->g->base[LYA_GATE_CRG]+0xec)&3)+1);
	return rate;
}
static int lya_dsi0_prepare(struct clk_hw *hw)
{
	struct lya_dsi0_clock *c=container_of(hw,struct lya_dsi0_clock,hw);
	struct lya_dsi0_clock_owner *d=c->owner;
	const struct lya_gate_desc *f;
	int ret;
	unsigned int div;
	if(d->failed || !d->client) return -EIO;
	if(c->id==3) {
		ret=lya_clock_root_valid(d->g);
		if(ret) return ret;
		div=readl(d->g->base[LYA_GATE_CRG]+0xec)&3;
		if(d->cfgdiv_valid && d->cfgdiv!=div) return -ERANGE;
		d->cfgdiv=div;d->cfgdiv_valid=true;
		return 0;
	}
	f=&lya_dsi0_gate_descs[c->id];
	if(!c->parent_pinned) {
		ret=clk_prepare_enable(c->pin);
		if(ret) return ret;
		c->parent_pinned=true; /* Built-in lifetime, including uncertain errors. */
	}
	if(d->adopting) {
		if(!lya_gate_matches(&d->g->io,f,true)) return -EBUSY;
		c->owned=true;
		return 0; /* Explicit quiet-client adoption; never pulse inherited gates. */
	}
	if(c->owned || !lya_gate_matches(&d->g->io,f,false)) return -EBUSY;
	c->owned=true;
	lya_gate_write(&d->g->io,f,true);
	ret=lya_gate_wait(&d->g->io,f,true);
	if(ret) d->failed=true;
	return ret;
}
static void lya_dsi0_unprepare(struct clk_hw *hw)
{
	struct lya_dsi0_clock *c=container_of(hw,struct lya_dsi0_clock,hw);
	struct lya_dsi0_clock_owner *d=c->owner;
	const struct lya_gate_desc *f;
	if(c->id==3) return;
	if(d->failed || !c->owned) { d->failed=true;return; }
	f=&lya_dsi0_gate_descs[c->id];
	if(!lya_gate_matches(&d->g->io,f,true)) { d->failed=true;return; }
	lya_gate_write(&d->g->io,f,false);
	if(lya_gate_wait(&d->g->io,f,false)) { d->failed=true;return; }
	c->owned=false;
	/* Parent pin remains; CCF may drop only its ordinary parent reference. */
}
static const struct clk_ops lya_dsi0_ops={
	.prepare=lya_dsi0_prepare,.unprepare=lya_dsi0_unprepare,.recalc_rate=lya_dsi0_rate,
};
static unsigned int lya_dsi0_read(void *ctx,unsigned int off)
{
	struct lya_dsi0_clock_owner *d=ctx;
	return readl(d->g->base[LYA_GATE_CRG]+off);
}
static void lya_dsi0_write(void *ctx,unsigned int off,unsigned int val)
{
	struct lya_dsi0_clock_owner *d=ctx;
	writel(val,d->g->base[LYA_GATE_CRG]+off);
}
static int lya_dsi0_get_clock(void *ctx,unsigned int id,int adopt)
{
	struct lya_dsi0_clock_owner *d=ctx;
	int ret;
	d->adopting=adopt;
	ret=clk_prepare_enable(d->clocks[id].clock);
	d->adopting=false;
	return ret;
}
static int lya_dsi0_put_clock(void *ctx,unsigned int id)
{
	struct lya_dsi0_clock_owner *d=ctx;
	clk_disable_unprepare(d->clocks[id].clock);
	return d->failed ? -EIO : 0;
}
static int lya_dsi0_ready(void *ctx)
{
	struct lya_dsi0_clock_owner *d=ctx;
	int ret;
	if(d->failed || !d->client) return -EIO;
	ret=d->ready(d->client);
	if(ret) return ret;
	ret=lya_clock_root_valid(d->g);
	if(ret) return ret;
	if(d->cfgdiv_valid && (lya_dsi0_read(d,0xec)&3)!=d->cfgdiv) return -ERANGE;
	if(clk_get_rate(d->g->osc)!=38400000) return -ERANGE;
	return 0;
}
static int lya_dsi0_quiet(void *ctx)
{
	struct lya_dsi0_clock_owner *d=ctx;
	return d->quiet(d->client);
}
static void lya_dsi0_delay(void *ctx,unsigned int us) { udelay(us); }
static struct lya_dsi_resource_io lya_dsi0_io(struct lya_dsi0_clock_owner *d)
{
	return (struct lya_dsi_resource_io){d,lya_dsi0_read,lya_dsi0_write,
		lya_dsi0_get_clock,lya_dsi0_put_clock,lya_dsi0_ready,lya_dsi0_quiet,lya_dsi0_delay};
}
static struct lya_dsi0_clock_owner *lya_dsi0_find(struct clk *clock)
{
	struct lya_usb_gates *g=smp_load_acquire(&lya_clock_provider);
	unsigned int i;
	if(IS_ERR_OR_NULL(clock)) return ERR_PTR(-EINVAL);
	if(!g) return ERR_PTR(-EPROBE_DEFER);
	for(i=0;i<g->outputs->num;i++)
		if(__clk_get_hw(clock)==g->outputs->hws[i])
			return g->dsi0 ? g->dsi0 : ERR_PTR(-ENODEV);
	return ERR_PTR(-EINVAL);
}
int lya_dsi0_resources_sleep(struct clk *clock,void *client,
		int (*ready)(void *),int (*quiet)(void *))
{
	struct lya_dsi0_clock_owner *d=lya_dsi0_find(clock);
	struct lya_dsi_resource_io io;
	int ret;
	if(IS_ERR(d)) return PTR_ERR(d);
	if(!client || !ready || !quiet) return -EINVAL;
	mutex_lock(&d->mutex);
	if(d->client && (d->client!=client || d->ready!=ready || d->quiet!=quiet)) {ret=-EBUSY;goto out;}
	if(!d->client) {d->client=client;d->ready=ready;d->quiet=quiet;}
	io=lya_dsi0_io(d);
	ret=0;
	if(!d->state.held && !d->state.off && !d->state.faulted)
		ret=lya_dsi_resources_adopt(&io,&d->state);
	if(!ret) ret=lya_dsi_resources_off(&io,&d->state);
	dev_info(d->g->dev,"DSI0 resources sleep ret=%d held=%#x off=%u faulted=%u cfgbus=%luHz\n",
		ret,d->state.held,d->state.off,d->state.faulted,clk_get_rate(d->clocks[3].clock));
out:
	mutex_unlock(&d->mutex);
	return ret;
}
EXPORT_SYMBOL_GPL(lya_dsi0_resources_sleep);
int lya_dsi0_resources_wake(struct clk *clock,void *client)
{
	struct lya_dsi0_clock_owner *d=lya_dsi0_find(clock);
	struct lya_dsi_resource_io io;
	int ret;
	if(IS_ERR(d)) return PTR_ERR(d);
	mutex_lock(&d->mutex);
	if(!client || d->client!=client) {ret=-EINVAL;goto out;}
	io=lya_dsi0_io(d);
	ret=lya_dsi_resources_on(&io,&d->state);
	dev_info(d->g->dev,"DSI0 resources wake ret=%d held=%#x off=%u faulted=%u\n",
		ret,d->state.held,d->state.off,d->state.faulted);
out:
	mutex_unlock(&d->mutex);
	return ret;
}
EXPORT_SYMBOL_GPL(lya_dsi0_resources_wake);
#include "lya-boe-pctrl.h"
#include "lya-dsi0-pctrl-owner.inc"
static int lya_dsi0_clocks_register(struct lya_usb_gates *g)
{
	static const char * const names[]={"lya_dsi0_ref","lya_dsi0_cfg","lya_dsi0_apb","lya_dsi0_cfgbus"};
	struct lya_dsi0_clock_owner *d;
	unsigned int n,id;
	int ret;
	d=devm_kzalloc(g->dev,sizeof(*d),GFP_KERNEL);
	if(!d) return -ENOMEM;
	d->g=g;mutex_init(&d->mutex);
	/* Internal divider first. No public DT aliases or extra physical parents. */
	for(n=0;n<4;n++) {
		struct lya_dsi0_clock *c;
		struct clk_init_data init={.ops=&lya_dsi0_ops,.num_parents=1,
			.flags=CLK_GET_RATE_NOCACHE|CLK_IGNORE_UNUSED|CLK_SET_RATE_NO_REPARENT};
		id=n ? n-1 : 3;c=&d->clocks[id];c->id=id;c->owner=d;
		c->parent.hw=id==3 ? &g->clocks[LYA_SYSBUS].hw : id==2 ? &d->clocks[3].hw : &g->clocks[LYA_SYS_INI].hw;
		init.name=names[id];init.parent_data=&c->parent;c->hw.init=&init;
		ret=devm_clk_hw_register(g->dev,&c->hw);
		if(ret) return ret;
		c->clock=clk_hw_get_clk(&c->hw,NULL);
		if(IS_ERR(c->clock)) return PTR_ERR(c->clock);
		ret=devm_add_action_or_reset(g->dev,lya_clock_put,c->clock);
		if(ret) return ret;
		if(id!=3) {
			struct clk_hw *parent = clk_hw_get_parent(&c->hw);
			if (!parent) return -EPROBE_DEFER;
			c->pin=clk_hw_get_clk(parent,NULL);
			if(IS_ERR(c->pin)) return PTR_ERR(c->pin);
			ret=devm_add_action_or_reset(g->dev,lya_clock_put,c->pin);
			if(ret) return ret;
		}
	}
	if (of_property_read_bool(g->dev->of_node, "hisilicon,enable-dsi0-pctrl")) {
		ret = lya_dsi0_pctrl_register(d);
		if (ret) return ret;
	}
	g->dsi0=d;
	return 0;
}
