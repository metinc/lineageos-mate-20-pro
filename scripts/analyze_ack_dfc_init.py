#!/usr/bin/env python3
"""Execute actual Huawei DFC constructors/writers for ACK's four RGB formats."""
import hashlib,json,re,subprocess,tempfile
from pathlib import Path
from analyze_ack_hiace_init import ROOT,NEW,OLD,REGS,block

def traces(*, width=1440, height=3120):
 results=[];inputs={}
 for root,reg in zip([NEW,OLD],REGS):
  modern=root==NEW;dss=root/'drivers/video/fbdev/hisi/dss'
  path=dss/('overlay/hisi_dss_dfc.c' if modern else 'hisi_overlay_utils.c');t=path.read_text()
  tool=dss/('overlay/hisi_dss_tool.c' if modern else 'hisi_overlay_utils.c');tt=tool.read_text()
  hdr=dss/('hisi_dss_enum.h' if modern else 'hisi_dss.h');registers=reg.read_text()
  src=block(tt,('bool is_pixel_10bit2dfc(' if modern else 'bool isPixel10Bit2dfc ('))+'\n'
  if modern:src+=block(t,'struct hisi_fb_to_dfc_pixel_fmt')+';\n'+block(t,'struct dfc_config')+';\n'+block(t,'static struct hisi_fb_to_dfc_pixel_fmt hisi_dfc_fmt')+';\n'
  starts=['static int hisi_pixel_format_hal2dfc(', 'static int hisi_rb_swap(', 'static int hisi_uv_swap(', 'static int hisi_dfc_get_bpp(', ('static bool is_need_rect_clip(' if modern else 'static bool isNeedRectClip(')]
  if modern:starts+=['static void hisi_dss_config_dfc_value(']
  starts+=['int hisi_dss_rdfc_config(', ('void hisi_dss_dfc_set_reg(' if modern else 'static void hisi_dss_dfc_set_reg(')]
  src+='\n'.join(block(t,s) for s in starts);src=re.sub(r'struct (?:dpu|hisi)_fb_data_type','struct fb',src)
  types=block(hdr.read_text(),'enum hisi_fb_pixel_format')+';\n'+block(registers,'enum dss_dfc_format')+';\n'+block(registers,'typedef struct dss_dfc {')+' dss_dfc_t;\n'
  macros={m[1]:m[0] for m in re.findall(r'^(#define\s+(\w+)\s+[^\n]+)',registers,re.M)}
  needed=set(re.findall(r'\b[A-Z][A-Z0-9_]+\b',src))&macros.keys()
  code=r'''
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <stddef.h>
#include <errno.h>
#define __iomem
#define DPU_FB_ERR(...) ((void)0)
#define DPU_FB_DEBUG(...) ((void)0)
#define HISI_FB_ERR(...) ((void)0)
#define HISI_FB_DEBUG(...) ((void)0)
#define dpu_check_and_return(c,r,...) do{if(c)return(r);}while(0)
#define EXTERNAL_PANEL_IDX 1
static char mem[0x80000];
struct fb;
static unsigned set_bits32(unsigned old,unsigned v,unsigned bits,unsigned shift){unsigned m=(uint32_t)(((1ULL<<bits)-1)<<shift);return(old&~m)|((v<<shift)&m);}
static void emit(struct fb *f,char *p,unsigned v,unsigned bits,unsigned shift){(void)f;unsigned m=(uint32_t)(((1ULL<<bits)-1)<<shift);printf("%x %x %x\n",(unsigned)(p-mem),m,(v<<shift)&m);}
'''+ '\n'.join(macros[k] for k in sorted(needed))+'\n'+ '\n'.join(re.search(r'^#define '+k+r'\([^\n]+',registers,re.M).group(0) for k in ['DSS_WIDTH','DSS_HEIGHT'])+'\n'+types+r'''
typedef struct {int x,y,w,h;} dss_rect_t;
typedef struct {int left,top,right,bottom;} dss_rect_ltrb_t;
typedef struct {int chn_idx;struct {unsigned format,bpp;} img;} dss_layer_t;
struct fb {int index;struct {dss_dfc_t dfc[12];unsigned dfc_used[12];} dss_module;void(*set_reg)(struct fb*,char*,unsigned,unsigned,unsigned);};
'''
  pinned=[path,tool,hdr,reg]
  if modern:
   flags=dss/'overlay/hisi_overlay_utils_struct.h';online=dss/'hisi_overlay_online.c'
   f=block(flags.read_text(),'struct hisi_ov_compose_flag');assert re.search(r'bool rdma_stretch_enable;\s*bool has_base;\s*bool csc_needed;',f)
   assert 'ov_compose_flag = { false, false, true, enable_cmdlist }' in online.read_text()
   code+=f+';\n';pinned += [flags,online]
  code+=src+r'''
int main(void){unsigned formats[]={HISI_FB_PIXEL_FORMAT_BGRA_8888,HISI_FB_PIXEL_FORMAT_BGRX_8888,HISI_FB_PIXEL_FORMAT_RGBA_8888,HISI_FB_PIXEL_FORMAT_RGBX_8888};
 for(unsigned i=0;i<4;i++){struct fb f={.set_reg=emit};dss_layer_t l={.chn_idx=6,.img={formats[i],4}};dss_rect_t rect={0,0,WIDTH,HEIGHT};dss_rect_ltrb_t clip={0};
'''+(' struct hisi_ov_compose_flag flags={.csc_needed=true};if(hisi_dss_rdfc_config(&f,&l,&rect,clip,&flags))return 1;' if modern else ' if(hisi_dss_rdfc_config(&f,&l,&rect,clip))return 1;')+r'''
 hisi_dss_dfc_set_reg(&f,mem+0x50100,&f.dss_module.dfc[6]);}}
'''
  with tempfile.TemporaryDirectory() as td:
   p=Path(td);(p/'source.c').write_text(code)
   subprocess.run(['cc',f'-DWIDTH={width}',f'-DHEIGHT={height}','-std=c11','-O2','-Wall','-Wextra','-Werror','-Wno-unused-parameter','-Wno-sign-compare',str(p/'source.c'),'-o',str(p/'source')],check=True)
   rows=[tuple(int(v,16) for v in ln.split()) for ln in subprocess.check_output([str(p/'source')],text=True).splitlines()];assert len(rows)==40
   results.append([rows[i:i+10] for i in range(0,40,10)])
  for p in pinned:inputs[str(p.relative_to(ROOT))]=hashlib.sha256(p.read_bytes()).hexdigest()
 return results,inputs
if __name__=='__main__':
 r,i=traces();assert r[0]==r[1];out=ROOT/'work/display-reliability/dfc';out.mkdir(parents=True,exist_ok=True)
 (out/'source-traces.json').write_text(json.dumps({'traces':r,'inputs':i},indent=2)+'\n')
 for name,rows in zip(['ARGB','XRGB','ABGR','XBGR'],r[0]):print(name, '\n'.join('%x %x %x'%x for x in rows))
