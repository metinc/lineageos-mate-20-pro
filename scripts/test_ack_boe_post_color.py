#!/usr/bin/env python3
"""Compare actual old/new CSC+dither paths, masked updates and bank failures."""
from pathlib import Path
import re,subprocess,tempfile
ROOT=Path(__file__).resolve().parents[1]
roots=[ROOT/'work/reference/huawei-lya-harmony4/dss-full-selected/Code_Opensource/kernel',ROOT/'work/kernel/source']
regpaths=[ROOT/'work/reference/huawei-lya-harmony4/dfc-selected/Code_Opensource/kernel/drivers/hisi/ap/platform/kirin980/soc_dss_interface.h',roots[1]/'drivers/hisi/ap/platform/kirin980/soc_dss_interface.h']
def block(s,start):
 a=s.index(start);b=s.index('{',a);e=b+1;depth=1
 while depth:depth+=(s[e]=='{')-(s[e]=='}');e+=1
 return s[a:e]
# Both primary first-block paths select the whole output pipeline (0xd),
# rather than only OVL bit0. The real direct-sequence test checks this request
# remains inside the MCTL mutex and preserves the upper register bits.
for path in (roots[0]/'drivers/video/fbdev/hisi/dss/overlay/hisi_dss_mctl.c',
             roots[1]/'drivers/video/fbdev/hisi/dss/hisi_overlay_utils.c'):
 text=path.read_text()
 assert 'if (is_first_ov_block)' in text
 assert 'set_bits32(mctl_sys->ov_flush_en[ovl_idx], 0xd, 4, 0)' in text
traces=[]
for n,(root,rp) in enumerate(zip(roots,regpaths)):
 text=(root/'drivers/video/fbdev/hisi/dss/hisi_dpe_utils_dssv501.c').read_text()
 src='\n'.join(block(text,'static int '+k)+';' for k in ('CSC10B_YUV2RGB709_WIDE','CSC10B_RGB2YUV709_WIDE'))+'\n'
 src+='\n'.join(block(text,start) for start in ('static void init_csc10b(','void init_dpp_csc(','void init_dither('))
 for typ in ('hisi_fb_data_type','dpu_fb_data_type'):src=src.replace('struct '+typ,'struct fb')
 for typ in ('hisi_panel_info','dpu_panel_info'):src=src.replace('struct '+typ,'struct panel')
 macros={m[1]:m[0] for m in re.findall(r'^(#define\s+(\w+)\s+[^\n]+)',rp.read_text(),re.M)}
 needed=set(re.findall(r'\b[A-Z][A-Z0-9_]+\b',src)) & macros.keys()
 while True:
  more=set(re.findall(r'\b[A-Z][A-Z0-9_]+\b','\n'.join(macros[k] for k in needed))) & macros.keys()
  if more<=needed:break
  needed|=more
 defs='\n'.join(macros[k] for k in sorted(needed))
 code='''#include <stdio.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#define __iomem
#define DPU_FB_ERR(...) ((void)0)
#define HISI_FB_ERR(...) ((void)0)
#define CSC_ROW 3
#define CSC_COL 5
#define PRIMARY_PANEL_IDX 0
struct panel {unsigned acm_support,arsr1p_sharpness_support,post_scf_support,dither_support;};
struct fb {char *dss_base;struct panel panel_info;unsigned index;};
static char mem[0xc0000];
static void outp32(char *p,unsigned v){printf("%x ffffffff %x\\n",(unsigned)(p-mem),v);}
static void set_reg(char *p,unsigned v,unsigned bits,unsigned shift){unsigned mask=(uint32_t)(((1ULL<<bits)-1)<<shift);printf("%x %x %x\\n",(unsigned)(p-mem),mask,(v<<shift)&mask);}
'''+defs+'\n'+src+'\nint main(void){struct fb f={.dss_base=mem,.panel_info={.arsr1p_sharpness_support=1,.dither_support=1}};init_dpp_csc(&f);init_dither(&f);}\n'
 with tempfile.TemporaryDirectory() as td:
  p=Path(td);(p/'source.c').write_text(code)
  subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror',str(p/'source.c'),'-o',str(p/'source')],check=True)
  traces.append(subprocess.check_output([str(p/'source')],text=True))

rows=[[tuple(int(v,16) for v in line.split()) for line in trace.splitlines()] for trace in traces]
assert len(rows[0])==len(rows[1])==78
changes={new[0]:(old[2],new[2]) for old,new in zip(rows[1],rows[0]) if old!=new}
assert changes=={0x70200:(0x24,5),0x70204:(0x1a,0xb),0x70230:(0,1),0x702a0:(0,1)}
assert all(old[:2]==new[:2] for old,new in zip(rows[1],rows[0]))
expected=','.join('{0x%x,0x%x,0x%x}'%row for row in rows[0])


