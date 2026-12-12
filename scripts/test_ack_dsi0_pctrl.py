#!/usr/bin/env python3
"""Check actual CCF adoption callbacks and both Huawei stop-count functions."""
from pathlib import Path
import subprocess
import tempfile
from inspect_ack_dss_clock_contract import MODERN, macro, address
ROOT=Path(__file__).resolve().parents[1]
def block(text,start):
    a=text.index(start);b=text.index('{',a);depth=1;e=b+1
    while depth:
        depth+=(text[e]=='{')-(text[e]=='}');e+=1
    return text[a:e]
pctrl=(MODERN/'soc_pctrl_interface.h').read_text()
assert address(pctrl,'SOC_PCTRL_PERI_CTRL29')==0x78
assert macro(pctrl,'SOC_PCTRL_PERI_CTRL29_pctrl_dphytx_stopcnt0_START')==0
assert macro(pctrl,'SOC_PCTRL_PERI_CTRL29_pctrl_dphytx_stopcnt0_END')==31
header=(MODERN/'soc_crgperiph_interface.h').read_text()
assert address(header,'SOC_CRGPERIPH_CLKDIV22')==0x100
assert address(header,'SOC_CRGPERIPH_CLKDIV12')==0xd8
assert address(header,'SOC_CRGPERIPH_CLKDIV20')==0xf8
assert address(header,'SOC_CRGPERIPH_PERCLKEN2')==0x28
assert address(header,'SOC_CRGPERIPH_PERSTAT2')==0x2c
for name,bit in [('CLKDIV22_sel_320m_pll',0),('CLKDIV12_div_ptp',0),('CLKDIV20_sc_gt_clk_ptp',5),('CLKDIV20_sc_gt_clk_320m_pll',10),('PERCLKEN2_gt_pclk_pctrl',31)]:
    assert macro(header,'SOC_CRGPERIPH_'+name+'_START')==bit
