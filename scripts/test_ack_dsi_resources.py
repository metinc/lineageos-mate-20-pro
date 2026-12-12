#!/usr/bin/env python3
"""Compare resource transition order with actual Huawei DSI on/off functions."""
from pathlib import Path
import re
import subprocess
import tempfile
from inspect_ack_dss_clock_contract import MODERN, macro, address
ROOT = Path(__file__).resolve().parents[1]
relative = 'drivers/video/fbdev/hisi/dss/hisi_mipi_dsi_v501.c'
roots = [ROOT / 'work/reference/huawei-lya-harmony4/dss-full-selected/Code_Opensource/kernel',
         ROOT / 'work/kernel/source']
header = (MODERN / 'soc_crgperiph_interface.h').read_text()
for op, expected in [('PERRSTEN',0x84), ('PERRSTDIS',0x88), ('PERRSTSTAT',0x8c)]:
    assert address(header, 'SOC_CRGPERIPH_' + op + '3') == expected
    assert macro(header, 'SOC_CRGPERIPH_' + op + '3_ip_prst_dsi0_START') == 28


def block(text, start):
    begin = text.index(start)
    brace = text.index('{', begin)
    depth, end = 1, brace + 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[begin:end]


source = r'''
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include "lya-dsi-resources-core.h"
#define __iomem
#define PRIMARY_PANEL_IDX 0
#define EXTERNAL_PANEL_IDX 1
#define LCD_INIT_POWER_ON 1
#define LCD_UNINIT_MIPI_HS_SEND_SEQUENCE 0
#define PERRSTEN3 0x84
#define PERRSTDIS3 0x88
#define HISI_FB_DEBUG(...) ((void)0)
#define HISI_FB_ERR(...) ((void)0)
#define DPU_FB_DEBUG(...) ((void)0)
static void fake_log(const char *format, ...) {(void)format;}
#define DPU_FB_ERR(...) fake_log(__VA_ARGS__)
#define dpu_check_and_return(c,r,...) do {if(c)return (r);} while(0)
struct model {
 unsigned int r[64],trace[32],n,reads,us,leases[3],writes,quiet_calls;
 int ready,quiet_error,hold_error,put_error,drop_gate,stuck_reset;
};
static struct model m;
static unsigned int rd(void *ctx,unsigned int off) {
 struct model *p=ctx;p->reads++;assert(off<256);return p->r[off/4];
}
static void wr(void *ctx,unsigned int off,unsigned int v) {
 struct model *p=ctx;assert(v==(1U<<28));p->writes++;assert(p->n<32);
 assert(off==0x84 || off==0x88);p->trace[p->n++]=off==0x88?1:2;
 if(p->stuck_reset)return;
 if(off==0x84)p->r[0x8c/4]|=v;else p->r[0x8c/4]&=~v;
}
static void gate(struct model *p,unsigned int id,int on) {
 const struct lya_dsi_leaf *f=&lya_dsi_leaves[id];
 if(p->drop_gate==(int)id)return;
 if(on){p->r[f->latch/4]|=f->mask;p->r[f->status/4]|=f->mask;}
 else {p->r[f->latch/4]&=~f->mask;p->r[f->status/4]&=~f->mask;}
}
static int hold(void *ctx,unsigned int id,int adopt) {
 struct model *p=ctx;assert(id<3 && p->n<32);p->trace[p->n++]=(adopt?30:10)+id;
 p->leases[id]++;
 if(p->hold_error==(int)id)return -EIO;
 if(!adopt)gate(p,id,1);
 return 0;
}
static int put(void *ctx,unsigned int id) {
 struct model *p=ctx;assert(id<3 && p->n<32 && p->leases[id]);p->trace[p->n++]=20+id;
 if(p->put_error==(int)id)return -EIO;
 p->leases[id]--;gate(p,id,0);return 0;
}
static int guard(void *ctx) {return ((struct model *)ctx)->ready?0:-EAGAIN;}
static int quiet(void *ctx) {
 struct model *p=ctx;
 for(unsigned int i=0;i<3;i++)assert(p->r[lya_dsi_leaves[i].status/4]&lya_dsi_leaves[i].mask);
 p->quiet_calls++;return p->quiet_error;
}
static void delay(void *ctx,unsigned int us) {((struct model *)ctx)->us+=us;}
static void reset_model(int on) {
 m=(struct model){.ready=1,.hold_error=-1,.put_error=-1,.drop_gate=-1};
 m.r[0x38/4]=m.r[0x3c/4]=0xc0000000;
 m.r[0x58/4]=m.r[0x5c/4]=0x20000000;
 m.r[0x8c/4]=0x20000000|(on?0:1U<<28);
 if(on)for(unsigned int i=0;i<3;i++)gate(&m,i,1);
}
struct clk {unsigned int id;};
struct dpu_fb_data_type {
 int index;struct clk *dss_dphy0_ref_clk,*dss_dphy0_cfg_clk,*dss_pclk_dsi0_clk;
 struct clk *dss_dphy1_ref_clk,*dss_dphy1_cfg_clk,*dss_pclk_dsi1_clk;
 char *peri_crg_base,*mipi_dsi0_base,*mipi_dsi1_base;
 struct {int lcd_init_step,lcd_uninit_step,lcd_uninit_step_support;} panel_info;
};
#define hisi_fb_data_type dpu_fb_data_type
struct platform_device {struct dpu_fb_data_type *data;};
static void *platform_get_drvdata(struct platform_device *p) {return p->data;}
static int clk_prepare(struct clk *c) {(void)c;return 0;}
static int clk_enable(struct clk *c) {return hold(&m,c->id,0);}
static void clk_disable(struct clk *c) {assert(!put(&m,c->id));}
static void clk_unprepare(struct clk *c) {(void)c;}
static void outp32(char *p,unsigned int v) {wr(&m,(unsigned int)(p-(char *)m.r),v);}
static int is_dual_mipi_panel(struct dpu_fb_data_type *d) {(void)d;return 0;}
static int mipi_dsi_dphy_on_fpga(struct dpu_fb_data_type *d) {(void)d;return 0;}
#define mipi_dsi_dphy_off_fpga mipi_dsi_dphy_on_fpga
static int panel_next_on(struct platform_device *p) {(void)p;return 0;}
#define panel_next_off panel_next_on
static int panel_next_bypass_powerdown_ulps_support(struct platform_device *p) {(void)p;return 0;}
static int mipi_dsi_on_sub1(struct dpu_fb_data_type *d,char *b) {(void)d;(void)b;return 0;}
#define mipi_dsi_on_sub2 mipi_dsi_on_sub1
#define mipi_dsi_off_sub mipi_dsi_on_sub1
static int mipi_dsi_ulps_cfg(struct dpu_fb_data_type *d,int on) {(void)d;(void)on;return 0;}
'''
for prefix, root in zip(['new_', 'old_'], roots):
    text = (root / relative).read_text()
    code = block(text, 'static bool is_clk_enable(') + '\n' if prefix == 'new_' else ''
    code += '\n'.join(block(text, 'int ' + n + '(') for n in
                      ['mipi_dsi_clk_enable', 'mipi_dsi_clk_disable', 'mipi_dsi_on', 'mipi_dsi_off'])
    for name in ['mipi_dsi_clk_enable', 'mipi_dsi_clk_disable', 'mipi_dsi_on', 'mipi_dsi_off']:
        code = re.sub(r'\b' + name + r'\b', prefix + name, code)
    # Preserve the old source's conditional indentation verbatim.
    source += '#pragma GCC diagnostic push\n#pragma GCC diagnostic ignored "-Wmisleading-indentation"\n' + code + '\n#pragma GCC diagnostic pop\n'
