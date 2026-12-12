#!/usr/bin/env python3
"""Compare native color writes with both actual Huawei initializers and faults."""
from pathlib import Path
import re,subprocess,tempfile
from ack_boe_color_profile import ROOT,profile,header
roots=[ROOT/'work/reference/huawei-lya-harmony4/dss-full-selected/Code_Opensource/kernel',ROOT/'work/kernel/source']
regs=[ROOT/'work/reference/huawei-lya-harmony4/dfc-selected/Code_Opensource/kernel/drivers/hisi/ap/platform/kirin980/soc_dss_interface.h',roots[1]/'drivers/hisi/ap/platform/kirin980/soc_dss_interface.h']
def block(s,start):
 a=s.index(start);b=s.index('{',a);e=b+1;depth=1
 while depth:depth+=(s[e]=='{')-(s[e]=='}');e+=1
 return s[a:e]
rows,_=profile()
from analyze_ack_boe_color_inputs import tables,PANELS
vals=tables(PANELS[0]);arrays='\n'.join('static uint32_t '+k+'[]={'+','.join(map(str,v))+'};' for k,v in vals.items())
for root,rp in zip(roots,regs):
 text=(root/'drivers/video/fbdev/hisi/dss/hisi_dpe_utils_dssv501.c').read_text()
 src='\n'.join(block(text,start) for start in ['static void degamma_set_lut(','static void gamma_set_lut(','static void gamma_pre_set_lut(','static uint32_t get_color_temp_rectify(','void init_igm_gmp_xcc_gm('])
 for a in ('hisi_fb_data_type','dpu_fb_data_type'):src=src.replace('struct '+a,'struct fb')
 for a in ('hisi_panel_info','dpu_panel_info'):src=src.replace('struct '+a,'struct panel')
 src=src.replace('effect_info[pinfo->disp_panel_id]','effect_info').replace('effect_updated_flag[pinfo->disp_panel_id]','effect_updated_flag')
 macros={m[1]:m[0] for m in re.findall(r'^(#define\s+(\w+)\s+[^\n]+)',rp.read_text(),re.M)}
 needed=set(re.findall(r'\b[A-Z][A-Z0-9_]+\b',src)) & macros.keys()
 while True:
  more=set(re.findall(r'\b[A-Z][A-Z0-9_]+\b','\n'.join(macros[k] for k in needed))) & macros.keys()
  if more<=needed:break
  needed|=more
 code=r'''
#include <stdio.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#define __iomem
#define DPU_FB_ERR(...) ((void)0)
#define HISI_FB_ERR(...) ((void)0)
#define DPU_FB_INFO(...) ((void)0)
#define HISI_FB_INFO(...) ((void)0)
#define PRIMARY_PANEL_IDX 0
#define CHANGE_MAX 100
#define spin_lock(x) ((void)(x))
#define spin_unlock(x) ((void)(x))
#define dpufb_use_dynamic_gamma(a,b) 0
#define dpufb_use_dynamic_degamma(a,b) 0
#define hisifb_use_dynamic_gamma(a,b) 0
#define hisifb_use_dynamic_degamma(a,b) 0
static unsigned xcc_cnt_cofe=12,gmp_cnt_cofe=4913,g_comform_value,g_gmp_State;
static unsigned g_led_rg_csc_value[]={32768,0,0,0,32768,0,0,0,32768};
static int g_gmp_effect_lock;
#define DISCOUNT_COEFFICIENT(v) discount_coefficient(v)
static unsigned discount_coefficient(unsigned v){(void)v;return 100;}
struct lcp_info {unsigned gmp_enable;unsigned *gmp_table_low32,*gmp_table_high4;};
struct panel {
 unsigned gamma_support,xcc_support,gmp_support,color_temp_rectify_support,color_temp_rectify_R,color_temp_rectify_G,color_temp_rectify_B;
 unsigned xcc_table_len,xcc_pre_support,xcc_pre_table_len,gmp_lut_table_len,gamma_pre_support;
 unsigned igm_lut_table_len,gamma_lut_table_len,gamma_pre_lut_table_len;
 unsigned *xcc_table,*xcc_pre_table,*gmp_lut_table_low32bit,*gmp_lut_table_high4bit;
 unsigned *igm_lut_table_R,*igm_lut_table_G,*igm_lut_table_B;
 unsigned *gamma_lut_table_R,*gamma_lut_table_G,*gamma_lut_table_B;
 unsigned *gamma_pre_lut_table_R,*gamma_pre_lut_table_G,*gamma_pre_lut_table_B;
};
struct fb {char *dss_base;struct panel panel_info;unsigned index,gmp_online_set_reg_count,display_effect_flag,effect_gmp_update_flag,effect_gmp_copy_status;struct {struct lcp_info lcp;} effect_info;struct {unsigned gmp_effect_updated;} effect_updated_flag;};
static char mem[0xc0000];static unsigned seed;
static void outp32(char *p,unsigned v){printf("%x ffffffff %x\n",(unsigned)(p-mem),v);}
static void set_reg(char *p,unsigned v,unsigned bits,unsigned shift){unsigned mask=(uint32_t)(((1ULL<<bits)-1)<<shift);printf("%x %x %x\n",(unsigned)(p-mem),mask,(v<<shift)&mask);}
static unsigned inp32(char *p){(void)p;return seed;}
'''+ '\n'.join(macros[k] for k in sorted(needed))+'\n'+arrays+'\n'+src+r'''
int main(int argc,char **argv){(void)argv;seed=argc-1;
 struct fb f={.dss_base=mem,.panel_info={.gamma_support=1,.xcc_support=1,.gmp_support=1,
 .xcc_table_len=12,.gmp_lut_table_len=4913,.igm_lut_table_len=257,.gamma_lut_table_len=257,
 .xcc_table=xcc_table,.gmp_lut_table_low32bit=gmp_lut_table_low32bit,.gmp_lut_table_high4bit=gmp_lut_table_high4bit,
 .igm_lut_table_R=igm_lut_table_R,.igm_lut_table_G=igm_lut_table_G,.igm_lut_table_B=igm_lut_table_B,
 .gamma_lut_table_R=gamma_lut_table_R,.gamma_lut_table_G=gamma_lut_table_G,.gamma_lut_table_B=gamma_lut_table_B}};
 init_igm_gmp_xcc_gm(&f);}
'''
 with tempfile.TemporaryDirectory() as td:
  p=Path(td);(p/'source.c').write_text(code)
  subprocess.run(['cc','-std=c11','-O2','-Wall','-Wextra','-Werror','-Wno-unused-variable','-Wno-unused-but-set-variable',str(p/'source.c'),'-o',str(p/'source')],check=True)
  for seed in [0,1]:
   trace=subprocess.check_output([str(p/'source')]+(['1'] if seed else []),text=True)
   actual=[tuple(int(v,16) for v in ln.split()) for ln in trace.splitlines()]
   expected=[(off,mask,(1-seed) if flags&3 else value) for off,mask,value,flags in rows]
   assert len(actual)==len(expected)
   endpoints={0x71200,0x71600,0x71a00,0x78200,0x78600,0x78a00}
   for a,b in zip(actual,expected):
    if b[0] in endpoints:
     assert b[1]==0xffff and a==(b[0],0xffffffff,b[2])
    else:assert a==b,(a,b)

