#!/usr/bin/env python3
"""Compare native BOE LDI fields with actual Huawei init_ldi implementations."""
from pathlib import Path
import re
import subprocess
import tempfile
from collect_lya_usb_reference import fdt_nodes
ROOT = Path(__file__).resolve().parents[1]
relative = 'drivers/video/fbdev/hisi/dss/hisi_dpe_utils_dssv501.c'
modern_root = ROOT / 'work/reference/huawei-lya-harmony4/dss-full-selected/Code_Opensource/kernel'
old_root = ROOT / 'work/kernel/source'


def block(text, start):
    begin = text.index(start)
    brace = text.index('{', begin)
    depth, end = 1, brace + 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[begin:end]


dt = fdt_nodes((ROOT / 'work/root-recovery-20261111/ufs-reference/live.dtb').read_bytes())
props = dt['/huawei,lcd_config/lcd_kit_laya_tugl_boe_r66451_6p39_1440plus_cmd']
for name, expected in {'panel-bpp':0, 'panel-bgr-fmt':0, 'panel-xres':1440,
                       'panel-yres':3120, 'panel-ifbc-type':9, 'panel-pxl-clk':320,
                       'panel-pxl-clk-div':3, 'h-front-porch':12, 'h-back-porch':12,
                       'h-pulse-width':12, 'v-front-porch':16, 'v-back-porch':60,
                       'v-pulse-width':28, 'ldi-hsync-plr':0, 'ldi-vsync-plr':0,
                       'ldi-pixel-clk-plr':0, 'ldi-data-en-plr':0}.items():
    assert int.from_bytes(props['lcd-kit,' + name], 'big') == expected, name
# The single-MIPI VESA3x dual-slice row selects the same pixel gate/division
# enums in both references; init_ldi_pxl_div below consumes that selected row.
for root in [modern_root, old_root]:
    text = (root / 'drivers/video/fbdev/hisi/dss/hisi_fb_panel.c').read_text()
    row = text[text.index('vesa3x_2pipe'):].split('}', 1)[0]
    for name in ['XRES_DIV_3', 'PXL0_DIV2_GT_EN_OPEN', 'PXL0_DIV4_GT_EN_CLOSE',
                 'PXL0_DIVCFG_2', 'PXL0_DSI_GT_EN_3']:
        assert name in row, (root, name)
registers = (ROOT / 'work/reference/huawei-lya-harmony4/dfc-selected/Code_Opensource/kernel/drivers/hisi/ap/platform/kirin980/soc_dss_interface.h').read_text()
defines = '\n'.join(x for x in registers.splitlines() if re.match(r'#define (LDI_\w+|DSS_LDI\w+_OFFSET|DSS_MCTRL_SYS_OFFSET|MCTL_DSI_MUX_SEL) ', x))
source = r'''
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include "lya-boe-ldi.h"
#define __iomem
#define DPU_FB_INFO(...) ((void)0)
#define DPU_FB_ERR(...) ((void)0)
#define DPU_FB_DEBUG(...) ((void)0)
#define HISI_FB_INFO(...) ((void)0)
#define HISI_FB_ERR(...) ((void)0)
#define HISI_FB_DEBUG(...) ((void)0)
#define PRIMARY_PANEL_IDX 0
#define EXTERNAL_PANEL_IDX 1
#define IFBC_TYPE_NONE 0
#define IFBC_TYPE_MAX 20
#define GLB_TP_SEL 0
#define g_fpga_flag 0
#define DSS_WIDTH(x) ((x)-1)
#define DSS_HEIGHT(x) ((x)-1)
struct dpu_panel_info {
    int ifbc_type;unsigned int xres,yres,bpp,bgr_fmt,pxl_clk_rate_div,dpi01_exchange_flag;
    uint64_t pxl_clk_rate;
    struct {unsigned int h_front_porch,h_back_porch,h_pulse_width,
        v_front_porch,v_back_porch,v_pulse_width,
        vsync_plr,hsync_plr,pixelclk_plr,data_en_plr,dpi0_overlap_size,dpi1_overlap_size;} ldi;
};
struct dpu_fb_data_type {struct dpu_panel_info panel_info;char *dss_base;int index,frame_update_flag;};
#define hisi_panel_info dpu_panel_info
#define hisi_fb_data_type dpu_fb_data_type
typedef struct {unsigned int x,y,w,h;} dss_rect_t;
static int is_dual_mipi_panel(struct dpu_fb_data_type *d) {(void)d;return 0;}
static int is_mipi_video_panel(struct dpu_fb_data_type *d) {(void)d;return 0;}
static int is_mipi_cmd_panel(struct dpu_fb_data_type *d) {(void)d;return 1;}
#define is_mipi_panel is_mipi_cmd_panel
#define is_dp_panel is_dual_mipi_panel
#define is_hisync_mode is_dual_mipi_panel
static void mipi_ifbc_get_rect(struct dpu_fb_data_type *d,dss_rect_t *r) {
    assert(d->panel_info.ifbc_type==9);r->w/=3;
}
static void init_wb_pkg_en(struct dpu_fb_data_type *d,bool fastboot) {(void)d;(void)fastboot;}
static void pipe_sw_ctrl(struct dpu_fb_data_type *d) {(void)d;}
static void dpufb_pipe_clk_updt_handler(struct dpu_fb_data_type *d,bool v) {(void)d;(void)v;}
static void dpufb_hisync_disp_sync_enable(struct dpu_fb_data_type *d) {(void)d;}
#define hisifb_pipe_clk_updt_handler dpufb_pipe_clk_updt_handler
#define hisifb_hisync_disp_sync_enable dpufb_hisync_disp_sync_enable
static const struct {unsigned int pxl0_div2_gt_en,pxl0_div4_gt_en,pxl0_divxcfg,pxl0_dsi_gt_en;}
 g_mipi_ifbc_division[1][10]={[0][9]={1,0,2,3}};
static void set_reg(char *p,uint32_t v,unsigned int w,unsigned int shift) {
    uint32_t mask=(w==32?~0U:(1U<<w)-1)<<shift;
    uint32_t *r=(uint32_t *)p;*r=(*r&~mask)|((v<<shift)&mask);
}
static void outp32(char *p,uint32_t v) {*(uint32_t *)p=v;}
struct model {unsigned int r[1024],staged[1024],writes,drop,reject_restore;};
static unsigned int rd(void *ctx,unsigned int off) {
    struct model *m=ctx;
    return off==0x24 || off==0x6c || !(m->r[0x6c/4]&1) ? m->r[off/4] : m->staged[off/4];
}
static void wr(void *ctx,unsigned int off,unsigned int v) {
    struct model *m=ctx;m->writes++;
    if(off==m->drop || (off==0x6c && !v && m->reject_restore))return;
    if(off==0x24 || off==0x6c)m->r[off/4]=v;
    else m->staged[off/4]=v;
}
static void latch(struct model *m) {
    for(unsigned int i=0;i<sizeof(lya_boe_ldi_fields)/sizeof(lya_boe_ldi_fields[0]);i++) {
        unsigned int off=lya_boe_ldi_fields[i].offset;
        if(off!=0x24)m->r[off/4]=m->staged[off/4];
    }
}
''' + defines + '\n'
for prefix, root in [('new_', modern_root), ('old_', old_root)]:
    text = (root / relative).read_text()
    code = block(text, 'static void init_ldi_pxl_div(') + '\n' + block(text, 'void init_ldi(')
    for name in ['init_ldi_pxl_div', 'init_ldi']:
        code = re.sub(r'\b' + name + r'\b', prefix + name, code)
    # EMUI9 compares an unsigned enum against zero; keep its code verbatim.
    source += '#pragma GCC diagnostic push\n#pragma GCC diagnostic ignored "-Wtype-limits"\n' + code + '\n#pragma GCC diagnostic pop\n'
