#!/usr/bin/env python3
"""Execute V501 source routing constructors and register writers for D2/OVL0."""
from pathlib import Path
import hashlib,json,re,subprocess,tempfile
from analyze_ack_hiace_init import ROOT,NEW,OLD,REGS,block

def traces():
 results=[];inputs={}
 for root,reg in zip([NEW,OLD],REGS):
  dss=root/'drivers/video/fbdev/hisi/dss';modern=root==NEW
  path=dss/('overlay/hisi_dss_mctl.c' if modern else 'hisi_overlay_utils.c')
  utils=dss/'hisi_overlay_utils_dssv501.c';hdr=dss/'hisi_overlay_utils_dssv501.h'
  text=path.read_text();u=utils.read_text();h=hdr.read_text()
  starts=['void hisi_dss_mctl_on(', 'void hisi_dss_mctl_sys_set_reg(', 'void hisi_dss_mctl_ov_set_reg(', 'void hisi_dss_mctl_ch_set_reg(', 'void hisi_dss_mctl_sys_ch_set_reg(', 'int hisi_dss_mctl_ov_config(']
  if not modern:starts=[s.replace('void hisi_dss_mctl_','static void hisi_dss_mctl_') if 'set_reg(' in s else s for s in starts]
  # Constructor dependencies are ahead of callers; unsupported WB paths compile
  # but the fixture only constructs one normal primary layer, no WB.
  if modern:starts=['static void mctl_ch_config_layer_need_cap(', 'static int mctl_ch_config_layer(', 'static void hisi_dss_mctl_mutex_config(', 'static void hisi_dss_mctl_sys_config(']+starts
  else:starts=['int hisi_dss_mctl_ch_config(']+starts
  src=block(u,'void hisi_dss_mctl_sys_init(')+'\n'+block(u,'void hisi_dss_mctl_ov_set_ctl_dbg_reg(')+'\n'+'\n'.join(block(text,s) for s in starts)
  src=re.sub(r'struct (?:dpu|hisi)_fb_data_type','struct fb',src)
  bases=block(reg.read_text(),'enum dss_chn_module')+';\n'
  bases+=block(h if modern else u,('static ' if modern else '')+'uint32_t g_dss_module_base')+';\n'
  bases+=block(h if modern else u,('static ' if modern else '')+'uint32_t g_dss_module_ovl_base')+';'
  macros={m[1]:m[0] for m in re.findall(r'^(#define\s+(\w+)\s+[^\n]+)',reg.read_text(),re.M)}
  needed=set(re.findall(r'\b[A-Z][A-Z0-9_]+\b',src+bases))&macros.keys()
  while True:
   more=set(re.findall(r'\b[A-Z][A-Z0-9_]+\b','\n'.join(macros[k] for k in needed)))&macros.keys()
   if more<=needed:break
   needed|=more
  code=r'''
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <stddef.h>
#include <errno.h>
#include <assert.h>
#include <string.h>
#define __iomem
#define DPU_FB_ERR(...) ((void)0)
#define DPU_FB_DEBUG(...) ((void)0)
#define HISI_FB_ERR(...) ((void)0)
#define HISI_FB_DEBUG(...) ((void)0)
#define dpu_check_and_return(c,r,...) do{if(c)return(r);}while(0)
#define dpu_check_and_no_retval(c,...) do{if(c)return;}while(0)
#define SUPPORT_FULL_CHN_10BIT_COLOR
#define PRIMARY_PANEL_IDX 0
#define EXTERNAL_PANEL_IDX 1
#define MEDIACOMMON_PANEL_IDX 3
#define DSS_MCTL_IDX_MAX 6
#define MODULE_OVL_MAX 2
#define MODULE_MCTL_BASE 1
#define DSS_MCTL0 0
#define DSS_MCTL1 1
#define DSS_OVL0 0
#define DSS_OVL1 1
#define DSS_OVL2 2
#define DSS_OVL3 3
#define DSS_OVL_IDX_MAX 4
#define DSS_WCH_MAX 2
#define DSS_WCHN_W0 8
#define DSS_WCHN_W2 11
#define DSS_RCHN_V2 10
#define DSS_CHN_MAX_DEFINE 12
#define DSS_WB_COMPOSE_COPYBIT 2
#define DSS_WB_COMPOSE_MEDIACOMMON 1
#define MAX_DSS_DST_NUM 2
#define CAP_BASE 1
#define CAP_DIM 2
#define CAP_PURE_COLOR 4
static char mem[0x80000];
struct fb;
static unsigned set_bits32(unsigned old,unsigned v,unsigned bits,unsigned shift){unsigned m=(uint32_t)(((1ULL<<bits)-1)<<shift);return(old&~m)|((v<<shift)&m);}
static unsigned inp32(const char *p){return p==mem+0x10190?0x12345678:0xffffffff;}
static void set_reg(char *p,unsigned v,unsigned bits,unsigned shift){unsigned m=(uint32_t)(((1ULL<<bits)-1)<<shift);printf("%x %x %x\n",(unsigned)(p-mem),m,(v<<shift)&m);}
static void emit(struct fb *f,char *p,unsigned v,unsigned bits,unsigned shift){(void)f;set_reg(p,v,bits,shift);}
typedef struct {unsigned ctl_mutex_itf,ctl_mutex_dbuf,ctl_mutex_ov;} dss_mctl_t;
typedef struct {unsigned chn_mutex,chn_flush_en,chn_ov_oen,chn_starty;} dss_mctl_ch_t;
typedef struct {char *chn_mutex_base,*chn_ov_en_base,*chn_flush_en_base;} dss_mctl_ch_base_t;
typedef struct {unsigned chn_ov_sel_used[4],chn_ov_sel[4],chn_ov_sel1[4],wch_ov_sel_used[2],wchn_ov_sel[2],ov_flush_en_used[4],ov_flush_en[4];} dss_mctl_sys_t;
typedef struct {int x,y,w,h;} dss_rect_t;
typedef struct {int chn_idx,layer_idx;unsigned need_cap;dss_rect_t dst_rect;} dss_layer_t;
typedef struct {int chn_idx;} dss_wb_layer_t;
typedef struct {int wb_compose_type,wb_layer_nums;dss_wb_layer_t wb_layer_infos[2];} dss_overlay_t;
struct fb {unsigned index;char *dss_base;dss_overlay_t ov_req;struct {dss_mctl_t mctl[6];dss_mctl_ch_t mctl_ch[12];dss_mctl_sys_t mctl_sys;unsigned mctl_ch_used[12],mctl_used[6],mctl_sys_used;} dss_module;void(*set_reg)(struct fb*,char*,unsigned,unsigned,unsigned);};
static int is_mipi_cmd_panel(struct fb *f){(void)f;return 1;}
static void set_mctl_mode_reg(struct fb *f,int i,char *p,char *q,int n){(void)f;(void)i;(void)p;(void)q;(void)n;}
'''+ '\n'.join(macros[k] for k in sorted(needed))+'\n'+bases+'\n'+src+r'''
int main(void){struct fb f={.dss_base=mem,.set_reg=emit};dss_layer_t layer={.chn_idx=6};
 hisi_dss_mctl_sys_init(mem+0x10000,&f.dss_module.mctl_sys);
'''+('mctl_ch_config_layer(&f,&layer,0,NULL,false);' if modern else 'hisi_dss_mctl_ch_config(&f,&f.ov_req,&layer,NULL,0,NULL,false);')+r'''
 hisi_dss_mctl_ov_config(&f,&f.ov_req,0,false,true);
 hisi_dss_mctl_on(&f,0,false,false);
 hisi_dss_mctl_ov_set_reg(&f,mem+0x10800,&f.dss_module.mctl[0],0,false);
 assert(g_dss_module_base[6][MODULE_DMA]==0x50000);
 dss_mctl_ch_base_t base={mem+g_dss_module_base[6][MODULE_MCTL_CHN_MUTEX],mem+g_dss_module_base[6][MODULE_MCTL_CHN_OV_OEN],mem+g_dss_module_base[6][MODULE_MCTL_CHN_FLUSH_EN]};
 hisi_dss_mctl_ch_set_reg(&f,&base,&f.dss_module.mctl_ch[6],0,6);
 hisi_dss_mctl_sys_ch_set_reg(&f,&base,&f.dss_module.mctl_ch[6],6,true);
 hisi_dss_mctl_sys_set_reg(&f,mem+0x10000,&f.dss_module.mctl_sys,0);}
'''
  with tempfile.TemporaryDirectory() as td:
   p=Path(td);(p/'source.c').write_text(code)
   subprocess.run(['cc','-std=c11','-O2','-Wall','-Wextra','-Werror','-Wno-unused-parameter','-Wno-unused-variable','-Wno-unused-function','-Wno-unused-but-set-variable','-Wno-sign-compare',str(p/'source.c'),'-o',str(p/'source')],check=True)
   results.append([tuple(int(v,16) for v in ln.split()) for ln in subprocess.check_output([str(p/'source')],text=True).splitlines()])
  for p in [path,utils,hdr,reg]:inputs[str(p.relative_to(ROOT))]=hashlib.sha256(p.read_bytes()).hexdigest()
 return results,inputs
if __name__=='__main__':
 r,i=traces();out=ROOT/'work/display-reliability/mctl';out.mkdir(parents=True,exist_ok=True)
 (out/'source-traces.json').write_text(json.dumps({'traces':r,'inputs':i},indent=2)+'\n')
 print(r)
