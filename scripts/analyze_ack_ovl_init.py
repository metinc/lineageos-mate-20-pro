#!/usr/bin/env python3
"""Execute V501 OVL constructors/writers for a full-screen opaque primary."""
from pathlib import Path
import hashlib,json,re,subprocess,tempfile
from analyze_ack_hiace_init import ROOT,NEW,OLD,REGS,block

def traces(*, width=1440, height=3120):
 results=[];inputs={}
 for root,reg in zip([NEW,OLD],REGS):
  dss=root/'drivers/video/fbdev/hisi/dss';modern=root==NEW
  path=dss/('overlay/hisi_dss_ovl.c' if modern else 'hisi_overlay_utils.c');t=path.read_text()
  utils=dss/'hisi_overlay_utils_dssv501.c';u=utils.read_text()
  tool=dss/('overlay/hisi_dss_tool.c' if modern else 'hisi_overlay_utils.c');tt=tool.read_text()
  hdr=dss/('hisi_dss_enum.h' if modern else 'hisi_dss.h');platformhdr=dss/'hisi_overlay_utils_dssv501.h';registers=reg.read_text()
  src=block(tt,'bool hal_format_has_alpha(')+'\n'+block(t,'static dss_ovl_alpha_t g_ovl_alpha')+';\n'+block(t,'static uint32_t get_ovl_blending_mode(')+'\n'
  if modern:
   starts=['static bool is_dirty_rect_empty(', 'static bool is_rog_scale_empty(', 'int get_img_size_info(', 'static void set_ovl_single_layer_struct(', 'static void set_ovl_layer_struct(', 'static int calculate_block_size(', 'void set_ovl_struct(', 'int hisi_dss_ovl_base_config(', 'static void adjust_dst_rect_x(', 'static void config_ovl_struct(', 'static int get_ovl_blend_mode(', 'static void config_dst_rect_struct(', 'static void config_ovl_layer_pos_and_size(', 'static void config_ovl_layer_def_pos_and_size(', 'static void config_ovl_layer_alpha(', 'static void config_ovl_layer_pattern_and_cfg(', 'static void config_ovl_layer_pspos_and_pepos(', 'int hisi_dss_ovl_layer_config(']
   src+=block(tt,'bool is_arsr_post_need_padding(')+'\n'
  else:starts=['int hisi_dss_ovl_base_config(', 'int hisi_dss_ovl_layer_config(']
  src+='\n'.join(block(t,s) for s in starts)+'\n'+block(u,'void hisi_dss_ovl_set_reg(')
  src=re.sub(r'struct (?:dpu|hisi)_fb_data_type','struct fb',src);src=re.sub(r'struct (?:dpu|hisi)_panel_info','struct panel',src)
  types=block(hdr.read_text(),'enum hisi_fb_pixel_format')+';\n'+block(hdr.read_text(),'enum hisi_fb_blending')+';\n'+block(registers,'enum dss_blend_mode')+';\n'
  for name in ['dss_ovl_layer','dss_ovl_layer_pos','dss_ovl','dss_ovl_alpha']:
   s=block(registers,'typedef struct '+name+' {');types+=s+' '+name+'_t;\n'
  macros={m[1]:m[0] for m in re.findall(r'^(#define\s+(\w+)\s+[^\n]+)',registers,re.M)}
  needed=set(re.findall(r'\b[A-Z][A-Z0-9_]+\b',src+types))&macros.keys()
  while True:
   more=set(re.findall(r'\b[A-Z][A-Z0-9_]+\b','\n'.join(macros[k] for k in needed)))&macros.keys()
   if more<=needed:break
   needed|=more
  fb_utils=dss/'hisi_fb_utils.c'
  get_panel_resolution='\n'.join(block(fb_utils.read_text(), 'uint32_t get_panel_'+axis+'res(') for axis in ('x','y'))
  get_panel_resolution=re.sub(r'struct (?:dpu|hisi)_fb_data_type', 'struct fb', get_panel_resolution)
  code=r'''
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <stddef.h>
#include <errno.h>
#define __iomem
#define DPU_FB_ERR(...) ((void)0)
#define DPU_FB_INFO(...) ((void)0)
#define DPU_FB_DEBUG(...) ((void)0)
#define HISI_FB_ERR(...) ((void)0)
#define HISI_FB_INFO(...) ((void)0)
#define HISI_FB_DEBUG(...) ((void)0)
#define dpu_check_and_return(c,r,...) do{if(c)return(r);}while(0)
#define dpu_check_and_no_retval(c,...) do{if(c)return;}while(0)
#define CONFIG_HISI_FB_V501
#define SUPPORT_FULL_CHN_10BIT_COLOR
#define PRIMARY_PANEL_IDX 0
#define MEDIACOMMON_PANEL_IDX 3
#define DSS_OVL0 0
#define DSS_OVL3 3
#define DSS_OVL_IDX_MAX 4
#define DSS_RCHN_V0 2
#define DSS_RCHN_V2 10
#define FB_ACCEL_HI366x 0x10
static unsigned g_dss_version_tag=0x100;
#define ARSR2P_CHN_IDX 2
#define DSS_WCHN_W2 11
#define DSS_WB_COMPOSE_COPYBIT 2
#define DSS_WB_COMPOSE_MEDIACOMMON 1
#define HISI_FB_TRANSFORM_ROT_90 4
#define PANEL_SUPPORT_TWO_PANEL_DISPLAY_TYPE 1
#define ARSR_POST_COLUMN_PADDING_NUM 16
#define CAP_BASE 1
#define CAP_DIM 2
#define CAP_PURE_COLOR 4
static unsigned g_debug_ovl_online_composer,g_debug_ovl_offline_composer;
static char mem[0x80000];
struct fb;
static unsigned set_bits32(unsigned old,unsigned v,unsigned bits,unsigned shift){unsigned m=(uint32_t)(((1ULL<<bits)-1)<<shift);return(old&~m)|((v<<shift)&m);}
static void emit(struct fb *f,char *p,unsigned v,unsigned bits,unsigned shift){(void)f;unsigned m=(uint32_t)(((1ULL<<bits)-1)<<shift);printf("%x %x %x\n",(unsigned)(p-mem),m,(v<<shift)&m);}
'''+ '\n'.join(macros[k] for k in sorted(needed))+'\n'+ '\n'.join(re.search(r'^#define '+k+r'\([^\n]+',registers,re.M).group(0) for k in ['DSS_WIDTH','DSS_HEIGHT'])+'\n'+re.search(r'^#define OVL_PATTERN_RATIO[^\n]+',platformhdr.read_text(),re.M).group(0)+'\n'+types+r'''
typedef struct {int x,y,w,h;} dss_rect_t;
typedef struct {int chn_idx,layer_idx,blending,glb_alpha,is_cld_layer;unsigned need_cap,color;struct {unsigned format;} img;dss_rect_t dst_rect;struct {int arsr2p_left_clip;} block_info;} dss_layer_t;
typedef struct {int chn_idx,transform;} dss_wb_layer_t;
typedef struct {unsigned layer_nums;dss_layer_t layer_infos[8];dss_rect_t ov_block_rect;} dss_overlay_block_t;
typedef struct {int ovl_idx,wb_compose_type,rog_width,rog_height;unsigned ov_block_nums;uintptr_t ov_block_infos_ptr;dss_wb_layer_t wb_layer_infos[2];dss_rect_t wb_ov_rect,dirty_rect,res_updt_rect;} dss_overlay_t;
struct img_size {unsigned img_width,img_height;};
struct panel {unsigned xres,yres,cascadeic_support,product_type,dummy_pixel_x_left,dummy_pixel_num;};
struct fb {unsigned index;struct panel panel_info;dss_rect_t resolution_rect;struct {unsigned is_maintaining;} de_info;dss_overlay_t ov_req;struct {dss_ovl_t ov[4];unsigned ov_used[4];} dss_module;void(*set_reg)(struct fb*,char*,unsigned,unsigned,unsigned);};
'''+get_panel_resolution+src+r'''
int main(void){struct fb f={.panel_info={.xres=1440,.yres=3120},.set_reg=emit};
 dss_layer_t layer={.chn_idx=6,.blending=HISI_FB_BLENDING_NONE,.glb_alpha=255,.dst_rect={0,0,WIDTH,HEIGHT},.img={HISI_FB_PIXEL_FORMAT_RGBX_8888}};
 dss_overlay_block_t b={.ov_block_rect={0,0,WIDTH,HEIGHT}};f.ov_req.ov_block_nums=1;f.resolution_rect=b.ov_block_rect;
 f.ov_req.res_updt_rect=b.ov_block_rect;f.ov_req.rog_width=WIDTH;f.ov_req.rog_height=HEIGHT;
'''+(' hisi_dss_ovl_base_config(&f,&f.ov_req,&b,NULL,0);' if modern else ' hisi_dss_ovl_base_config(&f,&f.ov_req,&b,NULL,0,0);')+r'''
 hisi_dss_ovl_layer_config(&f,&f.ov_req,&layer,NULL,false);
 hisi_dss_ovl_set_reg(&f,mem+0x60000,&f.dss_module.ov[0],0);}
'''
  with tempfile.TemporaryDirectory() as td:
   p=Path(td);(p/'source.c').write_text(code)
   subprocess.run(['cc',f'-DWIDTH={width}',f'-DHEIGHT={height}','-std=c11','-O2','-Wall','-Wextra','-Werror','-Wno-unused-parameter','-Wno-unused-variable','-Wno-unused-function','-Wno-unused-but-set-variable','-Wno-sign-compare',str(p/'source.c'),'-o',str(p/'source')],check=True)
   results.append([tuple(int(v,16) for v in ln.split()) for ln in subprocess.check_output([str(p/'source')],text=True).splitlines()])
  for p in [path,utils,tool,hdr,platformhdr,reg,fb_utils]:inputs[str(p.relative_to(ROOT))]=hashlib.sha256(p.read_bytes()).hexdigest()
 return results,inputs
if __name__=='__main__':
 r,i=traces();out=ROOT/'work/display-reliability/ovl';out.mkdir(parents=True,exist_ok=True)
 assert r[0]==r[1]
 (out/'source-traces.json').write_text(json.dumps({'traces':r,'inputs':i},indent=2)+'\n')
 print('\n'.join('%x %x %x'%x for x in r[0]))
