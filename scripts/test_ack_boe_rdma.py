#!/usr/bin/env python3
"""Compare actual Huawei RDMA assignment/writer packets and ownership checks."""
import re,subprocess,tempfile
from pathlib import Path
from analyze_ack_rdma_init import ROOT,traces
from ack_boe_register_profile import registers

header = ROOT / 'device/huawei/lya/ack/display/lya-boe-rdma.h'
for width, height in ((1440, 3120), (1080, 2340)):
    actual, _ = traces(width=width, height=height)
    rows = registers(header, 'lya_boe_rdma_profile', width == 1080)
    assert len(rows) == 13
    offsets = {a for a, _, _ in rows}
    for n in range(4):
        values = {0x5001c: 0x30 if n & 1 else 0x28,
                  0x50060: 0x40000000 if n < 2 else 0x44000000,
                  0x50064: width // 4 + (0 if n < 2 else 8)}
        packet = [(a, m, values.get(a, v)) for a, m, v in rows]
        for vendor in actual:
            assert packet == [row for row in vendor[n] if row[0] in offsets]
            # Inherited register, outside the native write set.
            assert vendor[n][-1] == (0x50800, 0xffffffff, 0x1020304)
code=r'''
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include "lya-boe-rdma.h"
static unsigned active[0x144/4],program[0x144/4],view,mutex,step,drop,deny_view,deny_lock,deny_unlock,writes,smmu,stream;
static int readiness;
static unsigned rd(void *ctx,unsigned off){(void)ctx;if(off==0x7d024)return 0;if(off==0x10804)return mutex;if(off==0x500d0)return view;if(off==0x80000)return smmu;if(off==0x80074)return stream;assert(off>=0x50000&&off<0x50144&&!(off&3));return (view?program:active)[(off-0x50000)/4];}
static void wr(void *ctx,unsigned off,unsigned v){(void)ctx;writes++;
 if(off==0x10804){if((deny_lock&&(v&1))||(deny_unlock&&!(v&1)))return;mutex=v;return;}
 if(off==0x500d0){if(deny_view==1&&!v)return;if(deny_view==2&&v)return;view=v;return;}
 assert(off>=0x50000&&off<=0x500d4&&!(off&3));if(step++==drop)return;
 assert(mutex&1);program[(off-0x50000)/4]=v;
}
static int ready(void *ctx){(void)ctx;return readiness;}
static struct lya_rdma_buffer park={0x40000000,5760ULL*3120,5760,0x30};
static void reset(void){memset(active,0xa5,sizeof(active));memset(program,0xa5,sizeof(program));view=mutex=step=deny_view=deny_lock=deny_unlock=writes=0;readiness=0;drop=~0U;smmu=stream=1;active[0x60/4]=park.address;active[0xd4/4]=0xf001;active[0xd8/4]=0;}
static void latch(void){memcpy(active,program,sizeof(active));}
int main(void){struct lya_pipeline_io io={0,rd,wr,ready};struct lya_pipeline_state s={0};unsigned bad=0;
 reset();assert(!lya_boe_rdma_initialize(&io,&s,&park,&bad)&&s.staged&&!mutex&&!view&&step==13);
 struct lya_pipeline_state before=s;assert(lya_boe_rdma_check_active(&io,&before,&park,&bad)==-EIO&&before.faulted);
 latch();assert(!lya_boe_rdma_check_active(&io,&s,&park,&bad)&&!s.staged);
 for(unsigned n=0;n<4;n++){
  reset();s=(struct lya_pipeline_state){0};assert(!lya_boe_rdma_initialize(&io,&s,&park,0));latch();
  struct lya_rdma_buffer frame={0x44000000,5888ULL*3120,5888,(n&1)?0x30:0x28};
  active[0x60/4]=frame.address;active[0x64/4]=frame.pitch/16;active[0x1c/4]=frame.ctrl;
  assert(!lya_boe_rdma_check_active(&io,&s,&frame,0));
 }
 for(unsigned i=0;i<13;i++){
  const struct lya_rdma_field *f=&lya_boe_rdma_profile[i];reset();s=(struct lya_pipeline_state){0};drop=i;
  assert(lya_boe_rdma_initialize(&io,&s,&park,&bad)==-EIO&&s.faulted&&!view&&!mutex&&bad==f->offset);
  unsigned n=writes;assert(lya_boe_rdma_initialize(&io,&s,&park,0)==-EIO&&writes==n);
  reset();s=(struct lya_pipeline_state){0};assert(!lya_boe_rdma_initialize(&io,&s,&park,0));latch();active[(f->offset-0x50000)/4]^=1;
  assert(lya_boe_rdma_check_active(&io,&s,&park,&bad)<0&&s.faulted&&bad==f->offset);
 }
 for(unsigned fail=1;fail<=2;fail++){reset();s=(struct lya_pipeline_state){0};deny_view=fail;assert(lya_boe_rdma_initialize(&io,&s,&park,&bad)==-EIO&&s.faulted&&!mutex&&bad==0x500d0);}
 reset();s=(struct lya_pipeline_state){0};deny_lock=1;assert(lya_boe_rdma_initialize(&io,&s,&park,&bad)==-EIO&&s.faulted&&!mutex&&bad==0x10804);
 reset();s=(struct lya_pipeline_state){0};deny_unlock=1;assert(lya_boe_rdma_initialize(&io,&s,&park,&bad)==-EIO&&s.faulted&&mutex&&bad==0x10804);
 for(unsigned n=0;n<5;n++){reset();s=(struct lya_pipeline_state){0};switch(n){case 0:active[0x60/4]+=16;break;case 1:active[0xd4/4]=1;break;case 2:active[0xd8/4]=1;break;case 3:smmu=0;break;case 4:stream=0;break;}assert(lya_boe_rdma_initialize(&io,&s,&park,0)==-ENODEV&&!writes&&!s.staged);}
 for(unsigned n=0;n<7;n++){reset();s=(struct lya_pipeline_state){0};struct lya_rdma_buffer b=park;switch(n){case 0:b.address++;break;case 1:b.address=0xfffff000;break;case 2:b.size--;break;case 3:b.pitch++;break;case 4:b.ctrl=0x130;break;case 5:b.address=0;break;case 6:b.pitch=16*0x10000;break;}assert(lya_boe_rdma_initialize(&io,&s,&b,0)<0&&!writes&&!s.staged);}
 reset();s=(struct lya_pipeline_state){0};readiness=-EAGAIN;assert(lya_boe_rdma_initialize(&io,&s,&park,0)==-EAGAIN&&!writes&&!s.staged);
 reset();view=1;assert(lya_boe_rdma_initialize(&io,&s,&park,0)==-EBUSY&&!writes);
 reset();mutex=1;assert(lya_boe_rdma_initialize(&io,&s,&park,0)==-EBUSY&&!writes);
 puts("ACK_BOE_RDMA_HOST_PASS pinned_park_dynamic_frame_geometry_banks_mutex_sticky_faults");
}
'''
with tempfile.TemporaryDirectory() as td:
 p=Path(td);(p/'test.c').write_text(code)
 subprocess.run(['cc','-std=c11','-O2','-Wall','-Wextra','-Werror','-I'+str(ROOT/'device/huawei/lya/ack/display'),str(p/'test.c'),'-o',str(p/'test')],check=True)
 subprocess.run([str(p/'test')],check=True)
print('ACK_BOE_RDMA_SOURCE_PASS 13_owned_writes_both_actual_assignment_bodies_and_writers')
