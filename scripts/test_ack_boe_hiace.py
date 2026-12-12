#!/usr/bin/env python3
"""Check source-order HIACE setup, bounded readiness and sticky failures."""
from pathlib import Path
import json,re,subprocess,tempfile
from analyze_ack_hiace_init import ROOT,NEW,OLD,REGS,block,traces
results,inputs=traces()
h=ROOT/'device/huawei/lya/ack/display/lya-boe-hiace.h'
rows=[tuple(int(v,16) for v in m) for m in re.findall(r'\{(0x[0-9a-f]+), (0x[0-9a-f]+), (0x[0-9a-f]+)\}',h.read_text())]
assert len(rows)==45
for seed in [0,1]:
 native=[(o,m,1-seed if o in [0x6f018,0x6f020] else v) for o,m,v in rows]
 expected=[(o,m,0 if o==0x6f004 else v) for o,m,v in results[0][seed]]
 assert native==expected
 old={o:(m,v) for o,m,v in results[1][seed]};new={o:(m,v) for o,m,v in results[0][seed]}
 assert old.keys()==new.keys()
 assert {o for o in old if old[o]!=new[o]}=={0x6f03c}
 assert old[0x6f03c]==(7,2) and new[0x6f03c]==(7,3)
assert 120*260*16>>3<=65535 and 120*260*16>>2>65535
for root in [NEW,OLD]:
 t=(root/'drivers/video/fbdev/hisi/dss/hisi_display_effect_dssv501.c').read_text()
 init_hdr=block(t,'static void init_hdr10_lut(')
 assert 'outp32(' not in init_hdr and 'set_reg(' not in init_hdr
from collect_lya_usb_reference import fdt_nodes
p=ROOT/'work/root-recovery-20261111/ufs-reference/live.dtb'
props=fdt_nodes(p.read_bytes())['/huawei,lcd_config/lcd_kit_laya_tugl_boe_r66451_6p39_1440plus_cmd']
assert int.from_bytes(props['lcd-kit,hiace-support'],'big')==1
# The installed LCDkit panel info is zeroed and never assigns NR support.
lcdkit=OLD/'drivers/devkit/lcdkit/lcdkit3.0'
disp=lcdkit/'kernel/hisi/src/lcd_kit_disp.c'
assert 'static struct hisi_panel_info lcd_kit_pinfo = {0};' in disp.read_text()
assert 'memset(pinfo, 0, sizeof(struct hisi_panel_info));' in disp.read_text()
assert not any('noisereduction_support' in q.read_text(errors='replace') for q in lcdkit.rglob('*.c'))
common=(NEW/'drivers/video/fbdev/hisi/dss/hisi_display_effect.c').read_text()
assert '#define round(x, y)  (((x) + (y) - 1) / (y))' in common
header=(NEW/'drivers/video/fbdev/hisi/dss/hisi_display_effect.h').read_text()
for key in ['XBLOCKNUM','YBLOCKNUM']:assert re.search(r'#define\s+'+key+r'\s+\(6\)',header)
code=r'''
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include "lya-boe-hiace.h"
static unsigned mem[0x80000/4],writes,drop,waits;
static int readiness,timeout;
static unsigned rd(void *ctx,unsigned off){(void)ctx;assert(!(off&3)&&off<0x80000);return mem[off/4];}
static void wr(void *ctx,unsigned off,unsigned v){(void)ctx;assert(!(off&3)&&off<0x80000);if(writes++!=drop)mem[off/4]=v;}
static int ready(void *ctx){(void)ctx;return readiness;}
static int wait_gamma(void *ctx){(void)ctx;waits++;if(timeout)return -ETIMEDOUT;assert(mem[0x6f120/4]&1);mem[0x6f120/4]=0;return 0;}
static void reset(unsigned seed){
 memset(mem,0xa5,sizeof(mem));writes=waits=0;readiness=timeout=0;drop=~0U;
 for(unsigned i=0;i<45;i++){const struct lya_hiace_field *f=&lya_boe_hiace_profile[i];mem[f->offset/4]=(0xa5a5a5a5&~f->mask)|(~f->value&f->mask);}
 mem[0x70000/4]=mem[0x7d024/4]=0;mem[0x6f01c/4]=mem[0x6f024/4]=seed;
}
int main(void){
 struct lya_hiace_io io={{0,rd,wr,ready},wait_gamma};unsigned bad=0;
 for(unsigned seed=0;seed<2;seed++){
  reset(seed);struct lya_hiace_state s={0};assert(!lya_boe_hiace_initialize(&io,&s,&bad)&&waits==1);
  assert(s.hist_shadow==1-seed&&s.gamma_shadow==1-seed);
  assert(!(mem[0x6f004/4]&1));assert((mem[0x6f008/4]&1)&&(mem[0x6f400/4]&1));
  assert(!lya_boe_hiace_check_active(&io,&s,&bad)&&!s.pipeline.staged);
 }
 for(unsigned i=0;i<45;i++){
  const struct lya_hiace_field *f=&lya_boe_hiace_profile[i];
  if(lya_hiace_strobe(f->offset)||f->offset==0x6f004||i==40)continue;
  reset(0);drop=i+1;struct lya_hiace_state s={0};assert(lya_boe_hiace_initialize(&io,&s,&bad)==-EIO);
  assert(s.pipeline.faulted&&bad==f->offset);unsigned n=writes;
  assert(lya_boe_hiace_initialize(&io,&s,0)==-EIO&&writes==n);
 }
 for(unsigned i=0;i<45;i++){
  const struct lya_hiace_field *f=&lya_boe_hiace_profile[i];if(lya_hiace_strobe(f->offset))continue;
  reset(0);struct lya_hiace_state s={0};assert(!lya_boe_hiace_initialize(&io,&s,0));mem[f->offset/4]^=f->mask&-f->mask;
  assert(lya_boe_hiace_check_active(&io,&s,&bad)==-EIO&&s.pipeline.faulted&&bad==f->offset);
 }
 reset(0);struct lya_hiace_state mask_fault={0};drop=0;
 assert(lya_boe_hiace_initialize(&io,&mask_fault,&bad)==-EIO && mask_fault.pipeline.faulted && bad==0x6f004);
 reset(0);struct lya_hiace_state s={0};timeout=1;
 assert(lya_boe_hiace_initialize(&io,&s,&bad)==-ETIMEDOUT&&s.pipeline.faulted&&bad==0x6f120);
 reset(0);s=(struct lya_hiace_state){0};readiness=-EAGAIN;
 assert(lya_boe_hiace_initialize(&io,&s,0)==-EAGAIN&&!writes&&!s.pipeline.staged);
 puts("ACK_BOE_HIACE_HOST_PASS source_values_geometry_shift_readiness_mask_and_sticky_faults");
}
'''
with tempfile.TemporaryDirectory() as td:
 p=Path(td);(p/'test.c').write_text(code)
 subprocess.run(['cc','-std=c11','-O2','-Wall','-Wextra','-Werror','-I'+str(ROOT/'device/huawei/lya/ack/display'),str(p/'test.c'),'-o',str(p/'test')],check=True)
 subprocess.run([str(p/'test')],check=True)
print('ACK_BOE_HIACE_SOURCE_PASS modern45_writes_old_values_except_histogram_shift_and_IRQ_mask')
