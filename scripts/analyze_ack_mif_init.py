#!/usr/bin/env python3
"""Execute actual V501 MIF init/config/writers for physical-address RGB D2."""
import hashlib,json,re,subprocess,tempfile
from pathlib import Path
from analyze_ack_hiace_init import ROOT,NEW,OLD,REGS,block

def traces():
 results=[];inputs={}
 for root,reg in zip([NEW,OLD],REGS):
  modern=root==NEW;dss=root/'drivers/video/fbdev/hisi/dss'
  path=dss/('overlay/hisi_dss_mif.c' if modern else 'hisi_overlay_utils.c');t=path.read_text();registers=reg.read_text()
  hdr=dss/('hisi_dss_enum.h' if modern else 'hisi_dss.h');platform=dss/'hisi_overlay_utils_dssv501.h'
  # Prove physical D2 maps to MIF row6, independently of logical enum names.
  mapping=platform if modern else dss/'hisi_overlay_utils_dssv501.c'
  u=mapping.read_text();rows=re.findall(r'\{([^{}]+)\}',u.split('g_dss_module_base[DSS_CHN_MAX_DEFINE][MODULE_CHN_MAX] = {',1)[1].split('};',1)[0],re.S)
  assert 'MIF_CH6_OFFSET' in rows[6] and 'DSS_RCH_D2_DMA_OFFSET' in rows[6]
  starts=['void hisi_dss_mif_init(', ('void hisi_dss_mif_set_reg(' if modern else 'static void hisi_dss_mif_set_reg('), 'void hisi_dss_mif_on(']
  if modern:starts+=['static void set_mif_ctrl_accord_to_sel_value(', 'static void set_mif_ctrl(']
  starts+=['int hisi_dss_mif_config('];src='\n'.join(block(t,s) for s in starts);src=re.sub(r'struct (?:dpu|hisi)_fb_data_type','struct fb',src)
  types=block(registers,'typedef struct dss_mif {')+' dss_mif_t;\n'+block(hdr.read_text(),'enum dss_chn_idx')+';\n'
  macros={m[1]:m[0] for m in re.findall(r'^(#define\s+(\w+)\s+[^\n]+)',registers+'\n'+platform.read_text(),re.M)}
  needed=(set(re.findall(r'\b[A-Z][A-Z0-9_]+\b',src))|{'MIF_CH6_OFFSET'})&macros.keys()
  while True:
   more=set(re.findall(r'\b[A-Z][A-Z0-9_]+\b','\n'.join(macros[k] for k in needed)))&macros.keys()
   if more<=needed:break
   needed|=more
  code=r'''
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#define __iomem
#define CONFIG_HISI_FB_V501
#define DPU_FB_ERR(...) ((void)0)
#define DPU_FB_DEBUG(...) ((void)0)
#define HISI_FB_ERR(...) ((void)0)
#define HISI_FB_DEBUG(...) ((void)0)
#define CAP_AFBCD 1
#define CAP_AFBCE 2
#define CAP_HFBCD 4
#define CAP_HFBCE 8
#define CAP_HEBCD 16
#define CAP_HEBCE 32
#define CAP_TILE 64
static char mem[0xb0000];
static unsigned set_bits32(unsigned old,unsigned v,unsigned bits,unsigned shift){unsigned m=(uint32_t)(((1ULL<<bits)-1)<<shift);return(old&~m)|((v<<shift)&m);}
static void set_reg(char *p,unsigned v,unsigned bits,unsigned shift){unsigned m=(uint32_t)(((1ULL<<bits)-1)<<shift);printf("%x %x %x\n",(unsigned)(p-mem),m,(v<<shift)&m);}
struct fb;
static void emit(struct fb *f,char *p,unsigned v,unsigned bits,unsigned shift){(void)f;set_reg(p,v,bits,shift);}
/* Virtual/YUV paths are not part of this fixture and must never execute. */
static bool unused_yuv(unsigned f){(void)f;abort();}
#define is_yuv_semiplanar unused_yuv
#define is_yuv_plane unused_yuv
#define isYUVSemiPlanar unused_yuv
#define isYUVPlanar unused_yuv
'''+ '\n'.join(macros[k] for k in sorted(needed))+'\n'+types+r'''
typedef struct {int h;} dss_rect_t;
typedef struct {unsigned mmu_enable,format,stride,stride_plane1,stride_plane2;} dss_img_t;
typedef struct {dss_img_t img;int chn_idx;unsigned transform,need_cap;dss_rect_t src_rect,dst_rect;} dss_layer_t;
typedef struct {dss_img_t dst;int chn_idx;unsigned transform,need_cap;} dss_wb_layer_t;
struct fb {char *dss_base;unsigned index;struct {dss_mif_t mif[12];unsigned mif_used[12];} dss_module;void(*set_reg)(struct fb*,char*,unsigned,unsigned,unsigned);};
static unsigned hisi_dss_mif_get_invalid_sel(dss_img_t *i,unsigned t,int v,unsigned tile,bool stretch){(void)i;(void)t;(void)v;(void)tile;(void)stretch;abort();}
'''+src+r'''
int main(void){struct fb f={.dss_base=mem,.set_reg=emit};dss_layer_t layer={.chn_idx=6,.img={.stride=5760},.src_rect={3120},.dst_rect={3120}};
 hisi_dss_mif_on(&f);hisi_dss_mif_init(mem+MIF_CH6_OFFSET,&f.dss_module.mif[6],6);
 if(hisi_dss_mif_config(&f,&layer,NULL,false))return 1;
 hisi_dss_mif_set_reg(&f,mem+MIF_CH6_OFFSET,&f.dss_module.mif[6],6);}
'''
  with tempfile.TemporaryDirectory() as td:
   p=Path(td);(p/'source.c').write_text(code)
   subprocess.run(['cc','-std=c11','-O2','-Wall','-Wextra','-Werror','-Wno-unused-parameter',str(p/'source.c'),'-o',str(p/'source')],check=True)
   rows=[tuple(int(v,16) for v in ln.split()) for ln in subprocess.check_output([str(p/'source')],text=True).splitlines()];assert len(rows)==19
   results.append(rows)
  for p in [path,reg,hdr,platform,mapping]:inputs[str(p.relative_to(ROOT))]=hashlib.sha256(p.read_bytes()).hexdigest()
 return results,inputs
if __name__=='__main__':
 r,i=traces();assert r[0]==r[1];out=ROOT/'work/display-reliability/mif';out.mkdir(parents=True,exist_ok=True)
 (out/'source-traces.json').write_text(json.dumps({'traces':r,'inputs':i},indent=2)+'\n')
 print('\n'.join('%x %x %x'%x for x in r[0]))
