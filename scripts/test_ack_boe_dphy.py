#!/usr/bin/env python3
"""Compare actual Huawei PHY programming waveforms and test cold-start faults."""
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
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
defines = '\n'.join(line for line in registers.splitlines() if re.match(r'#define MIPIDSI_PHY_TST_\w+ ', line))
source = r'''
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "lya-boe-dphy.h"
#define __iomem
#define DPU_FB_INFO(...) ((void)0)
#define HISI_FB_INFO(...) ((void)0)
#define DSS_REDUCE(x) ((x)?(x)-1:0)
#define dss_reduce DSS_REDUCE
static const int g_fpga_flag=0;
struct dpu_panel_info {
    struct {unsigned int lane_nums,dsi_bit_clk;} mipi;
    struct lya_boe_dphy_profile dsi_phy_ctrl;
};
#define hisi_panel_info dpu_panel_info
struct write {unsigned int offset,value;};
struct model {
    unsigned int regs[64],writes,drop,status,reads,ready_after,us;
    struct write trace[512];
};
static unsigned int rd(void *ctx,unsigned int off) {
    struct model *m=ctx;assert(off<256 && !(off&3));
    if(off==0xb0 && (m->regs[0xa0/4]&15)==15 && ++m->reads>=m->ready_after)
        return m->status;
    return m->regs[off/4];
}
static void wr(void *ctx,unsigned int off,unsigned int value) {
    struct model *m=ctx;assert(off<256 && !(off&3) && m->writes<512);
    m->trace[m->writes++]=(struct write){off,value};
    if(off!=m->drop)m->regs[off/4]=value;
    if(off==0xa0 && !value) {m->regs[0xb0/4]=0;m->reads=0;}
}
static void delay(void *ctx,unsigned int us) {((struct model *)ctx)->us+=us;}
static void init(struct model *m) {
    *m=(struct model){.drop=~0U,.status=0xa95,.ready_after=1};
    m->regs[0]=0x01201210;
}
static struct model *current;
static void outp32(void *address,unsigned int value) {
    unsigned int off=(unsigned int)((char *)address-(char *)current->regs);
    wr(current,off,value);
}
''' + defines + '\n'
functions = ['mipi_config_phy_test_code', 'mipi_config_dphy_spec1v2_parameter', 'mipi_dsi_dphy_config']
for prefix, text in [('new_', modern), ('old_', old)]:
    code = '\n'.join(block(text, re.search(r'(?:static )?void ' + name + r'\(', text).group())
                     for name in functions[:2])
    if prefix == 'new_':
        code += '\n' + block(text, 'static void mipi_dsi_dphy_config(')
    else:
        branch = block(text, '} else {\n\t\tmipi_config_phy_test_code(mipi_dsi_base, 0x00010042')
        code += '\nstatic void mipi_dsi_dphy_config(char *mipi_dsi_base, struct hisi_panel_info *pinfo) ' + branch[branch.index('{'):]
    for name in functions:
        code = re.sub(r'\b' + name + r'\b', prefix + name, code)
    source += code + '\n'
