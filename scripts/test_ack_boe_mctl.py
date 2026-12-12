#!/usr/bin/env python3
"""Check actual MCTL constructors/writers and native transaction failures."""
import re,subprocess,tempfile
from pathlib import Path
from analyze_ack_mctl_route import ROOT,traces
result,inputs=traces()
rows=[tuple(int(v,16) for v in m) for m in re.findall(r'\{(0x[0-9a-f]+),(0x[0-9a-f]+|[0-9]+),(0x[0-9a-f]+|[0-9]+)\}',(ROOT/'device/huawei/lya/ack/display/lya-boe-mctl.h').read_text())]
# Decimal constants in this profile are0/1/2; all other fields are hex.
assert len(rows)==18
for actual in result:
 assert [r for r in actual if r[0]==0x10190]==[(0x10190,0xffffffff,0x12345678)]
 actual=[r for r in actual if r[0]!=0x10190]
 assert len(actual)==len(rows)
 for a,b in zip(actual,rows):
  if b[0]==0x10178:assert a==(b[0],0xffffffff,0x100) and b[1:]==(0xf00,0x100)
  else:assert a==b,(a,b)
code=r'''
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include "lya-boe-mctl.h"
static unsigned mem[0x80000/4],writes,drop,deny_unlock,order[32];
static int readiness;
static unsigned rd(void *ctx,unsigned off){(void)ctx;assert(off<0x80000&&!(off&3));return mem[off/4];}
static void wr(void *ctx,unsigned off,unsigned v){(void)ctx;assert(writes<32);order[writes]=off;if(writes++==drop||(deny_unlock&&off==0x10804&&!(v&1)))return;mem[off/4]=v;}
static int ready(void *ctx){(void)ctx;return readiness;}
static void reset(void){memset(mem,0xa5,sizeof(mem));writes=deny_unlock=0;readiness=0;drop=~0U;
 for(unsigned i=0;i<18;i++){const struct lya_mctl_field *f=&lya_boe_mctl_profile[i];mem[f->offset/4]=(0xa5a5a5a5&~f->mask)|(~f->value&f->mask);}
 mem[0x10190/4]=0x12345678;
 mem[0x10804/4]=mem[0x7d024/4]=mem[0x70000/4]=0;mem[0x10180/4]=0xffffff6e;mem[0x10178/4]=0x202;
}
int main(void){struct lya_pipeline_io io={0,rd,wr,ready};struct lya_mctl_state s={0};unsigned bad=0;
 reset();assert(!lya_boe_mctl_initialize(&io,&s,&bad)&&s.adopted&&s.pipeline.staged&&writes==20);
 assert(mem[0x10190/4]==0x12345678);
 assert(order[4]==0x10804&&order[19]==0x10804);assert(mem[0x10178/4]==0x102&&!mem[0x10804/4]);
 assert(!lya_boe_mctl_check_active(&io,&s,&bad)&&!s.pipeline.staged);
 /* Warm reinitialization must repair lost route/controller fields rather
  * than just compare inherited values. Only first adoption requires topology. */
 for(unsigned i=0;i<18;i++)mem[lya_boe_mctl_profile[i].offset/4]=0;
 writes=0;assert(!lya_boe_mctl_initialize(&io,&s,&bad));assert(!lya_boe_mctl_check_active(&io,&s,&bad));
 for(unsigned i=0;i<18;i++){
  /* Repeated DBG is redundant; adopted route and first TOP values can
   * already match. Exercise all writes with a corrupted target. */
  reset();s=(struct lya_mctl_state){.adopted=1};
  const struct lya_mctl_field *f=&lya_boe_mctl_profile[i];
  if(i==5)continue;
  mem[f->offset/4]^=f->mask&-f->mask;
  drop=i+(i>=4);int ret=lya_boe_mctl_initialize(&io,&s,&bad);
  assert(ret==-EIO&&s.pipeline.faulted&&bad==f->offset&&!mem[0x10804/4]);
  unsigned n=writes;assert(lya_boe_mctl_initialize(&io,&s,0)==-EIO&&writes==n);
 }
 for(unsigned i=0;i<18;i++){
  const struct lya_mctl_field *f=&lya_boe_mctl_profile[i];if(i==2||i==3||f->offset==0x10118||f->offset==0x10128)continue;
  reset();s=(struct lya_mctl_state){0};assert(!lya_boe_mctl_initialize(&io,&s,0));mem[f->offset/4]^=f->mask&-f->mask;
  assert(lya_boe_mctl_check_active(&io,&s,&bad)==-EIO&&s.pipeline.faulted&&bad==f->offset);
 }
 reset();s=(struct lya_mctl_state){0};drop=4;assert(lya_boe_mctl_initialize(&io,&s,&bad)==-EIO&&s.pipeline.faulted&&bad==0x10804&&!mem[0x10804/4]);
 reset();s=(struct lya_mctl_state){0};deny_unlock=1;assert(lya_boe_mctl_initialize(&io,&s,&bad)==-EIO&&s.pipeline.faulted&&bad==0x10804&&mem[0x10804/4]);
 reset();s=(struct lya_mctl_state){0};mem[0x10180/4]=0;assert(lya_boe_mctl_initialize(&io,&s,&bad)==-ENODEV&&!writes&&!s.adopted&&bad==0x10180);
 reset();readiness=-EAGAIN;assert(lya_boe_mctl_initialize(&io,&s,0)==-EAGAIN&&!writes);
 reset();mem[0x10804/4]=1;assert(lya_boe_mctl_initialize(&io,&s,0)==-EBUSY&&!writes);
 puts("ACK_BOE_MCTL_HOST_PASS source_writes_adoption_warm_repair_mutex_and_sticky_faults");
}
'''
with tempfile.TemporaryDirectory() as td:
 p=Path(td);(p/'test.c').write_text(code)
 subprocess.run(['cc','-std=c11','-O2','-Wall','-Wextra','-Werror','-I'+str(ROOT/'device/huawei/lya/ack/display'),str(p/'test.c'),'-o',str(p/'test')],check=True)
 subprocess.run([str(p/'test')],check=True)
print('ACK_BOE_MCTL_SOURCE_PASS 18_owned_writes_both_actual_sources_route6_layer0_unused_selector_preserved')
