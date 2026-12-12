#!/usr/bin/env python3
"""Compare native BOE PHY calculations with actual Huawei 4.14/4.9 code."""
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


helpers = ['get_data_t_hs_prepare', 'get_data_pre_delay', 'get_data_pre_delay_reality',
           'get_clk_post_delay_reality']
functions = helpers + ['mipi_dsi_pll_dphy_config', 'mipi_dsi_clk_data_lane_dphy_prepare',
                       'mipi_dsi_clk_data_lane_dphy_config', 'get_dsi_dphy_ctrl']


def extract(text, names):
    return '\n'.join(block(text, re.search(r'static (?:void|uint32_t) ' + name + r'\(', text).group()) for name in names)


new_code = extract(modern, functions)
old_code = extract(old, helpers + ['get_dsi_dphy_ctrl'])
fields = sorted(set(re.findall(r'phy_ctrl->(\w+)', new_code + old_code)))
inputs = sorted(set(re.findall(r'mipi\.(\w+)', new_code + old_code)))
source = r'''
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <errno.h>
#include "lya-boe-dphy-profile.h"
#define DPU_FB_ERR(...) ((void)0)
#define DPU_FB_INFO(...) ((void)0)
#define HISI_FB_ERR(...) ((void)0)
#define HISI_FB_INFO(...) ((void)0)
#define dpu_check_and_no_retval(condition,...) do {if(condition)return;} while(0)
#define DEFAULT_MIPI_CLK_RATE 19200000UL
#define MIPI_SHORT_LP11 1
#define ROUND1 round1
static uint32_t round1(uint32_t a,uint32_t b) {return (a+b-1)/b;}
'''
source += 'struct mipi_dsi_phy_ctrl {' + ''.join(
    ('uint64_t ' if name == 'lane_byte_clk' else 'uint32_t ') + name + ';' for name in fields) + '};\n'
source += 'struct mipi_inputs {' + ''.join('int32_t ' + name + ';' for name in inputs) + '};\n'
source += r'''
struct dpu_panel_info {struct mipi_inputs mipi;struct mipi_dsi_phy_ctrl dsi_phy_ctrl;};
struct dpu_fb_data_type {struct dpu_panel_info panel_info;int index;};
#define hisi_panel_info dpu_panel_info
#define hisi_fb_data_type dpu_fb_data_type
'''
source += block(modern, 'struct mipi_dsi_clk_data {') + ';\n'
for prefix, code in [('new_', new_code), ('old_', old_code)]:
    for name in functions:
        code = re.sub(r'\b' + name + r'\b', prefix + name, code)
    source += code + '\n'
source += r'''
int main(void) {
    for(unsigned int rate=480;rate<=500;rate+=20) {
        struct dpu_fb_data_type a={0},b={0};struct lya_boe_dphy_profile native;
        a.panel_info.mipi=(struct mipi_inputs){.dsi_bit_clk_upt=rate,
            .max_tx_esc_clk=10000000,.clk_post_adjust=230,
            .clk_t_lpx_adjust=-64,.data_t_lpx_adjust=-64};
        b=a;
        new_get_dsi_dphy_ctrl(&a,&a.panel_info.dsi_phy_ctrl);
        old_get_dsi_dphy_ctrl(&b,&b.panel_info.dsi_phy_ctrl);
        assert(!lya_boe_dphy_calculate(rate,&native));
'''
for name in fields:
    source += f'assert(a.panel_info.dsi_phy_ctrl.{name}==b.panel_info.dsi_phy_ctrl.{name});\n'
    source += f'assert(native.{name}==a.panel_info.dsi_phy_ctrl.{name});\n'
source += r'''
        printf("BOE_DPHY rate=%u byte_clk=%llu pll_div=%u escape_div=%u stop_wait=%u\n",
               rate,native.lane_byte_clk,native.rg_div,native.clk_division,native.phy_stop_wait_time);
    }
    struct lya_boe_dphy_profile invalid;
    assert(lya_boe_dphy_calculate(0,&invalid)==-EINVAL);
    assert(lya_boe_dphy_calculate(501,&invalid)==-EINVAL);
    assert(lya_boe_dphy_calculate(500,NULL)==-EINVAL);
    puts("ACK_BOE_DPHY_PROFILE_HOST_PASS");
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
