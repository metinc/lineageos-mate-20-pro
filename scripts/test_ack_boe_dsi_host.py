#!/usr/bin/env python3
"""Compare source-owned BOE host fields against both Huawei implementations."""
from pathlib import Path
import re
import subprocess
import tempfile

from collect_lya_usb_reference import fdt_nodes

ROOT = Path(__file__).resolve().parents[1]
dt = ROOT / 'work/root-recovery-20261111/ufs-reference/live.dtb'
node = '/huawei,lcd_config/lcd_kit_laya_tugl_boe_r66451_6p39_1440plus_cmd'
properties = fdt_nodes(dt.read_bytes())[node]
for name, expected in {'panel-xres':1440, 'panel-yres':3120,
                       'panel-ifbc-type':9, 'panel-pxl-clk':320, 'panel-pxl-clk-div':3,
                       'h-pulse-width':12, 'h-back-porch':12, 'h-front-porch':12,
                       'v-pulse-width':28, 'v-back-porch':60, 'v-front-porch':16,
                       'mipi-vc':0, 'mipi-color-mode':5, 'mipi-burst-mode':0,
                       'mipi-non-continue-enable':1, 'mipi-phy-mode':0,
                       'mipi-lp11-flag':0}.items():
    assert int.from_bytes(properties['lcd-kit,' + name], 'big') == expected, name
# The working parser defaults absent hs_wr_to_time/eotp_disable_flag/version
# to zero; a new installed property must be reviewed before using this profile.
for name in ['mipi-hs-wr-to-time', 'mipi-eotp-disable-flag', 'mipi-dsi-version']:
    assert 'lcd-kit,' + name not in properties, name

relative = 'drivers/video/fbdev/hisi/dss/hisi_mipi_dsi_v501.c'
modern = (ROOT / 'work/reference/huawei-lya-harmony4/dss-full-selected/Code_Opensource/kernel' / relative).read_text()
old = (ROOT / 'work/kernel/source' / relative).read_text()


def block(text, start):
    begin = text.index(start)
    brace = text.index('{', begin)
    depth, end = 1, brace + 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[begin:end]