source += r'''
static unsigned int a[0xc0000/4],b[0xc0000/4];
int main(void) {
    struct dpu_fb_data_type d={.panel_info={.xres=1440,.yres=3120,.ifbc_type=9,
        .pxl_clk_rate=320000000,.pxl_clk_rate_div=3,
        .ldi={.h_front_porch=12,.h_back_porch=12,.h_pulse_width=12,
            .v_front_porch=16,.v_back_porch=60,.v_pulse_width=28}}};
    d.dss_base=(char *)a;new_init_ldi(&d,false);
    d.dss_base=(char *)b;old_init_ldi(&d,false);
    struct model m={.drop=~0U};struct lya_dsc_io io={&m,rd,wr};
    for(unsigned int i=0;i<1024;i++)m.staged[i]=0xa5a5a5a5;
    assert(!lya_boe_ldi_initialize(&io));
    for(unsigned int i=0;i<sizeof(lya_boe_ldi_fields)/sizeof(lya_boe_ldi_fields[0]);i++) {
        const struct lya_dsc_field *f=&lya_boe_ldi_fields[i];
        assert((a[(DSS_LDI0_OFFSET+f->offset)/4]&f->mask)==f->value);
        assert((b[(DSS_LDI0_OFFSET+f->offset)/4]&f->mask)==f->value);
    }
    assert(lya_boe_ldi_check(&io,0)==-ENODEV && !m.r[0x6c/4]);
    latch(&m);assert(!lya_boe_ldi_check(&io,0));
    for(unsigned int i=0;i<sizeof(lya_boe_ldi_fields)/sizeof(lya_boe_ldi_fields[0]);i++) {
        const struct lya_dsc_field *f=&lya_boe_ldi_fields[i];
        if(f->offset==0x24)m.r[f->offset/4]^=f->mask & -f->mask;
        else m.staged[f->offset/4]^=f->mask & -f->mask;
        m.drop=f->offset;
        assert(lya_boe_ldi_initialize(&io)==-EIO);
        assert(!m.r[0x6c/4]);
        latch(&m);unsigned int bad=~0U;
        assert(lya_boe_ldi_check(&io,&bad)==-ENODEV && bad==f->offset);
        assert(!(m.r[0x24/4]&1));
        m.drop=~0U;assert(!lya_boe_ldi_initialize(&io));latch(&m);
    }
    unsigned int writes=m.writes;m.r[0x24/4]|=1;
    assert(lya_boe_ldi_initialize(&io)==-EBUSY && m.writes==writes);
    assert(lya_boe_ldi_initialize(0)==-EINVAL);
    m.r[0x24/4]&=~1U;m.drop=0x6c;
    assert(lya_boe_ldi_initialize(&io)==-EIO && !m.r[0x6c/4]);
    m.drop=~0U;m.reject_restore=1;
    assert(lya_boe_ldi_initialize(&io)==-EIO && m.r[0x6c/4]==1);
    assert(lya_boe_ldi_check(&io,0)==-EBUSY);
    puts("ACK_BOE_LDI_HOST_PASS fields=22 shadow_latch_and_restore_checked");
}
'''
with tempfile.TemporaryDirectory() as temporary:
    p = Path(temporary)
    (p / 'test.c').write_text(source)
    subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                    '-I', str(ROOT / 'device/huawei/lya/ack/display'), str(p / 'test.c'),
                    '-o', str(p / 'test')], check=True)
    subprocess.run([str(p / 'test')], check=True)