from collect_lya_usb_reference import fdt_nodes
nodes=fdt_nodes((ROOT/'work/root-recovery-20261111/ufs-reference/live.dtb').read_bytes())
node=nodes['/huawei,lcd_config/lcd_kit_laya_tugl_boe_r66451_6p39_1440plus_cmd']
for k,v in [('arsr1p-sharpness-support',1),('dither-support',1),('acm-support',0)]:
    assert int.from_bytes(node['lcd-kit,'+k],'big')==v
code=r'''
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include "lya-boe-post-color.h"
static unsigned active[0x71000/4],programmed[0x71000/4],view,writes,drop,bad_restore;
static int ready;
static unsigned rd(void *ctx,unsigned off){(void)ctx;if(off==0x7d024)return 0;assert(off<0x71000 && !(off&3));if(off==0x70000)return view;return view?programmed[off/4]:active[off/4];}
static void wr(void *ctx,unsigned off,unsigned value){(void)ctx;assert(off<0x71000 && !(off&3));writes++;if(off==0x70000){if((drop==0x70000 && value) || (bad_restore && !value))return;view=value;}else if(off!=drop)programmed[off/4]=value;}
static int resources(void *ctx){(void)ctx;return ready;}
static const struct lya_post_color_field expected[]={''' + expected + r'''};
static void reset(void){
 memset(active,0xa5,sizeof(active));memset(programmed,0xa5,sizeof(programmed));
 for(unsigned i=0;i<78;i++){const struct lya_post_color_field *f=&expected[i];active[f->offset/4]=programmed[f->offset/4]=(0xa5a5a5a5&~f->mask)|((~f->value)&f->mask);}
 view=writes=ready=bad_restore=0;drop=~0U;
}
static void latch(void){memcpy(active,programmed,sizeof(active));}
int main(void){
 struct lya_pipeline_io io={NULL,rd,wr,resources};struct lya_pipeline_state state={0};unsigned bad=0;
 reset();assert(!lya_boe_post_color_initialize(&io,&state,&bad) && state.staged && !state.faulted && !view);
 for(unsigned i=0;i<78;i++){
  const struct lya_post_color_field *f=&expected[i];
  assert(lya_boe_post_color[i].offset==f->offset && lya_boe_post_color[i].mask==f->mask && lya_boe_post_color[i].value==f->value);
  assert(programmed[f->offset/4]==((0xa5a5a5a5&~f->mask)|f->value));
 }
 struct lya_pipeline_state before=state;assert(lya_boe_post_color_check_active(&io,&before,0)==-EIO && before.faulted);
 latch();assert(!lya_boe_post_color_check_active(&io,&state,&bad) && !state.staged);
 for(unsigned i=0;i<78;i++){
  reset();state=(struct lya_pipeline_state){0};drop=expected[i].offset;
  assert(lya_boe_post_color_initialize(&io,&state,&bad)==-EIO && state.faulted && !view && bad==drop);
  unsigned n=writes;assert(lya_boe_post_color_initialize(&io,&state,0)==-EIO && writes==n);
 }
 for(unsigned i=0;i<78;i++){
  reset();state=(struct lya_pipeline_state){0};assert(!lya_boe_post_color_initialize(&io,&state,0));latch();
  const struct lya_post_color_field *f=&expected[i];active[f->offset/4]^=f->mask&-f->mask;
  assert(lya_boe_post_color_check_active(&io,&state,&bad)==-EIO && state.faulted && bad==f->offset);
 }
 reset();state=(struct lya_pipeline_state){0};drop=0x70000;
 assert(lya_boe_post_color_initialize(&io,&state,&bad)==-EIO && state.faulted && !view);
 reset();state=(struct lya_pipeline_state){0};bad_restore=1;
 assert(lya_boe_post_color_initialize(&io,&state,&bad)==-EIO && state.faulted && view);
 reset();state=(struct lya_pipeline_state){0};ready=-EAGAIN;
 assert(lya_boe_post_color_initialize(&io,&state,0)==-EAGAIN && !writes && !state.staged);
 puts("ACK_BOE_POST_COLOR_HOST_PASS 78_fields_four_intentional_newer_dither_changes_masks_banks_and_faults_checked");
}
'''
with tempfile.TemporaryDirectory() as td:
 p=Path(td);(p/'native.c').write_text(code)
 subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-I',str(ROOT/'device/huawei/lya/ack/display'),str(p/'native.c'),'-o',str(p/'native')],check=True)
 subprocess.run([str(p/'native')],check=True)