registers = (ROOT / 'work/reference/huawei-lya-harmony4/dfc-selected/Code_Opensource/kernel/drivers/hisi/ap/platform/kirin980/soc_dss_interface.h').read_text()
defines = '\n'.join(line for line in registers.splitlines() if re.match(r'#define (MIPIDSI_\w+_OFFSET|AUTO_ULPS_\w+|PHY_MODE) ', line))
source = r'''
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "lya-boe-dsi-host.h"
#define __iomem
#define DPU_FB_INFO(...) ((void)0)
#define DPU_FB_ERR(...) ((void)0)
#define HISI_FB_INFO(...) ((void)0)
#define HISI_FB_ERR(...) ((void)0)
#define dpu_check_and_return(c,r,...) do {if(c)return (r);} while(0)
#define DPHY_MODE 0
#define CPHY_MODE 1
#define MIPI_DISABLE_LP11 2
#define DSI_1_2_VERSION 1
#define IFBC_TYPE_NONE 0
#define IFBC_TYPE_VESA3X_SINGLE 7
#define IFBC_TYPE_VESA3X_DUAL 9
#define DSI_BURST_SYNC_PULSES_1 2
#define g_fpga_flag 0
#define DEFAULT_MAX_TX_ESC_CLK 10000000
static uint32_t round1(uint64_t a,uint64_t b) {return (a+b-1)/b;}
#define ROUND1 round1
struct dpu_panel_info {
    unsigned int xres,yres,ifbc_type,pxl_clk_rate_div;
    uint64_t pxl_clk_rate;
    struct {unsigned int vc,color_mode,lp11_flag,dsi_version,burst_mode,phy_mode,
        hs_wr_to_time,max_tx_esc_clk,eotp_disable_flag,non_continue_en;} mipi;
    struct {unsigned int data_en_plr,vsync_plr,hsync_plr,h_pulse_width,h_back_porch,
        h_front_porch,v_pulse_width,v_back_porch,v_front_porch;} ldi;
    struct {unsigned int clk_lane_lp2hs_time,clk_lane_hs2lp_time,
        data_lane_lp2hs_time,data_lane_hs2lp_time,phy_stop_wait_time;
        uint64_t lane_byte_clk,lane_word_clk;} dsi_phy_ctrl;
};
struct dpu_fb_data_type {struct dpu_panel_info panel_info;int index;};
#define hisi_panel_info dpu_panel_info
#define hisi_fb_data_type dpu_fb_data_type
typedef struct {unsigned int x,y,w,h;} dss_rect_t;
static int is_mipi_cmd_panel(struct dpu_fb_data_type *d) {(void)d;return 1;}
static int is_mipi_video_panel(struct dpu_fb_data_type *d) {(void)d;return 0;}
static int is_dual_mipi_panel(struct dpu_fb_data_type *d) {(void)d;return 0;}
static int is_ifbc_vesa_panel(struct dpu_fb_data_type *d) {(void)d;return 1;}
static void pctrl_dphytx_stopcnt_config(struct dpu_fb_data_type *d) {(void)d;}
static void mipi_ifbc_get_rect(struct dpu_fb_data_type *d,dss_rect_t *r) {
    assert(d->panel_info.ifbc_type==9);r->w/=3;
}
static void _mipi_set_overlap_size(struct dpu_fb_data_type *d,char *base,dss_rect_t *r) {
    (void)d;(void)base;(void)r;
}
static void get_dsi_dphy_ctrl(struct dpu_fb_data_type *d,void *unused) {(void)d;(void)unused;}
#define get_dsi_cphy_ctrl get_dsi_dphy_ctrl
static void mipi_dsi_phy_config(struct dpu_fb_data_type *d,char *b,struct dpu_panel_info *p) {
    (void)d;(void)b;(void)p;
}
static void set_reg(char *p,uint32_t value,unsigned int width,unsigned int shift) {
    uint32_t mask=(width==32?~0U:(1U<<width)-1)<<shift;
    uint32_t *r=(uint32_t *)p;*r=(*r&~mask)|((value<<shift)&mask);
}
struct model {uint32_t r[64];unsigned int writes,drop;};
static unsigned int rd(void *ctx,unsigned int off) {return ((struct model *)ctx)->r[off/4];}
static void wr(void *ctx,unsigned int off,unsigned int v) {
    struct model *m=ctx;m->writes++;if(off!=m->drop)m->r[off/4]=v;
}
static void delay(void *ctx,unsigned int us) {(void)ctx;(void)us;}
''' + defines + '\n'
source += block(modern, 'static uint32_t mipi_pixel_clk(') + '\n'
for name in ['mipi_dsi_config_dpi_interface', 'mipi_dsi_video_mode_config',
             'mipi_dsi_horizontal_timing_config', 'mipi_dsi_vfp_vsync_config',
             'mipi_dsi_phy_timing_config', 'mipi_dsi_auto_ulps_config']:
    source += block(modern, 'static void ' + name + '(') + '\n'
# Keep real init control flow, with PHY-only helpers stubbed above. Its memset
# is removed because this test supplies the already verified PHY calculation.
init = block(modern, 'void mipi_init(')
init = init.replace('memset(&(pinfo->dsi_phy_ctrl), 0, sizeof(pinfo->dsi_phy_ctrl));', '')
source += init + '\n'
# EMUI9's host block is inline after its PHY setup; extract it verbatim.
body = block(old, 'void mipi_init(')
body = body[body.index('/*************************Configure the PHY end'):]
source += r'''
static void old_host(struct dpu_fb_data_type *hisifd,char *mipi_dsi_base) {
    struct dpu_panel_info *pinfo=&hisifd->panel_info;
    dss_rect_t rect={.w=480,.h=3120};
    uint32_t hsa_time,hbp_time,hline_time,auto_ulps_enter_delay,twakeup_cnt,twakeup_clk_div;
    uint64_t pixel_clk;
''' + body + '\n'
for prefix, text in [('new_', modern), ('old_', old)]:
    source += block(text, 'static int mipi_dsi_on_sub2(').replace('mipi_dsi_on_sub2(', prefix + 'mipi_dsi_on_sub2(') + '\n'
