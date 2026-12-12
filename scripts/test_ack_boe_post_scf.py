#!/usr/bin/env python3
"""Execute both Huawei post-scaler initializers and test native bank failures."""
from pathlib import Path
import re,subprocess,tempfile
ROOT=Path(__file__).resolve().parents[1]
roots=[ROOT/'work/reference/huawei-lya-harmony4/dss-full-selected/Code_Opensource/kernel',ROOT/'work/kernel/source']
regpaths=[ROOT/'work/reference/huawei-lya-harmony4/dfc-selected/Code_Opensource/kernel/drivers/hisi/ap/platform/kirin980/soc_dss_interface.h',roots[1]/'drivers/hisi/ap/platform/kirin980/soc_dss_interface.h']
def block(s,start):
 a=s.index(start);b=s.index('{',a);e=b+1;depth=1
 while depth:depth+=(s[e]=='{')-(s[e]=='}');e+=1
 return s[a:e]
from collect_lya_usb_reference import fdt_nodes
props=fdt_nodes((ROOT/'work/root-recovery-20261111/ufs-reference/live.dtb').read_bytes())['/huawei,lcd_config/lcd_kit_laya_tugl_boe_r66451_6p39_1440plus_cmd']
assert int.from_bytes(props['lcd-kit,panel-xres'],'big')==1440
assert int.from_bytes(props['lcd-kit,panel-yres'],'big')==3120
for root in roots:
 header=(root/'drivers/video/fbdev/hisi/dss/hisi_overlay_utils_dssv501.h').read_text()
 assert re.search(r'#define\s+HISI_DSS_DPP_MAX_SUPPORT_BIT\s+\(0x7ff\)',header)
 enum=(root/'drivers/video/fbdev/hisi/dss/hisi_overlay_cmdlist_utils.h').read_text()
 assert 'DPP_MODULE_POST_SCF = 0' in enum

# Both vendor paths first configure the scaler and then apply the frame rectangle.
from ack_boe_register_profile import registers

display = ROOT / 'device/huawei/lya/ack/display'
fhd_fields = dict((offset, value)
                  for header, table in [('lya-boe-dpp-dbuf.h', 'lya_boe_dpp_dbuf_fields'),
                                        ('lya-boe-post-scf.h', 'lya_boe_post_scf')]
                  for offset, _, value in registers(display / header, table, True))
geometry_fields = {
    'dbuf_frm_size': 0x6d000, 'dbuf_frm_hsize': 0x6d004,
    'dpp_img_size_bef_sr': 0x7000c, 'dpp_img_size_aft_sr': 0x70010,
    'ihleft': 0x70a00, 'ihright': 0x70a04, 'ihleft1': 0x70a08,
    'ihright1': 0x70a0c, 'ivtop': 0x70a10, 'ivbottom': 0x70a14,
    'ihinc': 0x70a1c, 'ivinc': 0x70a20, 'mode': 0x70a24,
}
assert int.from_bytes(props['lcd-kit,cascade-ic-support'], 'big') == 0
assert int.from_bytes(props['lcd-kit,arsr1p-sharpness-support'], 'big') == 1
scale_model = r'''#include <stdio.h>
#include <stdint.h>
#include <errno.h>
#define HISI_DSS_SUPPORT_DPP_MODULE_BIT(x) 1
#define PRIMARY_PANEL_IDX 0
#define HISI_FB_DEBUG(...)
#define DPU_FB_DEBUG(...)
#define HISI_FB_ERR(...)
#define DPU_FB_ERR(...)
#define ARSR1P_INC_FACTOR 65536
#define DSS_WIDTH(n) ((n)-1)
#define DSS_HEIGHT(n) ((n)-1)
typedef struct { int x,y,w,h; } dss_rect_t;
typedef struct { dss_rect_t res_updt_rect,dirty_rect; int rog_width,rog_height; } dss_overlay_t;
struct panel { int xres,yres,cascadeic_support,arsr1p_sharpness_support; };
static uint32_t set_bits32(uint32_t old,uint32_t value,unsigned width,unsigned shift) {
  uint32_t mask=((1ULL << width)-1)<<shift;
  return (old & ~mask) | ((value<<shift) & mask);
}
typedef struct { uint32_t dbuf_frm_hsize,dbuf_frm_size,dbuf_used,dpp_img_size_aft_sr,dpp_img_size_bef_sr,dpp_used,ihinc,ihleft,ihleft1,ihright,ihright1,ivbottom,ivinc,ivtop,mode,uv_offset; } dss_arsr1p_t;
struct fb {int index; struct panel panel_info; dss_overlay_t ov_req_prev; struct { dss_arsr1p_t post_scf; int post_scf_used; } dss_module; };
'''
for root in roots:
    dss = root / 'drivers/video/fbdev/hisi/dss'
    effects = (dss / 'hisi_display_effect_dssv501.c').read_text()
    overlay = (dss / 'hisi_overlay_utils_dssv501.c').read_text()
    scale = block(overlay, 'int hisi_dss_post_scf_config(')
    scale += '\n' + block(effects, 'int hisi_arsr1p_set_rect(')
    for prefix in ('dpu', 'hisi'):
        scale = scale.replace(prefix + '_fb_data_type', 'fb').replace(prefix + '_panel_info', 'panel')
    limits = re.findall(r'^#define ARSR1P_(?:MIN_SIZE|MAX_SIZE|MAX_SRC_WIDTH_SIZE)\b[^\n]+', effects, re.M)
    main = '''
int main(void) {
    struct fb f = {.panel_info = {.xres=1440, .yres=3120, .arsr1p_sharpness_support=1}};
    dss_overlay_t req = {.res_updt_rect={0,0,1080,2340}, .rog_width=1080, .rog_height=2340};
    dss_arsr1p_t *post = &f.dss_module.post_scf;
    if (hisi_dss_post_scf_config(&f, &req) || !f.dss_module.post_scf_used ||
        hisi_arsr1p_set_rect(&f, &req, post, &f.panel_info)) return 1;
'''
    main += ''.join(f'    if (post->{field} != {fhd_fields[offset]}U) return 2;\n'
                    for field, offset in geometry_fields.items()) + '    return 0;\n}\n'
    with tempfile.TemporaryDirectory() as tmp:
        binary = Path(tmp) / 'scale'
        subprocess.run(['cc', '-std=c11', '-Wall', '-Werror', '-x', 'c', '-', '-o', str(binary)],
                       input='\n'.join([scale_model, *limits, scale, main]), text=True, check=True)
        subprocess.run([binary], check=True)

