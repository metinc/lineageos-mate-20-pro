#!/usr/bin/env python3
"""Trace actual Huawei linear-RGB RDMA assignment bodies and register writers.

Geometry/address calculation inputs are explicit fixtures, not a complete vendor
composition pipeline. Seed inherited CH_CTL/DMA_BUF_CTRL to expose preserved state.
"""
import hashlib,json,re,subprocess,tempfile
from pathlib import Path
from analyze_ack_hiace_init import ROOT,NEW,OLD,REGS,block

def traces(buffer_ctrl=0x1020304, *, width=1440, height=3120):
 assert isinstance(buffer_ctrl,int) and 0<=buffer_ctrl<=0xffffffff
 results=[];inputs={}
 for root,reg in zip([NEW,OLD],REGS):
  modern=root==NEW;dss=root/'drivers/video/fbdev/hisi/dss'
  path=dss/('overlay/hisi_dss_rdma.c' if modern else 'hisi_overlay_utils.c');t=path.read_text();registers=reg.read_text()
  types=block(registers,'typedef struct dss_rdma {')+' dss_rdma_t;\n'
  # Both sources' linear assignment bodies consume these calculated positions.
  if modern:
   for name in ['dss_rdma_oft_pos','dss_rdma_mask_pos','rdma_config_param']:types+=block(t,'struct '+name+' {')+';\n'
   constructor=block(t,'static void set_dma(')
   extra=block(t,'static void set_rdma_afbcd_reg(')
   writer=block(t,'void hisi_dss_rdma_set_reg(')
  else:
   full=block(t,'int hisi_dss_rdma_config(');a=full.rindex('\tdma->oft_x0 =');b=full.index('\n\n\n\tif (is_yuv_semi_planar',a)
   # Keep the actual source assignment sequence, including all masks/shifts.
   constructor='static void construct(dss_rdma_t *dma,dss_layer_t *layer,struct params *p){\n'+''.join('unsigned '+n+'=p->'+n+';\n' for n in ['stretch_size_vrt','stretched_line_num','rdma_format','mmu_enable','rdma_transform','src_rect_mask_enable','rdma_addr','rdma_stride','l2t_interleave_n','stretched_stride','rdma_data_num'])+'struct pos rdma_oft_pos=p->pos;struct mask rdma_mask_pos={0};\n'+full[a:b]+'\n}'
   extra='static void hisi_dss_hfbcd_set_reg(struct fb *f,char *b,dss_rdma_t *d){(void)f;(void)b;(void)d;abort();}'
   writer=block(t,'static void hisi_dss_rdma_set_reg(')
  src=block(t,'void hisi_dss_rdma_init(')+'\n'+constructor+'\n'+extra+'\n'+writer
  src=re.sub(r'struct (?:dpu|hisi)_fb_data_type','struct fb',src)
  macros={m[1]:m[0] for m in re.findall(r'^(#define\s+(\w+)\s+[^\n]+)',registers,re.M)}
  needed=set(re.findall(r'\b[A-Z][A-Z0-9_]+\b',src))&macros.keys()
  code=r'''
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <stddef.h>
#include <stdlib.h>
#include <string.h>
#define __iomem
#define DPU_FB_ERR(...) ((void)0)
#define DPU_FB_DEBUG(...) ((void)0)
#define HISI_FB_ERR(...) ((void)0)
#define HISI_FB_DEBUG(...) ((void)0)
#define dpu_check_and_no_retval(c,...) do{if(c)return;}while(0)
#define CAP_TILE 1
#define BITS_PER_BYTE 8
static char mem[0xb0000];
struct fb;
static unsigned set_bits32(unsigned old,unsigned v,unsigned bits,unsigned shift){unsigned m=(uint32_t)(((1ULL<<bits)-1)<<shift);return(old&~m)|((v<<shift)&m);}
static unsigned inp32(const char *p){unsigned off=p-mem;return off==0x500d4?0xf000:off==0x50800?0x1020304:0;}
static void emit(struct fb *f,char *p,unsigned v,unsigned bits,unsigned shift){(void)f;unsigned m=(uint32_t)(((1ULL<<bits)-1)<<shift);printf("%x %x %x\n",(unsigned)(p-mem),m,(v<<shift)&m);}
typedef struct {int x,y,w,h;} dss_rect_t;
typedef struct {int left,top,right,bottom;} dss_rect_ltrb_t;
typedef struct {unsigned need_cap;} dss_layer_t;
struct pos {int rdma_oft_x0,rdma_oft_y0,rdma_oft_x1,rdma_oft_y1;};
struct mask {int rdma_mask_x0,rdma_mask_y0,rdma_mask_x1,rdma_mask_y1;};
struct params {unsigned stretch_size_vrt,stretched_line_num,rdma_format,mmu_enable,rdma_transform,src_rect_mask_enable,rdma_addr,rdma_stride,l2t_interleave_n,stretched_stride,rdma_data_num;struct pos pos;};
'''+ '\n'.join(macros[k] for k in sorted(needed))+'\n'+types+r'''
struct fb {void(*set_reg)(struct fb*,char*,unsigned,unsigned,unsigned);};
'''+src+r'''
int main(void){struct fb f={.set_reg=emit};dss_layer_t layer={0};
 for(unsigned n=0;n<4;n++){dss_rdma_t dma;hisi_dss_rdma_init(mem+0x50000,&dma);
 unsigned fmt=(n&1)?6:5,addr=n<2?0x40000000:0x44000000,stride=n<2?WIDTH*4:WIDTH*4+128;
'''+(' struct rdma_config_param p={.stretch_size_vrt=HEIGHT-1,.rdma_format=fmt,.rdma_addr=addr,.rdma_stride=stride,.rdma_data_num=WIDTH/4*HEIGHT,.rdma_oft_pos={0,0,WIDTH/4-1,HEIGHT-1}};set_dma(&dma,&layer,&p);' if modern else ' struct params p={.stretch_size_vrt=HEIGHT-1,.rdma_format=fmt,.rdma_addr=addr,.rdma_stride=stride,.rdma_data_num=WIDTH/4*HEIGHT,.pos={0,0,WIDTH/4-1,HEIGHT-1}};construct(&dma,&layer,&p);')+r'''
 hisi_dss_rdma_set_reg(&f,mem+0x50000,&dma);}}
'''
  code=code.replace('off==0x50800?0x1020304:0',f'off==0x50800?0x{buffer_ctrl:x}:0')
  with tempfile.TemporaryDirectory() as td:
   p=Path(td);(p/'source.c').write_text(code)
   subprocess.run(['cc',f'-DWIDTH={width}',f'-DHEIGHT={height}','-std=c11','-O2','-Wall','-Wextra','-Werror','-Wno-unused-parameter',str(p/'source.c'),'-o',str(p/'source')],check=True)
   rows=[tuple(int(v,16) for v in ln.split()) for ln in subprocess.check_output([str(p/'source')],text=True).splitlines()];assert len(rows)==68
   results.append([rows[i:i+17] for i in range(0,68,17)])
  for p in [path,reg]:inputs[str(p.relative_to(ROOT))]=hashlib.sha256(p.read_bytes()).hexdigest()
 return results,inputs
if __name__=='__main__':
 r,i=traces();assert r[0]==r[1];out=ROOT/'work/display-reliability/rdma';out.mkdir(parents=True,exist_ok=True)
 (out/'source-traces.json').write_text(json.dumps({'traces':r,'inputs':i},indent=2)+'\n')
 print('\n'.join('%x %x %x'%x for x in r[0][0]))
