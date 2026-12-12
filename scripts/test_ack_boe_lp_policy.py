#!/usr/bin/env python3
"""Compare exact LP-policy writes with both actual Huawei implementations."""
from pathlib import Path
import re,subprocess,tempfile,gzip
ROOT=Path(__file__).resolve().parents[1]
roots=[ROOT/'work/reference/huawei-lya-harmony4/dss-full-selected/Code_Opensource/kernel',ROOT/'work/kernel/source']
regpaths=[ROOT/'work/reference/huawei-lya-harmony4/dfc-selected/Code_Opensource/kernel/drivers/hisi/ap/platform/kirin980/soc_dss_interface.h',roots[1]/'drivers/hisi/ap/platform/kirin980/soc_dss_interface.h']
def block(s,start):
 a=s.index(start);b=s.index('{',a);e=b+1;depth=1
 while depth:depth+=(s[e]=='{')-(s[e]=='}');e+=1
 return s[a:e]
installed=gzip.decompress((ROOT/'work/root-recovery-20261111/ufs-reference/config.gz').read_bytes()).decode()
assert 'CONFIG_HISI_FB_V501=y' in installed
traces=[]
for n,(root,rp) in enumerate(zip(roots,regpaths)):
 text=(root/'drivers/video/fbdev/hisi/dss/hisi_dpe_utils_dssv501.c').read_text()
 src=block(text,'static void dss_lp_set_reg(')+'\n'+block(text,'void dss_inner_clk_pdp_enable(')
 src=src.replace('struct hisi_fb_data_type','struct fb').replace('struct dpu_fb_data_type','struct fb')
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
#define __iomem
#define CONFIG_DSS_LP_USED
#define DPU_FB_ERR(...) ((void)0)
#define HISI_FB_ERR(...) ((void)0)
struct fb {char *dss_base;};
static char mem[0x100000];
static void outp32(char *p,unsigned v){printf("%x %x\\n",(unsigned)(p-mem),v);}
'''+defs+'\n'+src+'\nint main(void){struct fb f={mem};dss_lp_set_reg(mem);dss_inner_clk_pdp_enable(&f,false);}\n'
 with tempfile.TemporaryDirectory() as td:
  p=Path(td);(p/'source.c').write_text(code)
  subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror',str(p/'source.c'),'-o',str(p/'source')],check=True)
  traces.append(subprocess.check_output([str(p/'source')],text=True))
 platform=(root/'drivers/video/fbdev/hisi/dss/hisi_overlay_utils_dssv501.h').read_text()
 assert '#define CONFIG_DSS_LP_USED' in platform
assert traces[0]==traces[1]
rows=[tuple(int(v,16) for v in row.split()) for row in traces[0].splitlines()]
assert len(rows)==63 and len(set(o for o,v in rows))==56
assert all(not(o&3) and o<0xc0000 for o,v in rows)
expected=','.join('{0x%x,0x%x}'%row for row in rows)
code=r'''
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include "lya-boe-lp-policy.h"
static unsigned mem[0xc0000/4],offs[128],values[128],writes,drop;
static int ready;
static unsigned rd(void *ctx,unsigned off){(void)ctx;assert(!(off&3) && off<0xc0000);return mem[off/4];}
static void wr(void *ctx,unsigned off,unsigned value){(void)ctx;assert(writes<128);offs[writes]=off;values[writes++]=value;if(writes!=drop)mem[off/4]=value;}
static int resources(void *ctx){(void)ctx;return ready;}
static const struct lya_pipeline_field expected[]={''' + expected + r'''};
static void reset(void){memset(mem,0xa5,sizeof(mem));mem[0x7d024/4]=0;writes=0;drop=~0U;ready=0;}
int main(void){
 struct lya_pipeline_io io={NULL,rd,wr,resources};struct lya_pipeline_state state={0};unsigned bad=0;
 reset();assert(!lya_boe_lp_policy_initialize(&io,&state,&bad) && state.staged && !state.faulted && writes==63);
 for(unsigned i=0;i<63;i++)assert(offs[i]==expected[i].offset && values[i]==expected[i].value);
 assert(!lya_boe_lp_policy_check(&io,&state,&bad) && !state.staged);
 for(unsigned fail=1;fail<=63;fail++){
  reset();state=(struct lya_pipeline_state){0};drop=fail;
  assert(lya_boe_lp_policy_initialize(&io,&state,&bad)==-EIO && state.faulted && state.staged);
  unsigned before=writes;assert(lya_boe_lp_policy_initialize(&io,&state,0)==-EIO && writes==before);
 }
 for(unsigned i=0;i<63;i++){
  reset();state=(struct lya_pipeline_state){0};assert(!lya_boe_lp_policy_initialize(&io,&state,0));
  mem[expected[i].offset/4]=~0U;
  assert(lya_boe_lp_policy_check(&io,&state,&bad)==-EIO && state.faulted && bad==expected[i].offset);
 }
 reset();state=(struct lya_pipeline_state){0};ready=-EAGAIN;
 assert(lya_boe_lp_policy_initialize(&io,&state,0)==-EAGAIN && !writes && !state.staged);
 ready=0;mem[0x7d024/4]=1;assert(lya_boe_lp_policy_initialize(&io,&state,0)==-EBUSY && !writes);
 puts("ACK_BOE_LP_POLICY_HOST_PASS actual_Huawei_traces_63_writes_56_fields_and_faults_checked");
}
'''
with tempfile.TemporaryDirectory() as td:
 p=Path(td);(p/'native.c').write_text(code)
 subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-I',str(ROOT/'device/huawei/lya/ack/display'),str(p/'native.c'),'-o',str(p/'native')],check=True)
 subprocess.run([str(p/'native')],check=True)
