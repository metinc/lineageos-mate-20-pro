#!/usr/bin/env python3
"""Compare native DSC programming with real Huawei 4.14/4.9 callbacks."""
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
MODERN = ROOT / 'work/reference/huawei-lya-harmony4'
DSS = 'Code_Opensource/kernel/drivers/video/fbdev/hisi/dss/hisi_dpe_utils_dssv501.c'
UTILS = 'Code_Opensource/kernel/drivers/devkit/lcdkit/lcdkit3.0/kernel/hisi/src/lcd_kit_utils.c'


def block(text, start):
    begin = text.index(start)
    brace = text.index('{', begin)
    depth, end = 1, brace + 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[begin:end]


modern = block((MODERN / 'dss-full-selected' / DSS).read_text(), 'static void init_dsc(')
old = block((ROOT / 'work/kernel/source/drivers/video/fbdev/hisi/dss/hisi_dpe_utils_dssv501.c').read_text(), 'static void init_dsc(')
modern_config = block((MODERN / 'panel-selected' / UTILS).read_text(), 'static void lcd_kit_vesa3_config(')
old_config = block((ROOT / 'work/kernel/source/drivers/devkit/lcdkit/lcdkit3.0/kernel/hisi/src/lcd_kit_utils.c').read_text(), 'static void lcd_kit_vesa3x_dual(')
fields = sorted(set(re.findall(r'(?:dsc->|vesa_dsc\.)(\w+)', modern + old + modern_config + old_config)))
registers = (MODERN / 'dfc-selected/Code_Opensource/kernel/drivers/hisi/ap/platform/kirin980/soc_dss_interface.h').read_text()
defines = '\n'.join(line for line in registers.splitlines() if re.match(
    r'#define (DSC\w+|DSS_DSC_OFFSET|DSS_LDI0_OFFSET|DSS_IFBC_OFFSET|IFBC_CTRL|LDI_VESA_CLK_SEL) ', line))