source += r'''
int main(void) {
    struct model a,b,n;struct lya_dsi_io io={&n,rd,wr,delay};
    for(unsigned int rate=480;rate<=500;rate+=20) {
        struct dpu_panel_info panel={.mipi={3,rate}};
        assert(!lya_boe_dphy_calculate(rate,&panel.dsi_phy_ctrl));
        init(&a);init(&b);init(&n);
        current=&a;new_mipi_dsi_dphy_config((char *)a.regs,&panel);
        current=&b;old_mipi_dsi_dphy_config((char *)b.regs,&panel);
        assert(!lya_boe_dphy_program(&io,&panel.dsi_phy_ctrl));
        assert(a.writes==276 && a.writes==b.writes && a.writes==n.writes);
        assert(!memcmp(a.trace,b.trace,a.writes*sizeof(a.trace[0])));
        assert(!memcmp(a.trace,n.trace,a.writes*sizeof(a.trace[0])));
        init(&n);n.ready_after=3;
        assert(!lya_boe_dphy_start(&io,rate));
        assert(n.us==2000 && n.regs[0xa0/4]==15 && !n.regs[1] && !n.regs[0x94/4]);
        assert((n.regs[0xa4/4]&0xff03)==0x4803);
        assert(n.regs[0xf4/4]==0x7fff);
        assert(!lya_boe_dphy_hold_reset(&io) && !n.regs[0xa0/4] && !n.regs[0xa8/4]);
    }
    init(&n);n.regs[1]=1;
    assert(lya_boe_dphy_start(&io,500)==-EBUSY && !n.writes);
    assert(lya_boe_dphy_hold_reset(&io)==-EBUSY && !n.writes);
    init(&n);n.regs[0x94/4]=3;
    assert(lya_boe_dphy_start(&io,500)==-EBUSY && !n.writes);
    init(&n);n.regs[0xa0/4]=15;
    assert(lya_boe_dphy_start(&io,500)==-EBUSY && !n.writes);
    init(&n);n.regs[0]=0;
    assert(lya_boe_dphy_start(&io,500)==-ENODEV && !n.writes);
    init(&n);
    assert(lya_boe_dphy_start(&io,501)==-EINVAL && !n.writes);
    assert(lya_boe_dphy_start(NULL,500)==-EINVAL);
    for(unsigned int i=0;i<8;i++) {
        const unsigned int offsets[]={0xa4,8,0xb4,0xb8,0xa0,0x98,0xf4,0x9c};
        init(&n);n.drop=offsets[i];
        assert(lya_boe_dphy_start(&io,500)==-EIO);
        assert(!n.regs[0xa0/4] && !n.regs[1] && !n.regs[0x94/4]);
    }
    for(unsigned int status=0;status<=1;status++) {
        init(&n);n.status=status;
        assert(lya_boe_dphy_start(&io,500)==-ETIMEDOUT && n.us==500000);
        assert(!n.regs[0xa0/4] && !n.regs[1]);
    }
    init(&n);n.regs[0xa0/4]=15;n.drop=0xa0;
    assert(lya_boe_dphy_hold_reset(&io)==-EIO && !n.regs[1]);
    /* Full serialized sleep/restart, with retained digital command mode. */
    struct lya_dsi_ulps ulps={.lpclk=0x103,.active=1};
    init(&n);n.status=0x1fbd;
    assert(!lya_boe_dphy_start(&io,500));
    n.regs[1]=1;n.regs[0x34/4]=1;n.regs[0x94/4]=0x103;n.regs[0x74/4]=0x15;
    unsigned int writes=n.writes;
    assert(!lya_boe_dphy_adopt(&io,500) && n.writes==writes);
    assert(lya_boe_dphy_adopt(&io,480)==-ENODEV && n.writes==writes);
    n.regs[0x98/4]+=8;n.regs[0x9c/4]+=8;
    assert(!lya_boe_dphy_adopt(&io,500) && n.writes==writes);
    n.regs[0x9c/4]--;
    assert(lya_boe_dphy_adopt(&io,500)==-ENODEV && n.writes==writes);
    n.regs[0x9c/4]-=7;
    assert(lya_boe_dphy_adopt(&io,500)==-ENODEV && n.writes==writes);
    n.regs[0x98/4]-=8;
    n.writes=0;n.regs[0xa8/4]=5;n.regs[0x94/4]=0x100;
    assert(!lya_boe_dphy_sleep(&io,&ulps) && !n.regs[1] && !n.regs[0xa0/4]);
    n.writes=0;
    assert(!lya_boe_dphy_resume(&io,&ulps,500));
    assert(!ulps.active && n.regs[1]==1 && n.regs[0x94/4]==0x103);
    for(unsigned int fail=0;fail<3;fail++) {
        init(&n);n.regs[0x34/4]=1;n.regs[0x94/4]=0x100;
        n.status=fail==0?0xa95:0x1fbd;
        n.regs[0x74/4]=fail==1?0:0x15;
        if(fail==2)n.drop=0x94;
        ulps.active=1;
        assert(lya_boe_dphy_resume(&io,&ulps,500)==(fail==2?-EIO:-ETIMEDOUT));
        assert(ulps.active && !n.regs[1] && !n.regs[0xa0/4] && !(n.regs[0x94/4]&3));
    }
    /* A peripheral reset discards unrelated LPCLK bits. Reconstruct only
     * the installed source policy, never replay the pre-reset register. */
    init(&n);n.status=0x1fbd;n.regs[0x34/4]=1;n.regs[0x74/4]=0x15;
    ulps=(struct lya_dsi_ulps){.lpclk=0x103,.active=1};
    assert(!lya_boe_dphy_resume(&io,&ulps,500));
    assert(!ulps.active && n.regs[0x94/4]==3);
    puts("ACK_BOE_DPHY_HOST_PASS");
}
'''
with tempfile.TemporaryDirectory() as temporary:
    path = Path(temporary) / 'phy.c'
    path.write_text(source)
    binary = path.with_suffix('')
    subprocess.run(['cc', '-std=gnu11', '-O2', '-Wall', '-Wextra', '-Werror',
                    '-I' + str(ROOT / 'device/huawei/lya/ack/display'),
                    str(path), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
