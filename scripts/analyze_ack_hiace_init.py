#!/usr/bin/env python3
"""Execute actual V501 HIACE initializers against a tracing register model."""
from pathlib import Path
import hashlib,json,re,subprocess,tempfile
ROOT=Path(__file__).resolve().parents[1]
NEW=ROOT/'work/reference/huawei-lya-harmony4/dss-full-selected/Code_Opensource/kernel'
OLD=ROOT/'work/kernel/source'
REGS=[ROOT/'work/reference/huawei-lya-harmony4/dfc-selected/Code_Opensource/kernel/drivers/hisi/ap/platform/kirin980/soc_dss_interface.h',OLD/'drivers/hisi/ap/platform/kirin980/soc_dss_interface.h']
def block(text,start):
 a=text.index(start);b=text.index('{',a);e=b+1;depth=1
 while depth:depth+=(text[e]=='{')-(text[e]=='}');e+=1
 return text[a:e]
def traces():
 results=[];inputs={}
 for root,reg in zip([NEW,OLD],REGS):
  dss=root/'drivers/video/fbdev/hisi/dss';p=dss/'hisi_display_effect_dssv501.c';text=p.read_text()
  src=block(text,'void init_noisereduction(')+'\n'+block(text,'void init_hiace(')
  if root==NEW:
   common=dss/'hisi_display_effect.c';t=common.read_text();src=block(t,'uint32_t get_fixed_point_offset(')+'\n'+block(t,'void hiace_size_config(')+'\n'+src
   inputs[str(common.relative_to(ROOT))]=hashlib.sha256(common.read_bytes()).hexdigest()
  else:src=block(text,'static inline uint32_t get_fixed_point_offset(')+'\n'+src
  src=re.sub(r'struct (?:dpu|hisi)_panel_info','struct panel',src)
  src=re.sub(r'struct (?:dpu|hisi)_fb_data_type','struct fb',src)
  src=src.replace('effect_info[pinfo->disp_panel_id]','effect_info').replace('effect_info[dpufd->panel_info.disp_panel_id]','effect_info')
  fields=sorted(set(re.findall(r'hiace_param->(\w+)',src)+re.findall(r'\.hiace\.(\w+)',src)))
  macros={m[1]:m[0] for m in re.findall(r'^(#define\s+(\w+)\s+[^\n]+)',reg.read_text(),re.M)}
  needed=set(re.findall(r'\b[A-Z][A-Z0-9_]+\b',src))&macros.keys()
  while True:
   more=set(re.findall(r'\b[A-Z][A-Z0-9_]+\b','\n'.join(macros[k] for k in needed)))&macros.keys()
   if more<=needed:break
   needed|=more
  code=r'''
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <stddef.h>
#define __iomem
#define DPU_FB_ERR(...) ((void)0)
#define DPU_FB_INFO(...) ((void)0)
#define HISI_FB_ERR(...) ((void)0)
#define HISI_FB_INFO(...) ((void)0)
#define DEBUG_EFFECT_LOG(...) ((void)0)
#define DEBUG_EFFECT_ENTRY 1
#define PRIMARY_PANEL_IDX 0
#define MAX(a,b) ((a)>(b)?(a):(b))
#define XBLOCKNUM 6
#define YBLOCKNUM 6
#define round(a,b) (((a)+(b)-1)/(b))
#define HZ 100
#define jiffies 0
#define time_after(a,b) 0
static unsigned g_debug_effect,seed;
static char mem[0x80000];
static void set_reg(char *p,unsigned v,unsigned bits,unsigned shift){unsigned m=(uint32_t)(((1ULL<<bits)-1)<<shift);printf("%x %x %x\n",(unsigned)(p-mem),m,(v<<shift)&m);}
static void outp32(char *p,unsigned v){set_reg(p,v,32,0);}
static unsigned inp32(char *p){unsigned off=p-mem;return (off==0x6f01c || off==0x6f024)?seed:0;}
'''+ '\n'.join(macros[k] for k in sorted(needed))+'\nstruct hiace_info {unsigned '+','.join(fields)+';};\n'+r'''
struct panel {unsigned xres,yres,hiace_support,noisereduction_support,disp_panel_id;struct {int ilhist_sft;} hiace_param;};
struct fb {char *dss_base;unsigned index;struct panel panel_info;struct {struct hiace_info hiace;} effect_info;};
static void init_hdr10_lut(struct fb *f){(void)f;}
'''+src+r'''
int main(int argc,char **argv){(void)argv;seed=argc-1;struct fb f={.dss_base=mem,.panel_info={.xres=1440,.yres=3120,.hiace_support=1,.noisereduction_support=0}};init_hiace(&f);}
'''
  with tempfile.TemporaryDirectory() as td:
   p1=Path(td);(p1/'trace.c').write_text(code)
   subprocess.run(['cc','-std=c11','-O2','-Wall','-Wextra','-Werror','-Wno-unused-variable','-Wno-unused-but-set-variable',str(p1/'trace.c'),'-o',str(p1/'trace')],check=True)
   results.append([[tuple(int(v,16) for v in line.split()) for line in subprocess.check_output([str(p1/'trace')]+(['1'] if seed else []),text=True).splitlines()] for seed in [0,1]])
  for q in [p,reg]:inputs[str(q.relative_to(ROOT))]=hashlib.sha256(q.read_bytes()).hexdigest()
 return results,inputs
if __name__=='__main__':
 result,inputs=traces();out=ROOT/'work/display-reliability/hiace';out.mkdir(parents=True,exist_ok=True)
 (out/'source-traces.json').write_text(json.dumps({'traces':result,'inputs':inputs},indent=2)+'\n')
 for label,r in zip(['new','old'],result):
  print(label,len(r[0]));print('\n'.join('%x %x %x'%row for row in r[0]))