source = r'''
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <assert.h>
#include <errno.h>
#include "lya-boe-dsc.h"
#define __iomem
#define DPU_FB_ERR(...) ((void)0)
#define HISI_FB_ERR(...) ((void)0)
#define LCD_KIT_ERR(...) ((void)0)
#define IFBC_TYPE_VESA2X_SINGLE 6
#define IFBC_TYPE_VESA3X_SINGLE 7
#define DSS_WIDTH(x) ((x)-1)
#define DSS_HEIGHT(x) ((x)-1)
#define OFFSET_FRACTIONAL_BITS 11
#define ROUND1 round1
''' + defines + '\n'
source += 'struct dsc_panel_info {' + ''.join('uint32_t ' + f + ';' for f in fields) + '};\n'
source += r'''
struct hisi_panel_info {uint32_t xres,yres,ifbc_type;struct dsc_panel_info vesa_dsc;};
#define dpu_panel_info hisi_panel_info
struct dpu_fb_data_type {char *dss_base;struct hisi_panel_info panel_info;int index;};
#define hisi_fb_data_type dpu_fb_data_type
static uint32_t round1(uint32_t a,uint32_t b) {return (a+b-1)/b;}
static void set_reg(void *p,uint32_t value,uint32_t width,uint32_t shift) {
    uint32_t mask=width==32?~0U:((1U<<width)-1)<<shift,*q=p;
    *q=(*q&~mask)|((value<<shift)&mask);
}
static void outp32(void *p,uint32_t value) {*(uint32_t *)p=value;}
'''
source += modern_config.replace('lcd_kit_vesa3_config', 'modern_config') + '\n'
source += old_config.replace('lcd_kit_vesa3x_dual', 'old_config') + '\n'
source += modern.replace('init_dsc', 'modern_init') + '\n'
source += old.replace('init_dsc', 'old_init') + '\n'
source += r'''
struct model {uint32_t regs[0x400],writes,drop;};
static unsigned int rd(void *ctx,unsigned int offset) {
    struct model *m=ctx;assert(!(offset&3) && offset<0x1000);return m->regs[offset/4];
}
static void wr(void *ctx,unsigned int offset,unsigned int value) {
    struct model *m=ctx;assert(!(offset&3) && offset<0x1000);
    assert(offset==LDI_VESA_CLK_SEL || offset==DSS_IFBC_OFFSET-DSS_LDI0_OFFSET+IFBC_CTRL ||
           (offset>=0xc08 && offset<=0xcb8));
    m->writes++;
    if(offset!=m->drop)m->regs[offset/4]=value;
}
int main(void) {
    static uint32_t a[0x80000/4],b[0x80000/4];
    struct dpu_fb_data_type x={.dss_base=(char *)a,.panel_info={.xres=1440,.yres=3120,.ifbc_type=9}},
                            y={.dss_base=(char *)b,.panel_info={.xres=1440,.yres=3120,.ifbc_type=9}};
    modern_config(&x.panel_info);old_config(&y.panel_info);
    x.panel_info.vesa_dsc.slice_width=y.panel_info.vesa_dsc.slice_width=719;
    x.panel_info.vesa_dsc.slice_height=y.panel_info.vesa_dsc.slice_height=29;
    modern_init(&x);old_init(&y);
    assert(!memcmp(a,b,sizeof(a)));
    set_reg((char *)a+DSS_IFBC_OFFSET+IFBC_CTRL,6,3,0);
    struct model m={0};struct lya_dsc_io io={&m,rd,wr};
    assert(!lya_dsc_init(&io));
    assert(!memcmp((char *)a+DSS_LDI0_OFFSET,m.regs,sizeof(m.regs)));
    unsigned int writes=m.writes;
    assert(!lya_dsc_check(&io) && m.writes==writes);
    assert(!lya_dsc_reset(&io));
    assert(lya_dsc_check(&io)==-EIO && !m.regs[0xc10/4]);
    assert(!lya_dsc_init(&io));
    assert(!memcmp((char *)a+DSS_LDI0_OFFSET,m.regs,sizeof(m.regs)));
    /* Neither operation can write while LDI is enabled. */
    m.regs[0x24/4]=1;writes=m.writes;
    assert(lya_dsc_reset(&io)==-EBUSY && lya_dsc_init(&io)==-EBUSY && m.writes==writes);
    m.regs[0x24/4]=0;
    for(unsigned int i=0;i<sizeof(lya_boe_dsc_fields)/sizeof(lya_boe_dsc_fields[0]);i++) {
        const struct lya_dsc_field *f=&lya_boe_dsc_fields[i];
        m=(struct model){0};assert(!lya_dsc_init(&io));
        m.regs[(0xc00+f->offset)/4]^=f->mask&-f->mask;
        m.drop=0xc00+f->offset;
        assert(lya_dsc_init(&io)==-EIO);
    }
    for(unsigned int i=0;i<3;i++) {
        unsigned int offsets[]={0x228,0x804,0xcb4};
        m=(struct model){0};m.drop=offsets[i];
        assert(lya_dsc_init(&io)==-EIO);
    }
    m=(struct model){0};assert(!lya_dsc_init(&io));m.drop=0xc08;
    assert(lya_dsc_reset(&io)==-EIO);
    /* Masked fields retain unrelated bits. */
    m=(struct model){0};m.regs[0xc0c/4]=0xfc000000;
    assert(!lya_dsc_init(&io) && m.regs[0xc0c/4]==0xfc080c98);
    assert(!lya_dsc_reset(&io) && m.regs[0xc0c/4]==0xfc000000);
    puts("ACK_BOE_DSC_HOST_PASS");
}
'''
with tempfile.TemporaryDirectory() as temporary:
    path = Path(temporary) / 'dsc.c'
    path.write_text(source)
    binary = path.with_suffix('')
    subprocess.run(['cc', '-std=gnu11', '-O2', '-Wall', '-Wextra', '-Werror',
                    '-I' + str(ROOT / 'device/huawei/lya/ack/display'),
                    str(path), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
