/* SPDX-License-Identifier: GPL-2.0-only */
/* Actual provider callback/API source is extracted verbatim into adapter.inc. */
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include "lya-usb-gates-core.h"
#include "lya-ufs-clock-core.h"
#include "lya-cfc-clock-core.h"
#include "lya-usb-gates.h"
#include "lya-ppll2-core.h"
typedef unsigned char u8;
#define __iomem
struct device { int unused; };
struct clk_hw { struct clk_hw *parent; };
struct clk { struct clk_hw *hw; };
struct clk_parent_data { int unused; };
struct clk_hw_onecell_data { unsigned int num; struct clk_hw *hws[LYA_SHARED_MODEM_CLK_COUNT]; };
struct lya_usb_voltage { int unused; };
#define container_of(p, type, member) ((type *)((char *)(p) - offsetof(type, member)))
#define smp_load_acquire(p) (*(p))
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x, y) ((x) = (y))
#define IS_ERR_OR_NULL(p) (!(p) || (uintptr_t)(p) >= (uintptr_t)-4095)
#define ERR_PTR(x) ((void *)(intptr_t)(x))
#define EXPORT_SYMBOL_GPL(x)
#define dev_err(...) ((void)0)
static struct clk_hw *__clk_get_hw(struct clk *clk) { return clk->hw; }
static struct clk *clk_hw_get_clk(struct clk_hw *hw, const char *id)
{
 static struct clk handle;
 (void)id;
 handle.hw=hw;
 return &handle;
}
static u32 readl(const void *p) { return *(const u32 *)p; }
static unsigned int test_mmio_writes;
static void writel(u32 value, void *p)
{
 u32 mask=value>>16;
 *(u32 *)p=(*(u32 *)p & ~mask) | (value & mask);
 test_mmio_writes++;
}
static struct clk_hw *clk_hw_get_parent(struct clk_hw *hw) { return hw->parent; }
static struct clk_hw *clk_hw_get_parent_by_index(struct clk_hw *hw, u8 index)
{ (void)index; return hw->parent; }
struct lya_usb_gates;
static int lya_clock_root_valid(struct lya_usb_gates *g);
static int lya_cfc_voltage_health(struct lya_usb_voltage *v);
static u8 lya_clock_parent(struct clk_hw *hw);
#include "adapter.inc"
static unsigned int checks, cases;
#define CHECK(x) do { checks++; if (!(x)) { fprintf(stderr,"line%u %s\n", __LINE__,#x);exit(1); } } while (0)
struct fixture {
 struct lya_usb_gates g;
 struct clk_hw_onecell_data outputs;
 struct clk first, another, unknown;
 struct clk_hw foreign;
 u32 bits, socp_status;
 unsigned int writes, reads, drop, poison;
 int parents, voltage, fail_voltage, fail_release, root;
};
static int lya_clock_root_valid(struct lya_usb_gates *g)
{ return ((struct fixture *)g)->root; }
static int cfc_voltage_status;
static int lya_cfc_voltage_health(struct lya_usb_voltage *v) { (void)v; return cfc_voltage_status; }
static u8 lya_clock_parent(struct clk_hw *hw) { (void)hw; return 0; }
static u32 read_reg(void *arg, enum lya_gate_block block, unsigned int offset)
{
 struct fixture *f=arg;
 (void)block;
 f->reads++;
 if (offset == 0x01c)
  return f->socp_status;
 return f->bits ^ ((f->poison && f->writes >= f->poison && !(f->reads & 1)) ? 32 : 0);
}
static void write_reg(void *arg, enum lya_gate_block block, unsigned int offset, u32 value)
{
 struct fixture *f=arg;
 CHECK(block == LYA_GATE_CRG && offset == 0x404 && (value >> 16) == 32);
 f->writes++;
 if (f->drop & (1U << f->writes)) return;
 f->bits = value & 65535;
}
static void delay(void *arg) { (void)arg; }
static int parent_get(void *arg) { ((struct fixture *)arg)->parents++; return 0; }
static void parent_put(void *arg) { ((struct fixture *)arg)->parents--; }
static int voltage_get(void *arg)
{
 struct fixture *f=arg;
 if (f->fail_voltage) return -EIO;
 f->voltage++; return 0;
}
static int voltage_put(void *arg)
{
 struct fixture *f=arg;
 if (f->fail_release) return -EIO;
 f->voltage--; return 0;
}
static struct lya_clock *init(struct fixture *f)
{
 struct lya_clock *c;
 *f=(struct fixture){0};
 f->g.outputs=&f->outputs;
 f->g.io=(struct lya_gate_io){ f, read_reg, write_reg, delay };
 lya_clock_outputs_init(&f->g, false);
 f->first.hw=f->another.hw=f->outputs.hws[0];
 f->unknown.hw=&f->foreign;
 c=&f->g.clocks[LYA_AUTODIV_SYS];
 c->g=&f->g; c->id=LYA_AUTODIV_SYS; c->descriptor=5;
 c->dependencies=(struct lya_gate_dependencies){f,parent_get,parent_put,voltage_get,voltage_put};
 lya_clock_provider=&f->g;
 cases++;
 return c;
}
int main(void)
{
 struct fixture f;
 struct lya_clock *c=init(&f);
 CHECK(lya_usb_clocks_health(NULL)==-EINVAL);
 CHECK(lya_usb_clocks_health((struct clk *)(intptr_t)-1)==-EINVAL);
 CHECK(lya_usb_clocks_health(&f.unknown)==-EINVAL);
 CHECK(lya_usb_clocks_health(&f.first)==0 && lya_usb_clocks_health(&f.another)==0);
 lya_clock_provider=NULL;
 CHECK(lya_usb_clocks_health(&f.first)==-EPROBE_DEFER);
 lya_clock_provider=&f.g;
 CHECK(lya_clock_prepare(&c->hw)==0 && lya_usb_clocks_health(&f.first)==0);
 lya_clock_unprepare(&c->hw);
 CHECK(!f.parents && !f.voltage && !f.bits && !f.g.transition_failed);

 c=init(&f); f.drop=1U<<1;
 CHECK(lya_clock_prepare(&c->hw)==-ETIMEDOUT);
 CHECK(!f.parents && !f.voltage && !c->lease.gate.held);
 CHECK(lya_usb_clocks_health(&f.first)==-EIO && lya_usb_clocks_health(&f.another)==-EIO);

 c=init(&f); f.poison=1; f.drop=1U<<2;
 CHECK(lya_clock_prepare(&c->hw)==-ETIMEDOUT);
 CHECK(f.parents==1 && f.voltage==1 && c->lease.gate.faulted);
 CHECK(lya_usb_clocks_health(&f.first)==-EIO);

 c=init(&f); CHECK(lya_clock_prepare(&c->hw)==0); f.drop=1U<<2;
 lya_clock_unprepare(&c->hw);
 CHECK(f.parents==1 && f.voltage==1 && c->lease.gate.held);
 CHECK(lya_usb_clocks_health(&f.first)==-EIO);
 /* Even a later successful release cannot erase observed uncertain transition. */
 lya_clock_unprepare(&c->hw);
 CHECK(!f.parents && !f.voltage && lya_usb_clocks_health(&f.first)==-EIO);

 c=init(&f); f.fail_voltage=1;
 CHECK(lya_clock_prepare(&c->hw)==-EIO && !f.parents && !f.writes);
 CHECK(lya_usb_clocks_health(&f.first)==-EIO);

 c=init(&f); CHECK(lya_clock_prepare(&c->hw)==0); f.fail_release=1;
 lya_clock_unprepare(&c->hw);
 CHECK(!c->lease.gate.held && f.parents==1 && f.voltage==1 && c->lease.poisoned);
 CHECK(lya_usb_clocks_health(&f.first)==-EIO);

 c=init(&f); f.root=-ERANGE;
 CHECK(lya_clock_prepare(&c->hw)==-ERANGE && !f.parents && !f.voltage && !f.writes);
 CHECK(lya_usb_clocks_health(&f.first)==0);

 /* New outputs must alias real existing parents, with provider-wide faults. */
 c=init(&f);
 CHECK(f.outputs.num==5);
 CHECK(f.outputs.hws[LYA_USB_CLK_TCXO]==ERR_PTR(-ENOENT));
 struct clk pll={&f.g.clocks[LYA_PLL0].hw};
 struct clk ini={&f.g.clocks[LYA_SYS_INI].hw};
 CHECK(lya_usb_clocks_health(&pll)==-EINVAL);
 CHECK(lya_usb_clocks_health(&ini)==-EINVAL);
 lya_clock_outputs_init(&f.g, true);
 CHECK(f.outputs.num==8);
 CHECK(f.outputs.hws[LYA_SHARED_CLK_PPLL0]==pll.hw);
 CHECK(f.outputs.hws[LYA_SHARED_CLK_SYS_INI]==ini.hw);
 CHECK(f.outputs.hws[LYA_SHARED_CLK_UFS_SUBSYS]==&f.g.clocks[LYA_UFS_SUBSYS].hw);
 CHECK(lya_dss_sysbus_clock_get(&f.first)->hw==&f.g.clocks[LYA_SYSBUS].hw);
 CHECK(lya_usb_clocks_health(&pll)==0 && lya_usb_clocks_health(&ini)==0);
 CHECK(f.outputs.hws[LYA_USB_CLK_USB2REF]==&f.g.clocks[LYA_USB_CLK_USB2REF].hw);
 struct clk_hw *old_outputs[LYA_SHARED_CLK_COUNT];
 for (unsigned int i=0; i<LYA_SHARED_CLK_COUNT; i++) old_outputs[i]=f.outputs.hws[i];
 f.g.cfc_enabled=true;
 lya_clock_outputs_init(&f.g, true);
 CHECK(f.outputs.num==LYA_SHARED_CFC_CLK_COUNT);
 for (unsigned int i=0; i<LYA_SHARED_CLK_COUNT; i++) CHECK(f.outputs.hws[i]==old_outputs[i]);
 CHECK(f.outputs.hws[LYA_SHARED_CLK_CFC_AT]==&f.g.clocks[LYA_CFC_AT].hw);
 struct clk at={&f.g.clocks[LYA_CFC_AT].hw};
 CHECK(lya_cfc_clocks_health(&at,&ini)==-EIO);
 f.g.clocks[LYA_CFC_AT].lease.pin_held=true;
 f.g.clocks[LYA_CFC_AT].lease.voltage_held=true;
 f.bits=0x2000;
 CHECK(lya_cfc_clocks_health(&at,&ini)==0);
 CHECK(lya_cfc_clocks_health(&ini,&at)==-EINVAL);
 CHECK(lya_cfc_clocks_health(&pll,&ini)==-EINVAL);
 CHECK(lya_cfc_clocks_health(NULL,&ini)==-EINVAL);
 CHECK(lya_cfc_clocks_health(&at,(struct clk *)(intptr_t)-1)==-EINVAL);
 CHECK(lya_ufs_subsystem_clock_health(&(struct clk){&f.g.clocks[LYA_UFS_SUBSYS].hw})==0);
 cfc_voltage_status=-EIO;
 CHECK(lya_cfc_clocks_health(&at,&ini)==-EIO);
 cfc_voltage_status=0;
 f.bits=0;
 CHECK(lya_cfc_clocks_health(&at,&ini)==-ERANGE);
 f.g.clocks[LYA_CFC_AT].lease.poisoned=true;
 CHECK(lya_cfc_clocks_health(&at,&ini)==-EIO);
 f.g.cfc_enabled=false;
 CHECK(lya_cfc_clocks_health(&at,&ini)==-EINVAL);
 lya_clock_outputs_init(&f.g, true);
 CHECK(f.outputs.num==LYA_SHARED_CLK_COUNT);
 f.g.transition_failed=true;
 CHECK(lya_usb_clocks_health(&pll)==-EIO && lya_usb_clocks_health(&ini)==-EIO);
 CHECK(!f.writes && f.reads==6 && !f.parents && !f.voltage);
 f.g.abb=&f.first;
 lya_clock_outputs_init(&f.g, true);
 CHECK(f.outputs.hws[LYA_USB_CLK_TCXO]==&f.g.clocks[LYA_USB_CLK_TCXO].hw);
 c=init(&f);
 lya_clock_outputs_init(&f.g, true);
 c=&f.g.clocks[LYA_PLL0];
 c->g=&f.g; c->id=LYA_PLL0; c->descriptor=-1;
 CHECK(lya_clock_prepare(&c->hw)==0);
 lya_clock_unprepare(&c->hw);
 CHECK(!f.writes && !f.parents && !f.voltage);
 f.root=-ERANGE;
 CHECK(lya_clock_prepare(&c->hw)==-ERANGE);
 CHECK(lya_usb_clocks_health(&pll)==0 && !f.g.transition_failed);
 struct clk ufs={&f.g.clocks[LYA_UFS_SUBSYS].hw};
 CHECK(lya_ufs_subsystem_clock_health(&ufs)==0);
 CHECK(lya_ufs_subsystem_clock_health(&pll)==-EINVAL);
 CHECK(lya_ufs_subsystem_clock_health(&f.first)==-EINVAL);
 CHECK(lya_ufs_subsystem_clock_health(NULL)==-EINVAL);
 CHECK(lya_ufs_subsystem_clock_health((struct clk *)(intptr_t)-1)==-EINVAL);
 f.g.transition_failed=true;
 CHECK(lya_ufs_subsystem_clock_health(&ufs)==-EIO);
 lya_clock_outputs_init(&f.g, false);
 CHECK(lya_ufs_subsystem_clock_health(&ufs)==-EINVAL);
 lya_clock_provider=NULL;
 CHECK(lya_ufs_subsystem_clock_health(&ufs)==-EPROBE_DEFER);
 /* The optional PPLL2 output shares the provider; it never writes votes. */
 c=init(&f);
 u32 crg[1024]={0}, pmctrl[1024]={0};
 f.g.base[LYA_GATE_CRG]=(void *)crg;
 f.g.pmctrl=(void *)pmctrl;
 f.g.ppll2_enabled=true;
 crg[0x954/4]=0x420; crg[0x958/4]=0x7fff;
 crg[0x95c/4]=0x7bdf; crg[0x418/4]=0x3e013e6a;
 pmctrl[0x508/4]=0x04903206; pmctrl[0x50c/4]=0x03000000;
 lya_clock_outputs_init(&f.g, true);
 CHECK(f.outputs.num==LYA_SHARED_LDI_CLK_COUNT);
 CHECK(f.outputs.hws[LYA_SHARED_CLK_CFC_AT]==ERR_PTR(-ENOENT));
 c=&f.g.clocks[LYA_PLL2]; c->g=&f.g; c->id=LYA_PLL2; c->descriptor=-1;
 struct clk pll2={&c->hw};
 CHECK(f.outputs.hws[LYA_SHARED_CLK_PPLL2]==pll2.hw);
 CHECK(lya_ldi_ppll2_health(&pll2)==-EIO);
 CHECK(lya_clock_prepare(&c->hw)==0 && lya_ldi_ppll2_health(&pll2)==0);
 CHECK(test_mmio_writes==3 && crg[0x954/4]==0x420 && crg[0x958/4]==0x7fff && crg[0x95c/4]==0x7bdf);
 pmctrl[0x508/4]&=~(1U<<26);
 CHECK(lya_ldi_ppll2_health(&pll2)==-EIO);
 pmctrl[0x508/4]|=1U<<26;
 lya_clock_unprepare(&c->hw);
 CHECK(lya_ldi_ppll2_health(&pll2)==-EIO && !f.writes);
 f.g.cfc_enabled=true;
 lya_clock_outputs_init(&f.g, true);
 CHECK(f.outputs.hws[LYA_SHARED_CLK_CFC_AT]==&f.g.clocks[LYA_CFC_AT].hw);
 CHECK(f.outputs.hws[LYA_SHARED_CLK_PPLL2]==pll2.hw);
 f.g.clocks[LYA_CFC_AT].lease.pin_held=true;
 f.g.clocks[LYA_CFC_AT].lease.voltage_held=true;
 f.bits=0x2000;
 CHECK(lya_cfc_clocks_health(&at,&ini)==0);
 /* Modem outputs occupy new slots in the shared provider only. */
 init(&f);
 f.g.modem_enabled=true;
 lya_clock_outputs_init(&f.g, false);
 CHECK(f.outputs.num==LYA_USB_CLK_COUNT);
 lya_clock_outputs_init(&f.g, true);
 CHECK(f.outputs.num==LYA_SHARED_MODEM_CLK_COUNT);
 CHECK(f.outputs.hws[LYA_SHARED_CLK_IPF]==&f.g.clocks[LYA_MODEM_IPF].hw);
 CHECK(f.outputs.hws[LYA_SHARED_CLK_PSAM]==&f.g.clocks[LYA_MODEM_PSAM].hw);
 CHECK(f.outputs.hws[LYA_SHARED_CLK_SOCP]==&f.g.clocks[LYA_MODEM_SOCP].hw);
 CHECK(f.outputs.hws[LYA_SHARED_CLK_CFC_AT]==ERR_PTR(-ENOENT));
 CHECK(f.outputs.hws[LYA_SHARED_CLK_PPLL2]==ERR_PTR(-ENOENT));
 CHECK(f.outputs.hws[LYA_SHARED_CLK_UFS_SUBSYS]==&f.g.clocks[LYA_UFS_SUBSYS].hw);
 f.g.cfc_enabled=true;
 f.g.ppll2_enabled=true;
 lya_clock_outputs_init(&f.g, true);
 CHECK(f.outputs.num==LYA_SHARED_MODEM_CLK_COUNT);
 CHECK(f.outputs.hws[LYA_SHARED_CLK_CFC_AT]==&f.g.clocks[LYA_CFC_AT].hw);
 CHECK(f.outputs.hws[LYA_SHARED_CLK_PPLL2]==&f.g.clocks[LYA_PLL2].hw);
 CHECK(f.outputs.hws[LYA_SHARED_CLK_UFS_SUBSYS]==&f.g.clocks[LYA_UFS_SUBSYS].hw);
 CHECK(f.outputs.hws[LYA_SHARED_CLK_IPF]==&f.g.clocks[LYA_MODEM_IPF].hw);
 CHECK(f.outputs.hws[LYA_SHARED_CLK_PSAM]==&f.g.clocks[LYA_MODEM_PSAM].hw);
 CHECK(f.outputs.hws[LYA_SHARED_CLK_SOCP]==&f.g.clocks[LYA_MODEM_SOCP].hw);
 const struct { unsigned int id, descriptor; } modem_gates[] = {
  {LYA_MODEM_IPF, LYA_GATE_DESC_IPF},
  {LYA_MODEM_PSAM, LYA_GATE_DESC_PSAM},
  {LYA_MODEM_SOCP, LYA_GATE_DESC_SOCP},
 };
 for (unsigned int i=0; i<sizeof(modem_gates)/sizeof(modem_gates[0]); i++) {
  init(&f);
  c=&f.g.clocks[modem_gates[i].id];
  c->id=modem_gates[i].id; c->g=&f.g; c->descriptor=modem_gates[i].descriptor;
  c->dependencies=(struct lya_gate_dependencies){f.g.io.context,parent_get,parent_put,voltage_get,voltage_put};
  f.root=-ERANGE;
  CHECK(lya_clock_prepare(&c->hw)==-ERANGE && !f.parents && !f.writes);
  f.root=0;
  f.bits=lya_gate_descs[c->descriptor].mask;
  f.socp_status=1U << 26;
  CHECK(lya_clock_prepare(&c->hw)==0 && f.parents==1 && !f.writes);
  f.bits=0;
  lya_clock_unprepare(&c->hw);
  CHECK(f.parents==1 && !f.writes && c->lease.gate.faulted);
  CHECK(lya_usb_clocks_health(&f.first)==0);
 }
 printf("{\"result\":\"pass\",\"cases\":%u,\"assertions\":%u}\n",cases,checks);
 return 0;
}
