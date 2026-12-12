#!/usr/bin/env python3
"""Exercise actual DSS CCF callbacks and register descriptors with modeled IO."""
from pathlib import Path
import subprocess
import json
import re
import tempfile
from inspect_ack_dss_clock_contract import MODERN, macro, address
ROOT=Path(__file__).resolve().parents[1]
s=(ROOT/'device/huawei/lya/ack/display/lya-dss-clocks.inc').read_text()
# Use independently pinned newer register definitions for every physical leaf.
m=(MODERN/'soc_media1_crg_interface.h').read_text()
a=(MODERN/'soc_sctrl_interface.h').read_text()
assert address(a,'SOC_SCTRL_SCPEREN4')==0x1b0
assert address(a,'SOC_SCTRL_SCPERCLKEN4')==0x1b8
assert address(a,'SOC_SCTRL_SCPERSTAT4')==0x1bc
assert macro(a,'SOC_SCTRL_SCPERCLKEN4_gt_clk_ppll0_media_START')==6
for bank in (0,1,2):
 for name,off in [('PEREN',0),('PERCLKEN',8),('PERSTAT',12)]:
  assert address(m,'SOC_MEDIA1_CRG_'+name+str(bank))==bank*16+off
assert address(m,'SOC_MEDIA1_CRG_CLKDIV9')==0x84
for field,bit in [('sc_gt_clk_edc0',7),('sc_gt_aclk_mmbuf',14),('sc_gt_pclk_mmbuf',15)]:
 assert macro(m,'SOC_MEDIA1_CRG_CLKDIV9_'+field+'_START')==bit
# Check all descriptors against the independently captured DT clock graph.
graph=json.loads((ROOT/'reports/ack-dss-clock-contract.json').read_text())['dependency_graph']
body=s[s.index('dm_fields[DM_COUNT] = {'):s.index('static int dm_config')]
rows=re.findall(r'\{(0x[0-9a-f]+|[0-9]+),(0x[0-9a-f]+|[0-9]+),(0x[0-9a-f]+|[0-9]+),([0-9]+)([^}]*)\}',body)
names=['clk_ppll0_media','aclk_disp_noc_subsys','aclk_dss','pclk_disp_noc_subsys','pclk_dss','clk_mmbuf_gt','clk_mmbuf','pclk_mmbuf_gt','pclk_mmbuf','clk_dss_axi_mm','pclk_mmbuf_cfg','clk_edc0_gt','clk_edc0']
assert len(rows)==len(names)
for name,row in zip(names,rows):
    start,latch,status,bit=map(lambda x:int(x,0),row[:4])
    node=graph[name];hiword='hiword' in node
    if hiword:
        assert [start,bit]==node['hisilicon,clkgate'] and latch==status==start
        assert row[4].strip()==',true'
    else:
        assert [start,1<<bit]==node['hisilicon,hi3xxx-clkgate'] and latch==start+8 and status==start+12
# Both actual source common-enable functions order MMBUF, AXI, PCLK.
for root in ('work/kernel/source','work/reference/huawei-lya-harmony4/dss-full-selected/Code_Opensource/kernel'):
    text=(ROOT/root/'drivers/video/fbdev/hisi/dss/hisi_dpe.c').read_text()
    common=text[text.index('int dpe_common_clk_enable('):text.index('int dpe_common_clk_enable(',0)+2000]
    fields=re.findall(r'clk_tmp\s*=\s*\w+->(dss_\w+);',common)[:3]
    assert fields==['dss_mmbuf_clk','dss_axi_clk','dss_pclk_dss_clk']