traces=[]
for n,(root,rp) in enumerate(zip(roots,regpaths)):
 dss=root/'drivers/video/fbdev/hisi/dss'
 text=(dss/'hisi_dpe_utils_dssv501.c').read_text()
 overlay=(dss/'hisi_overlay_utils_dssv501.c').read_text()
 src='\n'.join(block(overlay,'static const int '+k)+';' for k in ('COEF_AUV_SCL_UP_TAP4','COEF_Y_SCL_UP_TAP6'))+'\n'
 src+='\n'.join(block(overlay,start) for start in ('int hisi_dss_arsr1p_write_coefs(','int hisi_dss_post_scl_load_filter_coef('))+'\n'
 src+=block(text,'void init_post_scf(')
 for typ in ('hisi_fb_data_type','dpu_fb_data_type'):src=src.replace('struct '+typ,'struct fb')
 for typ in ('hisi_panel_info','dpu_panel_info'):src=src.replace('struct '+typ,'struct panel')
 macros={m[1]:m[0] for m in re.findall(r'^(#define\s+(\w+)\s+[^\n]+)',rp.read_text()+'\n'+overlay,re.M)}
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
#include <errno.h>
#define __iomem
#define DPU_FB_ERR(...) ((void)0)
#define HISI_FB_ERR(...) ((void)0)
#define HISI_DSS_SUPPORT_DPP_MODULE_BIT(x) 1
#define SCL_COEF_RGB_IDX 0
struct panel {unsigned xres,yres,post_scf_support;};
struct fb {char *dss_base;struct panel panel_info;void (*set_reg)(struct fb *,char *,unsigned,unsigned,unsigned);};
static char mem[0xc0000];
static void outp32(char *p,unsigned v){printf("%x ffffffff %x\\n",(unsigned)(p-mem),v);}
static void set_reg(char *p,unsigned v,unsigned bits,unsigned shift){unsigned mask=(uint32_t)(((1ULL<<bits)-1)<<shift);printf("%x %x %x\\n",(unsigned)(p-mem),mask,(v<<shift)&mask);}
'''+defs+'\n'+src+'\nint main(void){struct fb f={.dss_base=mem,.panel_info={.xres=1440,.yres=3120}};init_post_scf(&f);return f.panel_info.post_scf_support!=1;}\n'
 with tempfile.TemporaryDirectory() as td:
  p=Path(td);(p/'source.c').write_text(code)
  subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-Wno-unused-parameter',str(p/'source.c'),'-o',str(p/'source')],check=True)
  traces.append(subprocess.check_output([str(p/'source')],text=True))
assert traces[0]==traces[1]
rows=[tuple(int(v,16) for v in line.split()) for line in traces[0].splitlines()]
assert len(rows)==127 and all(r[1]==0xffffffff for r in rows)
assert len({r[0] for r in rows})==len(rows)
assert rows[-1]==(0x70a24,0xffffffff,1)
assert sum(0x7b000<=r[0]<0x7c000 for r in rows)==72
# Public Huawei coefficients, not per-panel calibration.
expected=','.join('{0x%x,0x%x,0x%x}'%row for row in rows)
code=r'''
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include "lya-boe-post-scf.h"
static unsigned active[0x7c000/4],programmed[0x7c000/4],view,writes,drop,bad_restore;
static int ready;
static unsigned rd(void *ctx,unsigned off){(void)ctx;if(off==0x7d024)return 0;assert(off<0x7c000 && !(off&3));if(off==0x70000)return view;return view?programmed[off/4]:active[off/4];}
static void wr(void *ctx,unsigned off,unsigned value){(void)ctx;assert(off<0x7c000 && !(off&3));writes++;if(off==0x70000){if((drop==0x70000 && value) || (bad_restore && !value))return;view=value;}else if(off!=drop)programmed[off/4]=value;}
static int resources(void *ctx){(void)ctx;return ready;}
static const struct lya_post_scf_field expected[]={''' + expected + r'''};
static void reset(void){
 memset(active,0xa5,sizeof(active));memset(programmed,0xa5,sizeof(programmed));
 for(unsigned i=0;i<127;i++){const struct lya_post_scf_field *f=&expected[i];active[f->offset/4]=programmed[f->offset/4]=(0xa5a5a5a5&~f->mask)|((~f->value)&f->mask);}
 view=writes=ready=bad_restore=0;drop=~0U;
}
static void latch(void){memcpy(active,programmed,sizeof(active));}
int main(void){
 struct lya_pipeline_io io={NULL,rd,wr,resources};struct lya_pipeline_state state={0};unsigned bad=0;
 reset();assert(!lya_boe_post_scf_initialize(&io,&state,&bad) && state.staged && !state.faulted && !view);
 for(unsigned i=0;i<127;i++){
  const struct lya_post_scf_field *f=&expected[i];
  assert(lya_boe_post_scf[i].offset==f->offset && lya_boe_post_scf[i].mask==f->mask && lya_boe_post_scf[i].value==f->value);
  assert(programmed[f->offset/4]==((0xa5a5a5a5&~f->mask)|f->value));
 }
 struct lya_pipeline_state before=state;assert(lya_boe_post_scf_check_active(&io,&before,0)==-EIO && before.faulted);
 latch();assert(!lya_boe_post_scf_check_active(&io,&state,&bad) && !state.staged);
 for(unsigned i=0;i<127;i++){
  reset();state=(struct lya_pipeline_state){0};drop=expected[i].offset;
  assert(lya_boe_post_scf_initialize(&io,&state,&bad)==-EIO && state.faulted && !view && bad==drop);
  unsigned n=writes;assert(lya_boe_post_scf_initialize(&io,&state,0)==-EIO && writes==n);
 }
 for(unsigned i=0;i<127;i++){
  reset();state=(struct lya_pipeline_state){0};assert(!lya_boe_post_scf_initialize(&io,&state,0));latch();
  const struct lya_post_scf_field *f=&expected[i];active[f->offset/4]^=f->mask&-f->mask;
  assert(lya_boe_post_scf_check_active(&io,&state,&bad)==-EIO && state.faulted && bad==f->offset);
 }
 reset();state=(struct lya_pipeline_state){0};drop=0x70000;
 assert(lya_boe_post_scf_initialize(&io,&state,&bad)==-EIO && state.faulted && !view);
 reset();state=(struct lya_pipeline_state){0};bad_restore=1;
 assert(lya_boe_post_scf_initialize(&io,&state,&bad)==-EIO && state.faulted && view);
 reset();state=(struct lya_pipeline_state){0};ready=-EAGAIN;
 assert(lya_boe_post_scf_initialize(&io,&state,0)==-EAGAIN && !writes && !state.staged);
 puts("ACK_BOE_POST_SCF_HOST_PASS 127_fields_public_filters_geometry_banks_and_faults_checked");
}
'''
with tempfile.TemporaryDirectory() as td:
 p=Path(td);(p/'native.c').write_text(code)
 subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-I',str(ROOT/'device/huawei/lya/ack/display'),str(p/'native.c'),'-o',str(p/'native')],check=True)
 subprocess.run([str(p/'native')],check=True)
