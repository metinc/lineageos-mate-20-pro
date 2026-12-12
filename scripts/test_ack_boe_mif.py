#!/usr/bin/env python3
"""Compare actual MIF packets and test owned fields, requests and fault handling."""
import re,subprocess,tempfile
from pathlib import Path
from analyze_ack_mif_init import ROOT,traces
actual,inputs=traces();h=ROOT/'device/huawei/lya/ack/display/lya-boe-mif.h'
rows=[tuple(int(x,0) for x in row) for row in re.findall(r'\{(0x[0-9a-f]+),(0x[0-9a-f]+|[0-9]+),(0x[0-9a-f]+|[0-9]+)\}',h.read_text())]
assert len(rows)==8
owned={a for a,_,_ in rows};assert rows==[r for r in actual[0] if r[0] in owned]==[r for r in actual[1] if r[0] in owned]
code=r'''
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include "lya-boe-mif.h"
static unsigned active[0xb00/4],program[0xb00/4],view,mutex,step,drop,deny_view,deny_lock,deny_unlock,writes,smmu,stream,ctrl,tile,reloads;
static int readiness;
static unsigned rd(void *ctx,unsigned off){(void)ctx;if(off==0x7d024)return 0;if(off==0x10804)return mutex;if(off==0xa504)return view;if(off==0x80000)return smmu;if(off==0x80074)return stream;if(off==0x5001c)return ctrl;if(off==0x50020)return tile;assert(off>=0xa000&&off<0xab00&&!(off&3));return ((view&1)?program:active)[(off-0xa000)/4];}
static void wr(void *ctx,unsigned off,unsigned v){(void)ctx;writes++;
 if(off==0x10804){if((deny_lock&&(v&1))||(deny_unlock&&!(v&1)))return;mutex=v;return;}
 if(off==0xa504){if(deny_view==1&&!(v&1))return;if(deny_view==2&&(v&1))return;view=v;return;}
 assert(off>=0xa000&&off<0xab00&&!(off&3));assert(mutex&1);unsigned i=step++;assert(i<8&&off==lya_boe_mif_profile[i].offset);if(i==drop)return;
 if(off==0xaa00){assert(v&1);reloads++;return;} /* request reads as0 */
 program[(off-0xa000)/4]=v;
}
static int ready(void *ctx){(void)ctx;return readiness;}
static void reset(void){memset(active,0x5a,sizeof(active));memset(program,0xa5,sizeof(program));view=0x100;mutex=0x80;step=deny_view=deny_lock=deny_unlock=writes=tile=reloads=0;readiness=0;drop=~0U;smmu=stream=1;ctrl=0x30;program[0]=program[0xe0/4]=0xabcd0000;active[0xa00/4]=program[0xa00/4]=0;}
static void latch(void){memcpy(active,program,sizeof(active));}
int main(void){struct lya_pipeline_io io={0,rd,wr,ready};struct lya_pipeline_state s={0};unsigned bad=0;
 reset();assert(!lya_boe_mif_initialize(&io,&s,&bad)&&s.staged&&mutex==0x80&&view==0x100&&step==8&&reloads==1);
 assert(program[0]==0xabcd0001&&program[0xe0/4]==0xabcd0001);
 struct lya_pipeline_state before=s;assert(lya_boe_mif_check_active(&io,&before,&bad)==-EIO&&before.faulted);
 latch();active[0]^=0x10000;active[0xe0/4]^=0x10000;assert(!lya_boe_mif_check_active(&io,&s,&bad)&&!s.staged);
 for(unsigned i=0;i<8;i++){
  const struct lya_mif_field *f=&lya_boe_mif_profile[i];if(f->offset==0xaa00)continue;
  reset();s=(struct lya_pipeline_state){0};drop=i;
  assert(lya_boe_mif_initialize(&io,&s,&bad)==-EIO&&s.faulted&&view==0x100&&mutex==0x80&&bad==f->offset);
  unsigned n=writes;assert(lya_boe_mif_initialize(&io,&s,0)==-EIO&&writes==n);
  reset();s=(struct lya_pipeline_state){0};assert(!lya_boe_mif_initialize(&io,&s,0));latch();active[(f->offset-0xa000)/4]^=1;
  assert(lya_boe_mif_check_active(&io,&s,&bad)==-EIO&&s.faulted&&bad==f->offset);
 }
 for(unsigned fail=1;fail<=2;fail++){reset();s=(struct lya_pipeline_state){0};deny_view=fail;assert(lya_boe_mif_initialize(&io,&s,&bad)==-EIO&&s.faulted&&mutex==0x80&&bad==0xa504);}
 reset();s=(struct lya_pipeline_state){0};deny_lock=1;assert(lya_boe_mif_initialize(&io,&s,&bad)==-EIO&&s.faulted&&mutex==0x80&&bad==0x10804);
 reset();s=(struct lya_pipeline_state){0};deny_unlock=1;assert(lya_boe_mif_initialize(&io,&s,&bad)==-EIO&&s.faulted&&(mutex&1)&&bad==0x10804);
 for(unsigned n=0;n<4;n++){reset();s=(struct lya_pipeline_state){0};switch(n){case 0:ctrl=0x130;break;case 1:tile=1;break;case 2:smmu=0;break;case 3:stream=0;break;}assert(lya_boe_mif_initialize(&io,&s,0)==-ENODEV&&!writes&&!s.staged);}
 reset();s=(struct lya_pipeline_state){0};readiness=-EAGAIN;assert(lya_boe_mif_initialize(&io,&s,0)==-EAGAIN&&!writes&&!s.staged);
 reset();view|=1;assert(lya_boe_mif_initialize(&io,&s,0)==-EBUSY&&!writes);
 reset();mutex|=1;assert(lya_boe_mif_initialize(&io,&s,0)==-EBUSY&&!writes);
 puts("ACK_BOE_MIF_HOST_PASS physical_mode_owned_fields_banks_mutex_request_and_sticky_faults");
}
'''
with tempfile.TemporaryDirectory() as td:
 p=Path(td);(p/'test.c').write_text(code)
 subprocess.run(['cc','-std=c11','-O2','-Wall','-Wextra','-Werror','-I'+str(ROOT/'device/huawei/lya/ack/display'),str(p/'test.c'),'-o',str(p/'test')],check=True)
 subprocess.run([str(p/'test')],check=True)
print('ACK_BOE_MIF_SOURCE_PASS 8_owned_writes_both_actual_V501_sources_physical_D2')