code=r'''
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
#define __iomem
#define container_of(p,t,m) ((t*)((char*)(p)-offsetof(t,m)))
struct clk_hw {int unused;};struct clk_parent_data {struct clk_hw *hw;};
struct clk {unsigned gets;int error;};
struct lya_dss_clocks;
struct lya_dss_power {void *media,*sctrl;struct lya_dss_clocks *clocks;struct {struct {bool held;}dss;}state;bool parents_held;};
static unsigned writes,delay_count;static bool drop;
static unsigned media[128],sctrl[128];
static unsigned readl(void *p){return *(unsigned*)p;}
static void writel(unsigned v,void *p){
 writes++;if(drop)return;
 unsigned *base=(p>=(void*)sctrl && p<(void*)(sctrl+128))?sctrl:media;
 unsigned off=(unsigned*)p-base;
 if(base==sctrl){assert(off==0x1b0/4);base[0x1b8/4]|=v;base[0x1bc/4]|=v;}
 else if(off==0x84/4){base[off]=(base[off]&~(v>>16))|(v&(v>>16));}
 else {assert(off==0 || off==0x10/4 || off==0x20/4);base[off+2]|=v;base[off+3]|=v;}
}
static void udelay(unsigned us){delay_count+=us;}
static int clk_prepare_enable(struct clk *c){if(c->error)return c->error;c->gets++;return 0;}
''' + s[s.index('enum { DM_PLL0'):s.index('static const struct clk_ops')] + r'''
int main(void){
 struct lya_dss_clocks d={.edc=(2<<6)|3,.mm=(4|(5<<10)),.mp=1};
 struct lya_dss_power p={.media=media,.sctrl=sctrl,.clocks=&d,.state={.dss={.held=true}},.parents_held=true};
 media[0x68/4]=d.edc;media[0x88/4]=d.mm&15;media[0x7c/4]=d.mm&0xfc00;media[0x78/4]=d.mp;
 struct clk root={0};
 for(unsigned i=0;i<DM_COUNT;i++){
  struct lya_dss_clock c={.id=i,.p=&p,.pin=&root};const struct lya_dss_clock_field *f=&dm_fields[i];
  unsigned *b=f->sctrl?sctrl:media;unsigned keep=1U<<30;
  b[f->latch/4]=keep;b[f->status/4]=keep;writes=0;
  unsigned before=root.gets;
  assert(!dm_prepare(&c.hw) && c.pinned && root.gets==before+1 && writes==1 && dm_gate(&c));
  assert((b[f->latch/4]&keep) && (b[f->status/4]&keep));
  assert(!dm_prepare(&c.hw) && root.gets==before+1 && writes==1); /* adoption no pulse */
  b[f->latch/4]&=~(1U<<f->bit);b[f->status/4]&=~(1U<<f->bit);
  drop=true;delay_count=0;
  assert(dm_prepare(&c.hw)==-ETIMEDOUT && d.faulted && c.pinned && delay_count==100);
  unsigned n=writes;assert(dm_prepare(&c.hw)==-EIO && writes==n);
  drop=false;d.faulted=false;
 }
 struct lya_dss_clock c={.p=&p,.pin=&root,.id=DM_MDIV};
 assert(dm_rate(&c.hw,1920000000)==320000000);
 c.id=DM_MPDIV;assert(dm_rate(&c.hw,320000000)==160000000);
 c.id=DM_EDIV;assert(dm_rate(&c.hw,1660000000)==415000000);
 media[0x68/4]^=1;assert(dm_prepare(&c.hw)==-ERANGE && !dm_rate(&c.hw,1660000000));media[0x68/4]^=1;
 media[0x88/4]^=1;assert(dm_prepare(&c.hw)==-ERANGE);media[0x88/4]^=1;
 media[0x7c/4]^=1U<<10;assert(dm_prepare(&c.hw)==-ERANGE);media[0x7c/4]^=1U<<10;
 media[0x78/4]^=1;assert(dm_prepare(&c.hw)==-ERANGE);media[0x78/4]^=1;
 root.error=-EAGAIN;assert(dm_prepare(&c.hw)==-EAGAIN && !c.pinned);root.error=0;
 p.parents_held=false;assert(dm_prepare(&c.hw)==-EIO);
 puts("ACK_DSS_CLOCKS_HOST_PASS gates_parent_pins_frozen_dividers_and_faults_checked");
}
'''
with tempfile.TemporaryDirectory() as td:
 p=Path(td);(p/'t.c').write_text(code)
 subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-Wno-missing-field-initializers',str(p/'t.c'),'-o',str(p/'t')],check=True)
 subprocess.run([str(p/'t')],check=True)
