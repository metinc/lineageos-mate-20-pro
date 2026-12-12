#!/usr/bin/env python3
"""Execute Huawei's one-layer AIF selection/configuration and register writers."""
import hashlib
import json
import re
import subprocess
import tempfile
from pathlib import Path
from analyze_ack_hiace_init import ROOT, NEW, OLD, REGS, block


def traces():
    results, inputs = [], {}
    for root, reg in zip((NEW, OLD), REGS):
        path = root / 'drivers/video/fbdev/hisi/dss/hisi_overlay_utils_dssv501.c'
        text, registers = path.read_text(), reg.read_text()
        src = '\n'.join(block(text, signature) for signature in (
            'static void aif_bw_sort(', 'int hisi_dss_aif_handler(',
            'void hisi_dss_aif_init(', 'void hisi_dss_aif_ch_set_reg(',
            'int hisi_dss_aif_ch_config('))
        src = re.sub(r'struct (?:dpu|hisi)_fb_data_type', 'struct fb', src)
        macros = {name: line for line, name in re.findall(
            r'^(#define\s+(\w+)\s+[^\n]+)', registers, re.M)}
        needed = set(re.findall(r'\b[A-Z][A-Z0-9_]+\b', src)) & macros.keys()
        types = '\n'.join(block(registers, 'typedef struct ' + name + ' {') + ' ' + name + '_t;'
                          for name in ('dss_aif', 'dss_aif_bw'))
        code = r'''
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#define __iomem
#define DPU_FB_ERR(...) ((void)0)
#define DPU_FB_INFO(...) ((void)0)
#define HISI_FB_ERR(...) ((void)0)
#define HISI_FB_INFO(...) ((void)0)
#define dpu_check_and_return(c,r,...) do{if(c)return r;}while(0)
#define DSS_CHN_MAX_DEFINE 12
#define DSS_OVL0 0
#define DSS_OVL1 1
#define DSS_OVL2 2
#define DSS_OVL3 3
#define DSS_OVL_IDX_MAX 4
#define AXI_CHN0 0
#define AXI_CHN1 1
#define MAX_DSS_DST_NUM 2
#define DSS_WB_COMPOSE_MEDIACOMMON 1
#define DSS_WB_COMPOSE_COPYBIT 2
#define CAP_BASE 1
#define CAP_DIM 2
#define CAP_PURE_COLOR 4
#define CAP_AFBCD 8
#define CAP_HFBCD 16
#define DEFAULT_DSS_CORE_CLK_RATE_L1 208000000
static int g_fpga_flag,g_debug_ovl_online_composer,g_debug_ovl_offline_composer;
static unsigned g_dss_min_bandwidth_inbusbusy=100;
static char mem[0x10000];
static unsigned seed;
static unsigned inp32(const char *p){return seed ^ (unsigned)(p-mem);}
static unsigned set_bits32(unsigned old,unsigned v,unsigned bits,unsigned shift){
 unsigned m=(uint32_t)(((1ULL<<bits)-1)<<shift);return (old&~m)|((v<<shift)&m);
}
typedef struct {int x,y,w,h;} dss_rect_t;
typedef struct {unsigned width,height,buf_size;} image;
typedef struct {int chn_idx;unsigned need_cap;image img;dss_rect_t src_rect,dst_rect;} dss_layer_t;
typedef struct {int chn_idx;image dst;dss_rect_t src_rect;} dss_wb_layer_t;
typedef struct {int ovl_idx,wb_enable,wb_layer_nums,wb_compose_type;dss_wb_layer_t wb_layer_infos[2];} dss_overlay_t;
typedef struct {int layer_nums;dss_layer_t layer_infos[2];dss_rect_t ov_block_rect;} dss_overlay_block_t;
''' + '\n'.join(macros[k] for k in sorted(needed)) + '\n' + types + r'''
struct fb {
 int index,use_mmbuf_cnt;
 struct {dss_aif_t aif[12];dss_aif_bw_t aif_bw[12],aif1_bw[12];unsigned aif_ch_used[12];} dss_module;
 struct {uint64_t dss_pri_clk_rate;} dss_vote_cmd;
 void (*set_reg)(struct fb*,char*,unsigned,unsigned,unsigned);
};
static int mid_array[DSS_CHN_MAX_DEFINE]={0xb,0xa,0x9,0x8,0x7,0x6,0x5,0x4,0x2,0x1,0x3,0};
static void emit(struct fb *f,char *p,unsigned v,unsigned bits,unsigned shift){
 (void)f;printf("%x %x %x\n",(unsigned)(p-mem),(uint32_t)(((1ULL<<bits)-1)<<shift),v<<shift);
}
''' + src + r'''
int main(void){
 for(unsigned n=0;n<2;n++){
  struct fb f={.set_reg=emit};dss_overlay_t req={.ovl_idx=0};
  dss_overlay_block_t b={.layer_nums=1,.layer_infos={{.chn_idx=6,
   .img={1440,3120,1440*3120*4},.src_rect={0,0,1440,3120},.dst_rect={0,0,1440,3120}}}};
  seed=n?0xa5a5a5a5:0;
  hisi_dss_aif_init(mem+0x70c0,&f.dss_module.aif[6]);
  if(hisi_dss_aif_handler(&f,&req,&b) || f.dss_module.aif_bw[6].axi_sel!=1)abort();
  if(hisi_dss_aif_ch_config(&f,&req,&b.layer_infos[0],NULL,NULL))abort();
  hisi_dss_aif_ch_set_reg(&f,mem+0x70c0,&f.dss_module.aif[6]);
 }
}
'''
        if root == OLD:
            code = code.replace('hisi_dss_aif_ch_config(&f,&req,&b.layer_infos[0],NULL,NULL)',
                                'hisi_dss_aif_ch_config(&f,&req,&b.layer_infos[0],NULL,NULL,0)')
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / 'source.c').write_text(code)
            subprocess.run(['cc', '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror',
                            '-Wno-unused-variable', '-Wno-unused-parameter',
                            str(p / 'source.c'), '-o', str(p / 'source')], check=True)
            rows = [tuple(int(v, 16) for v in line.split()) for line in
                    subprocess.check_output([str(p / 'source')], text=True).splitlines()]
            results.append(rows)
        module = path.with_suffix('.h') if root == NEW else path
        table = module.read_text().split('// D2', 1)[1].split('},', 1)[0]
        assert 'AIF0_CH6_OFFSET' in table and 'DSS_RCH_D2_DMA_OFFSET' in table
        for p in (path, reg, module):
            inputs[str(p.relative_to(ROOT))] = hashlib.sha256(p.read_bytes()).hexdigest()
    assert results[0] == results[1]
    return results, inputs


if __name__ == '__main__':
    rows, inputs = traces()
    out = ROOT / 'work/display-reliability/aif/source-traces.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({'traces': rows, 'inputs': inputs}, indent=2) + '\n')
    print('ACK_AIF_SOURCE_PASS single_primary_layer_selects_AXI1_preserves_credit_fields')
