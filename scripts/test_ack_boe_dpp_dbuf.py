#!/usr/bin/env python3
"""Compare native DPP/DBUF initialization with actual Huawei primary paths."""
from pathlib import Path
import re
import subprocess
import tempfile
from collect_lya_usb_reference import fdt_nodes
ROOT = Path(__file__).resolve().parents[1]
relative = 'drivers/video/fbdev/hisi/dss/hisi_dpe_utils_dssv501.c'
roots = [ROOT / 'work/reference/huawei-lya-harmony4/dss-full-selected/Code_Opensource/kernel',
         ROOT / 'work/kernel/source']


def block(text, start):
    begin = text.index(start)
    brace = text.index('{', begin)
    depth, end = 1, brace + 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[begin:end]


props = fdt_nodes((ROOT / 'work/root-recovery-20261111/ufs-reference/live.dtb').read_bytes())[
    '/huawei,lcd_config/lcd_kit_laya_tugl_boe_r66451_6p39_1440plus_cmd']
for name, expected in {'panel-xres':1440, 'panel-yres':3120, 'panel-pxl-clk':320,
                       'panel-pxl-clk-div':3, 'h-pulse-width':12, 'h-back-porch':12,
                       'h-front-porch':12, 'v-pulse-width':28, 'v-back-porch':60,
                       'v-front-porch':16}.items():
    assert int.from_bytes(props['lcd-kit,' + name], 'big') == expected, name
registers = (ROOT / 'work/reference/huawei-lya-harmony4/dfc-selected/Code_Opensource/kernel/drivers/hisi/ap/platform/kirin980/soc_dss_interface.h').read_text()
defines = '\n'.join(x for x in registers.splitlines() if re.match(
    r'#define (DBUF\w+|DSS_DBUF\w+_OFFSET|DSS_DPP_OFFSET|DPP_IMG_SIZE_\w+|BITS_PER_BYTE|RES_1440P|RES_4K_PHONE|DFS_TIME\w*|GET_FLUX_REQ_\w+)(?:\(| )', x))
source = r'''
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "lya-boe-dpp-dbuf.h"
#define __iomem
#define DPU_FB_INFO(...) ((void)0)
#define DPU_FB_ERR(...) ((void)0)
#define DPU_FB_DEBUG(...) ((void)0)
#define HISI_FB_INFO(...) ((void)0)
#define HISI_FB_ERR(...) ((void)0)
#define HISI_FB_DEBUG(...) ((void)0)
#define PRIMARY_PANEL_IDX 0
#define EXTERNAL_PANEL_IDX 1
#define HISI_DSS_SUPPORT_DPP_MODULE_BIT(x) 1
#define DPP_MODULE_DBUF 1
#define g_fpga_flag 0
#define DSS_WIDTH(x) ((x)-1)
#define DSS_HEIGHT(x) ((x)-1)
struct dpu_panel_info {
    unsigned int xres,yres,pxl_clk_rate_div;uint64_t pxl_clk_rate;
    struct {unsigned int h_pulse_width,h_back_porch,h_front_porch,
        v_pulse_width,v_back_porch,v_front_porch;} ldi;
};
struct dpu_fb_data_type {struct dpu_panel_info panel_info;char *dss_base;int index;};
#define hisi_panel_info dpu_panel_info
#define hisi_fb_data_type dpu_fb_data_type
static void outp32(char *p,uint32_t v) {*(uint32_t *)p=v;}
struct model {
    unsigned int active[0x80000/4],programmed[0x80000/4],writes,reads,drop,restore_drop;
    unsigned int resources,drained;
};
static unsigned int rd(void *ctx,unsigned int off) {
    struct model *m=ctx;assert(off<0x80000 && !(off&3));m->reads++;
    if(off==0x70000 || off==0x6d050)return m->active[off/4];
    unsigned int view=off>=0x70000 && off<0x70100?0x70000:off>=0x6d000 && off<0x6d100?0x6d050:0;
    return view && (m->active[view/4]&1)?m->programmed[off/4]:m->active[off/4];
}
static void wr(void *ctx,unsigned int off,unsigned int v) {
    struct model *m=ctx;assert(off<0x80000 && !(off&3));m->writes++;
    if(off==m->drop || (off==m->restore_drop && !(v&1)))return;
    if(off==0x70000 || off==0x6d050)m->active[off/4]=v;
    else m->programmed[off/4]=v;
}
static int guard(void *ctx) {
    struct model *m=ctx;return m->resources && m->drained?0:-EAGAIN;
}
static void reset(struct model *m) {
    memset(m,0,sizeof(*m));m->resources=m->drained=1;m->drop=m->restore_drop=~0U;
    for(unsigned int i=0;i<0x80000/4;i++)m->active[i]=m->programmed[i]=0xa5a5a5a5;
    m->active[0x70000/4]=m->active[0x6d050/4]=m->active[0x7d024/4]=0;
}
static void latch(struct model *m) {
    for(unsigned int i=0;i<sizeof(lya_boe_dpp_dbuf_fields)/sizeof(lya_boe_dpp_dbuf_fields[0]);i++) {
        unsigned int off=lya_boe_dpp_dbuf_fields[i].offset;
        m->active[off/4]=m->programmed[off/4];
    }
}
''' + defines + '\n'
for prefix, root in zip(['new_', 'old_'], roots):
    text = (root / relative).read_text()
    for name in ['init_dpp', 'init_dbuf', 'deinit_dbuf']:
        source += block(text, 'void ' + name + '(').replace(name + '(', prefix + name + '(') + '\n'