source += r'''
int main(void) {
    for(unsigned int rate=480;rate<=500;rate+=20) {
        struct lya_boe_dphy_profile phy;struct lya_boe_dsi_host_profile p;
        assert(!lya_boe_dphy_calculate(rate,&phy));
        assert(!lya_boe_dsi_host_calculate(rate,&p));
        struct dpu_fb_data_type d={.panel_info={.xres=1440,.yres=3120,
            .ifbc_type=9,.pxl_clk_rate_div=3,.pxl_clk_rate=320000000,
            .mipi={.color_mode=5,.max_tx_esc_clk=10000000},
            .ldi={.h_pulse_width=12,.h_back_porch=12,.h_front_porch=12,
                .v_pulse_width=28,.v_back_porch=60,.v_front_porch=16}}};
        d.panel_info.dsi_phy_ctrl.lane_byte_clk=phy.lane_byte_clk;
        uint32_t a[64]={0},b[64]={0};
        mipi_init(&d,(char *)a);old_host(&d,(char *)b);
        assert(!new_mipi_dsi_on_sub2(&d,(char *)a));
        assert(!old_mipi_dsi_on_sub2(&d,(char *)b));
        struct model m={.drop=~0U};m.r[0]=0x01201210;
        struct lya_dsi_io io={&m,rd,wr,delay};
        assert(!lya_boe_dsi_host_configure(&io,rate,0));
        for(unsigned int i=0;i<21;i++) {
            struct lya_dsi_host_field f=p.fields[i];
            assert((a[f.offset/4]&f.mask)==f.value);
            assert((b[f.offset/4]&f.mask)==f.value);
        }
        assert(!lya_boe_dsi_host_check(&io,&p,0));
        assert(!lya_boe_dsi_host_configure(&io,rate,1));
        for(unsigned int i=0;i<21;i++)assert(!(m.r[p.fields[i].offset/4]&p.fields[i].mask));
        assert(!lya_boe_dsi_host_configure(&io,rate,0));
        assert(!lya_boe_dsi_host_check(&io,&p,0));
        for(unsigned int i=0;i<21;i++) {
            struct lya_dsi_host_field f=p.fields[i];
            m.r[f.offset/4]^=f.mask & -f.mask;m.drop=f.offset;
            assert(lya_boe_dsi_host_configure(&io,rate,0)==-EIO);
            unsigned int bad=~0U;
            assert(lya_boe_dsi_host_check(&io,&p,&bad)==-ENODEV && bad==f.offset);
            assert(!m.r[1] && !m.r[0xa0/4] && !m.r[0x94/4]);
            m.drop=~0U;assert(!lya_boe_dsi_host_configure(&io,rate,0));
        }
        unsigned int writes=m.writes;
        m.r[1]=1;assert(lya_boe_dsi_host_configure(&io,rate,0)==-EBUSY && m.writes==writes);
        m.r[1]=0;m.r[0xa0/4]=15;
        assert(lya_boe_dsi_host_configure(&io,rate,0)==-EBUSY && m.writes==writes);
        m.r[0xa0/4]=0;m.r[0x94/4]=3;
        assert(lya_boe_dsi_host_configure(&io,rate,0)==-EBUSY && m.writes==writes);
        assert(lya_boe_dsi_host_configure(&io,501,0)==-EINVAL && m.writes==writes);
        printf("BOE_DSI_HOST rate=%u fields=21 hline=%u\n",rate,p.fields[10].value);
    }
    puts("ACK_BOE_DSI_HOST_PASS");
}
'''
with tempfile.TemporaryDirectory() as temporary:
    p = Path(temporary)
    (p / 'test.c').write_text(source)
    subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                    '-I', str(ROOT / 'device/huawei/lya/ack/display'), str(p / 'test.c'),
                    '-o', str(p / 'test')], check=True)
    subprocess.run([str(p / 'test')], check=True)