print('ACK_BOE_COLOR_SOURCE_PASS 10621_writes_both_sources_both_selector_seeds')
code=r'''
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include "lya-boe-color-lut.h"
static unsigned active[0xc0000/4],program[0xc0000/4],view,step,drop,deny_restore;
static int readiness;
static unsigned rd(void *ctx,unsigned off){(void)ctx;if(off==0x7d024)return 0;if(off==0x70000)return view;assert(off<0xc0000 && !(off&3));return view?program[off/4]:active[off/4];}
static void wr(void *ctx,unsigned off,unsigned value){(void)ctx;
 if(off==0x70000){if(deny_restore && !value)return;view=value;return;}
 assert(off<0xc0000 && !(off&3));if(step++!=drop)program[off/4]=value;
}
static int ready(void *ctx){(void)ctx;return readiness;}
static void reset(unsigned seed){
 memset(active,0xa5,sizeof(active));memset(program,0xa5,sizeof(program));
 view=step=readiness=deny_restore=0;drop=~0U;
 for(unsigned i=0;i<10621;i++){
  const struct lya_color_field *f=&lya_boe_color_profile[i];
  program[f->offset/4]=active[f->offset/4]=(0xa5a5a5a5&~f->mask)|(~f->value&f->mask);
 }
 program[0x70950/4]|=1;program[0x70600/4]|=3;
 for(unsigned i=0;i<10621;i++){const struct lya_color_field *f=&lya_boe_color_profile[i];if(f->flags&3){program[f->offset/4]=(program[f->offset/4]&~1U)|seed;active[f->offset/4]=(active[f->offset/4]&~1U)|seed;}}
}
int main(void){
 struct lya_pipeline_io io={0,rd,wr,ready};unsigned bad=0;
 for(unsigned seed=0;seed<2;seed++){
  reset(seed);for(unsigned i=0;i<10621;i++){const struct lya_color_field *f=&lya_boe_color_profile[i];if(f->flags&3)program[f->offset/4]^=1;}struct lya_color_state s={0};assert(!lya_boe_color_initialize(&io,&s,&bad) && !view && s.pipeline.staged);
  for(unsigned k=0;k<3;k++)assert(s.selector[k]==1-seed);
  for(unsigned i=0;i<10621;i++){const struct lya_color_field *f=&lya_boe_color_profile[i];if(f->mask==0xffff)assert((program[f->offset/4]>>16)==0xa5a5);}
  struct lya_color_state before=s;assert(lya_boe_color_check_active(&io,&before,0)==-EIO);
  memcpy(active,program,sizeof(active));
  /* Once selected, SRAM reads expose an unrelated AP window in both DPP views. */
  for(unsigned i=0;i<10621;i++){const struct lya_color_field *f=&lya_boe_color_profile[i];if(f->flags&16)active[f->offset/4]^=f->mask;}
  assert(!lya_boe_color_check_active(&io,&s,&bad) && !s.pipeline.staged);
 }
 for(unsigned i=0;i<10621;i++){
  reset(0);drop=i;struct lya_color_state s={0};
  int ret=lya_boe_color_initialize(&io,&s,&bad);
  assert(ret==-EIO && !view);
  assert(s.pipeline.faulted && bad==lya_boe_color_profile[i].offset);
  unsigned n=step;assert(lya_boe_color_initialize(&io,&s,0)==-EIO && step==n);
 }
 for(unsigned i=0;i<10621;i++){
  const struct lya_color_field *f=&lya_boe_color_profile[i];if(!(f->flags&4) || (f->flags&16))continue;
  reset(0);struct lya_color_state s={0};assert(!lya_boe_color_initialize(&io,&s,0));memcpy(active,program,sizeof(active));
  active[f->offset/4]^=f->mask&-f->mask;
  assert(lya_boe_color_check_active(&io,&s,&bad)==-EIO && s.pipeline.faulted && bad==f->offset);
 }
 for(unsigned k=0;k<3;k++){
  reset(0);struct lya_color_state missing={0};assert(!lya_boe_color_initialize(&io,&missing,0));
  memcpy(active,program,sizeof(active));missing.verified_words[k]--;
  assert(lya_boe_color_check_active(&io,&missing,0)==-EIO && missing.pipeline.faulted);
 }
 reset(0);struct lya_color_state s={0};readiness=-EAGAIN;
 assert(lya_boe_color_initialize(&io,&s,0)==-EAGAIN && !step && !s.pipeline.staged);
 reset(0);deny_restore=1;
 assert(lya_boe_color_initialize(&io,&s,&bad)==-EIO && s.pipeline.faulted && view && bad==0x70000);
 puts("ACK_BOE_COLOR_LUT_HOST_PASS all_writes_preselection_sram_active_controls_selector_seeds_and_sticky_faults");
}
'''
with tempfile.TemporaryDirectory() as td:
 p=Path(td);(p/'native.c').write_text(code);(p/'lya-boe-color-profile.h').write_bytes(header()[0])
 subprocess.run(['cc','-std=c11','-O2','-Wall','-Wextra','-Werror','-I'+str(p),'-I'+str(ROOT/'device/huawei/lya/ack/display'),str(p/'native.c'),'-o',str(p/'native')],check=True)
 subprocess.run([str(p/'native')],check=True)