owner=(ROOT/'device/huawei/lya/ack/usb/lya-dsi0-pctrl-owner.inc').read_text()
callbacks=owner[owner.index('struct lya_dsi0_pctrl {'):owner.index('static const struct clk_ops')]
code=r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include "lya-boe-pctrl.h"
#define __iomem
#define container_of(p,t,m) ((t*)((char*)(p)-offsetof(t,m)))
#define LYA_GATE_CRG 0
struct clk_hw {int unused;};struct clk_parent_data {struct clk_hw *hw;};
struct clk {unsigned gets;int error;};
struct lya_usb_gates {void *base[3];void *dev;};
struct lya_dsi0_pctrl;
struct lya_dsi0_clock_owner {struct lya_usb_gates *g;void *client;int mutex;struct lya_dsi0_pctrl *pctrl;struct {unsigned held;bool off,faulted;} state;struct {struct clk *pin;} clocks[1];};
static unsigned readl(void *p){return *(unsigned*)p;}
static int clk_prepare_enable(struct clk *p){if(p->error)return p->error;p->gets++;return 0;}
static int health;
static int lya_usb_clocks_health(struct clk *p){(void)p;return health;}
''' + callbacks + r'''
#define LYA_GATE_PC 2
#define IS_ERR(p) (!(p))
#define PTR_ERR(p) (-EINVAL)
static struct lya_dsi0_clock_owner *selected;
static int readiness,drop;static unsigned writes;
static struct lya_dsi0_clock_owner *lya_dsi0_find(struct clk *c){(void)c;return selected;}
static int lya_dsi0_ready(struct lya_dsi0_clock_owner *d){(void)d;return readiness;}
static void mutex_lock(int *p){(void)p;}
static void mutex_unlock(int *p){(void)p;}
static void dev_info(void *dev,const char *format,...){(void)dev;(void)format;}
static unsigned long clk_get_rate(struct clk *c){(void)c;return lya_dsi0_pctrl_rate(&selected->pctrl->hw,1660000000);}
static void writel(unsigned v,void *p){writes++;if(!drop)*(unsigned*)p=v;}
''' + block(owner,'int lya_dsi0_pctrl_initialize(') + r'''
#define PERI_CTRL29 0x78
#define PERI_CTRL32 0x84
#define HISI_FB_ERR(...) ((void)0)
#define is_dual_mipi_panel(p) 0
#define is_mipi_video_panel(p) 0
struct panel {unsigned xres;uint64_t pxl_clk_rate;struct {unsigned h_back_porch,h_front_porch,h_pulse_width;} ldi;};
struct fb {struct panel panel_info;struct {unsigned long dss_pclk_pctrl_rate;} dss_vote_cmd;unsigned char *pctrl_base;};
static void outp32(unsigned char *p,unsigned v){*(unsigned*)p=v;}
'''
for i,root in enumerate([ROOT/'work/reference/huawei-lya-harmony4/dss-full-selected/Code_Opensource/kernel',ROOT/'work/kernel/source']):
    s=block((root/'drivers/video/fbdev/hisi/dss/hisi_mipi_dsi_v501.c').read_text(),'static void pctrl_dphytx_stopcnt_config(')
    for typ in ('dpu_fb_data_type','hisi_fb_data_type'):s=s.replace('struct '+typ,'struct fb')
    for typ in ('dpu_panel_info','hisi_panel_info'):s=s.replace('struct '+typ,'struct panel')
    code+=s.replace('pctrl_dphytx_stopcnt_config','source'+str(i))+'\n'
code+=r'''
int main(void){
 unsigned r[128]={0};struct lya_usb_gates g={.base={r}};struct clk root={0};
 struct lya_dsi0_clock_owner d={.g=&g,.client=&r,.clocks={{&root}}};
 struct lya_dsi0_pctrl p={.dsi=&d,.pin=&root,.mux=1,.div=3};
 r[0x100/4]=1;r[0xd8/4]=3;r[0xf8/4]=(1U<<10)|(1U<<5);r[0x28/4]=r[0x2c/4]=1U<<31;
 assert(!lya_dsi0_pctrl_prepare(&p.hw) && p.parent_pinned && root.gets==1);
 assert(!lya_dsi0_pctrl_prepare(&p.hw) && root.gets==1);
 assert(lya_dsi0_pctrl_rate(&p.hw,1660000000)==83000000);
 assert(lya_dsi0_pctrl_rate(&p.hw,1920000000)==96000000);
 r[0x100/4]=0;assert(lya_dsi0_pctrl_prepare(&p.hw)==-ERANGE);r[0x100/4]=1;
 r[0xd8/4]=4;assert(!lya_dsi0_pctrl_rate(&p.hw,1660000000));r[0xd8/4]=3;
 unsigned offs[]={0xf8,0xf8,0x28,0x2c},bits[]={10,5,31,31};
 for(unsigned i=0;i<4;i++){r[offs[i]/4]^=1U<<bits[i];assert(lya_dsi0_pctrl_prepare(&p.hw)==-EBUSY && root.gets==1);r[offs[i]/4]^=1U<<bits[i];}
 p.parent_pinned=false;root.error=-EAGAIN;assert(lya_dsi0_pctrl_prepare(&p.hw)==-EAGAIN && !p.parent_pinned);root.error=0;
 health=-EIO;assert(lya_dsi0_pctrl_prepare(&p.hw)==-EIO);health=0;
 p.faulted=true;assert(!lya_dsi0_pctrl_rate(&p.hw,1660000000));p.faulted=false;
 unsigned count,pc[64]={0};struct fb f={.panel_info={.xres=1440,.pxl_clk_rate=320000000,.ldi={12,12,12}},.pctrl_base=(unsigned char*)pc};
 for(unsigned long rate=8000000;rate<=384000000;rate+=1000000){
  assert(!lya_boe_pctrl_stop_count(rate,&count));f.dss_vote_cmd.dss_pclk_pctrl_rate=rate;
  source0(&f);assert(pc[0x78/4]==count);pc[0x78/4]=~0U;source1(&f);assert(pc[0x78/4]==count);
 }
 assert(lya_boe_pctrl_stop_count(0,&count)==-ERANGE);
 assert(lya_boe_pctrl_stop_count(384000001,&count)==-ERANGE);
 assert(!lya_boe_pctrl_stop_count(80000000,&count) && count==10);
 assert(!lya_boe_pctrl_stop_count(83000000,&count) && count==10);
 assert(!lya_boe_pctrl_stop_count(96000000,&count) && count==12);
 g.base[2]=pc;d.pctrl=&p;selected=&d;d.state.held=7;p.clock=&root;p.held=true;
 pc[0x74/4]=0xa5;pc[0x7c/4]=0x5a;
 assert(!lya_dsi0_pctrl_initialize(&root,d.client) && pc[0x78/4]==10 && writes==1);
 assert(pc[0x74/4]==0xa5 && pc[0x7c/4]==0x5a);
 readiness=-EBUSY;assert(lya_dsi0_pctrl_initialize(&root,d.client)==-EBUSY && writes==1);readiness=0;
 d.state.off=true;assert(lya_dsi0_pctrl_initialize(&root,d.client)==-EIO && writes==1);d.state.off=false;
 assert(lya_dsi0_pctrl_initialize(&root,&d)==-EINVAL && writes==1);
 pc[0x78/4]=99;drop=1;assert(lya_dsi0_pctrl_initialize(&root,d.client)==-EIO && p.faulted && p.held && writes==2);
 drop=0;assert(lya_dsi0_pctrl_initialize(&root,d.client)==-EIO && writes==2);
 puts("ACK_DSI0_PCTRL_HOST_PASS source_formula_adoption_parent_pin_and_live_rate_checked");
}
'''
with tempfile.TemporaryDirectory() as td:
    p=Path(td);(p/'linux').mkdir()
    (p/'linux/errno.h').write_text('#include <asm-generic/errno.h>\n')
    (p/'linux/math64.h').write_text('#include <stdint.h>\nstatic inline uint64_t div64_u64(uint64_t a,uint64_t b){return a/b;}\n')
    (p/'t.c').write_text(code)
    subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-I',str(p),'-I',str(ROOT/'device/huawei/lya/ack/display'),str(p/'t.c'),'-o',str(p/'t')],check=True)
    subprocess.run([str(p/'t')],check=True)