leaf_checks = ''
for i, (bank, name) in enumerate([(3, 'clk_txdphy0_ref'), (3, 'clk_txdphy0_cfg'), (5, 'pclk_dsi0')]):
    latch = address(header, f'SOC_CRGPERIPH_PERCLKEN{bank}')
    status = address(header, f'SOC_CRGPERIPH_PERSTAT{bank}')
    bit = macro(header, f'SOC_CRGPERIPH_PEREN{bank}_gt_{name}_START')
    leaf_checks += f'assert(lya_dsi_leaves[{i}].latch=={latch} && lya_dsi_leaves[{i}].status=={status} && lya_dsi_leaves[{i}].mask==(1U<<{bit}));\n'
source += 'int main(void) {\n' + leaf_checks + r'''
 struct lya_dsi_resource_io io={&m,rd,wr,hold,put,guard,quiet,delay};
 struct lya_dsi_resource_state state={.off=1};
 static const unsigned int on_order[]={1,10,11,12},off_order[]={20,21,22,2};
 struct clk clocks[3]={{0},{1},{2}};
 struct dpu_fb_data_type fb={.dss_dphy0_ref_clk=&clocks[0],.dss_dphy0_cfg_clk=&clocks[1],
  .dss_pclk_dsi0_clk=&clocks[2],.peri_crg_base=(char *)m.r};
 struct platform_device dev={&fb};
 for(unsigned int mode=0;mode<3;mode++) {
  reset_model(0);state=(struct lya_dsi_resource_state){.off=1};
  int ret=mode==0?new_mipi_dsi_on(&dev):mode==1?old_mipi_dsi_on(&dev):lya_dsi_resources_on(&io,&state);
  assert(!ret && m.n==4 && !memcmp(m.trace,on_order,sizeof(on_order)));
  m.n=0;
  ret=mode==0?new_mipi_dsi_off(&dev):mode==1?old_mipi_dsi_off(&dev):lya_dsi_resources_off(&io,&state);
  assert(!ret && m.n==4 && !memcmp(m.trace,off_order,sizeof(off_order)));
  assert(m.r[0x38/4]==0xc0000000 && m.r[0x3c/4]==0xc0000000);
  assert(m.r[0x58/4]==0x20000000 && m.r[0x5c/4]==0x20000000);
  assert(m.r[0x8c/4]==0x30000000);
 }
 reset_model(1);state=(struct lya_dsi_resource_state){0};
 assert(!lya_dsi_resources_adopt(&io,&state) && state.held==7 && !m.writes && m.n==3);
 assert(m.trace[0]==30 && m.trace[1]==31 && m.trace[2]==32);
 assert(!lya_dsi_resources_off(&io,&state) && state.off && !state.held);
 assert(!lya_dsi_resources_on(&io,&state) && !state.off && state.held==7);
 for(unsigned int id=0;id<3;id++) {
  reset_model(0);state=(struct lya_dsi_resource_state){.off=1};m.drop_gate=id;
  assert(lya_dsi_resources_on(&io,&state)==-ETIMEDOUT && state.faulted && m.us==100);
  unsigned int writes=m.writes,reads=m.reads;
  assert(lya_dsi_resources_on(&io,&state)==-EIO && m.writes==writes && m.reads==reads);
  reset_model(1);state=(struct lya_dsi_resource_state){0};
  assert(!lya_dsi_resources_adopt(&io,&state));m.n=0;m.put_error=id;
  assert(lya_dsi_resources_off(&io,&state)==-EIO && state.faulted && !m.writes);
  assert(state.held&(1U<<id));
  reset_model(1);state=(struct lya_dsi_resource_state){0};m.hold_error=id;
  assert(lya_dsi_resources_adopt(&io,&state)==-EIO && state.faulted && state.held&(1U<<id));
 }
 reset_model(0);state=(struct lya_dsi_resource_state){.off=1};m.stuck_reset=1;
 assert(lya_dsi_resources_on(&io,&state)==-ETIMEDOUT && state.faulted && !state.held && m.n==1);
 reset_model(1);state=(struct lya_dsi_resource_state){0};m.ready=0;
 assert(lya_dsi_resources_adopt(&io,&state)==-EAGAIN && !m.reads && !m.n);
 m.ready=1;m.quiet_error=-EBUSY;
 assert(lya_dsi_resources_adopt(&io,&state)==-EBUSY && !m.n);
 m.quiet_error=0;assert(!lya_dsi_resources_adopt(&io,&state));m.n=0;
 gate(&m,LYA_DSI_PCLK,0);unsigned int quiet_calls=m.quiet_calls;
 assert(lya_dsi_resources_off(&io,&state)==-ETIMEDOUT && state.faulted && m.quiet_calls==quiet_calls && !m.n);
 puts("ACK_DSI_RESOURCES_HOST_PASS Huawei_reset_clock_order_and_fault_pinning_checked");
}
'''
with tempfile.TemporaryDirectory() as temporary:
    p = Path(temporary)
    (p / 'test.c').write_text(source)
    subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                    '-I', str(ROOT / 'device/huawei/lya/ack/display'), str(p / 'test.c'),
                    '-o', str(p / 'test')], check=True)
    subprocess.run([str(p / 'test')], check=True)