source += r'''
static unsigned int a[0x80000/4],b[0x80000/4];static struct model m;
int main(void) {
    struct dpu_fb_data_type d={.panel_info={.xres=1440,.yres=3120,
        .pxl_clk_rate=320000000,.pxl_clk_rate_div=3,
        .ldi={.h_front_porch=12,.h_back_porch=12,.h_pulse_width=12,
            .v_front_porch=16,.v_back_porch=60,.v_pulse_width=28}}};
    d.dss_base=(char *)a;new_init_dpp(&d);new_init_dbuf(&d);
    d.dss_base=(char *)b;old_init_dpp(&d);old_init_dbuf(&d);
    struct lya_pipeline_io io={&m,rd,wr,guard};struct lya_pipeline_state s={0};
    reset(&m);assert(!lya_boe_dpp_dbuf_initialize(&io,&s) && s.staged && !s.faulted);
    for(unsigned int i=0;i<sizeof(lya_boe_dpp_dbuf_fields)/sizeof(lya_boe_dpp_dbuf_fields[0]);i++) {
        const struct lya_pipeline_field *f=&lya_boe_dpp_dbuf_fields[i];
        assert(a[f->offset/4]==f->value && b[f->offset/4]==f->value);
        assert(m.programmed[f->offset/4]==f->value);
    }
    assert(!m.active[0x70000/4] && !m.active[0x6d050/4]);
    struct lya_pipeline_state probe=s;
    assert(lya_boe_dpp_dbuf_check_active(&io,&probe,0)==-EIO && probe.faulted);
    latch(&m);assert(!lya_boe_dpp_dbuf_check_active(&io,&s,0) && !s.staged && !s.faulted);
    /* Huawei panel-off masks DFS, rather than clearing FIFO/clock fields. */
    d.dss_base=(char *)a;new_deinit_dbuf(&d);
    d.dss_base=(char *)b;old_deinit_dbuf(&d);
    assert(a[0x6d0b4/4]==15 && b[0x6d0b4/4]==15);
    for(unsigned int i=0;i<sizeof(lya_boe_dpp_dbuf_fields)/sizeof(lya_boe_dpp_dbuf_fields[0]);i++) {
        const struct lya_pipeline_field *f=&lya_boe_dpp_dbuf_fields[i];
        if(f->offset!=0x6d0b4)assert(a[f->offset/4]==f->value && b[f->offset/4]==f->value);
        reset(&m);m.drop=f->offset;s=(struct lya_pipeline_state){0};
        assert(lya_boe_dpp_dbuf_initialize(&io,&s)==-EIO && s.faulted && s.staged);
        assert(!m.active[0x70000/4] && !m.active[0x6d050/4]);
        unsigned int reads=m.reads,writes=m.writes;
        assert(lya_boe_dpp_dbuf_initialize(&io,&s)==-EIO && m.reads==reads && m.writes==writes);
    }
    for(unsigned int i=0;i<2;i++) {
        unsigned int off=i?0x70000:0x6d050;
        reset(&m);m.drop=off;s=(struct lya_pipeline_state){0};
        assert(lya_boe_dpp_dbuf_initialize(&io,&s)==-EIO && s.faulted);
        assert(!m.active[0x70000/4] && !m.active[0x6d050/4]);
        reset(&m);m.restore_drop=off;s=(struct lya_pipeline_state){0};
        assert(lya_boe_dpp_dbuf_initialize(&io,&s)==-EIO && s.faulted);
    }
    for(unsigned int i=0;i<5;i++) {
        reset(&m);s=(struct lya_pipeline_state){0};
        if(i==0)m.resources=0;
        if(i==1)m.drained=0;
        if(i==2)m.active[0x7d024/4]=1;
        if(i==3)m.active[0x70000/4]=1;
        if(i==4)m.active[0x6d050/4]=1;
        assert(lya_boe_dpp_dbuf_initialize(&io,&s)==(i<2?-EAGAIN:-EBUSY) && !m.writes && !s.staged);
        if(i<2)assert(!m.reads);
    }
    puts("ACK_BOE_DPP_DBUF_HOST_PASS fields=16 readiness_shadow_latch_faults_checked");
}
'''
with tempfile.TemporaryDirectory() as temporary:
    p = Path(temporary)
    (p / 'test.c').write_text(source)
    subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                    '-I', str(ROOT / 'device/huawei/lya/ack/display'), str(p / 'test.c'),
                    '-o', str(p / 'test')], check=True)
    subprocess.run([str(p / 'test')], check=True)
