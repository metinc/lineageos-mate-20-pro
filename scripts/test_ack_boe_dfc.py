#!/usr/bin/env python3
"""Compare actual source DFC packets and exercise bank/format/failure handling."""
import re,subprocess,tempfile
from pathlib import Path
from analyze_ack_dfc_init import ROOT,traces
from ack_boe_register_profile import registers

header = ROOT / 'device/huawei/lya/ack/display/lya-boe-dfc.h'
for width, height in ((1440, 3120), (1080, 2340)):
    actual, _ = traces(width=width, height=height)
    rows = registers(header, 'lya_boe_dfc_profile', width == 1080)
    assert len(rows) == 10
    for n, fmt in enumerate([0x8c, 0x8a, 0x1a, 0x18]):
        packet = [(a, m, fmt if a == 0x5010c else v) for a, m, v in rows]
        assert packet == actual[0][n] == actual[1][n]
code=r'''
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include "lya-boe-dfc.h"
static unsigned active[0x144/4],program[0x144/4],view,mutex,step,drop,deny_view,deny_lock,deny_unlock,writes;
static int readiness;
static unsigned rd(void *ctx,unsigned off){(void)ctx;if(off==0x7d024)return 0;if(off==0x10804)return mutex;if(off==0x500d0)return view;assert(off>=0x50000&&off<0x50144&&!(off&3));return (view?program:active)[(off-0x50000)/4];}
static void wr(void *ctx,unsigned off,unsigned v){(void)ctx;writes++;
 if(off==0x10804){if((deny_lock&&(v&1))||(deny_unlock&&!(v&1)))return;mutex=v;return;}
 if(off==0x500d0){if(deny_view==1&&!v)return;if(deny_view==2&&v)return;view=v;return;}
 assert(off>=0x50100&&off<0x50144&&!(off&3));if(step++==drop)return;
 assert(mutex&1);program[(off-0x50000)/4]=v;
}
static int ready(void *ctx){(void)ctx;return readiness;}
static void reset(void){memset(active,0xa5,sizeof(active));memset(program,0xa5,sizeof(program));view=mutex=step=deny_view=deny_lock=deny_unlock=writes=0;readiness=0;drop=~0U;active[0x1c/4]=0x28;active[0x10c/4]=0x8c;}
static void latch(void){/* RDMA control belongs to direct frame programming. */program[0x1c/4]=active[0x1c/4];memcpy(active,program,sizeof(active));}
int main(void){struct lya_pipeline_io io={0,rd,wr,ready};struct lya_pipeline_state s={0};unsigned bad=0;
 for(unsigned i=0;i<4;i++){unsigned fmt[]={0x8c,0x8a,0x1a,0x18};reset();s=(struct lya_pipeline_state){0};active[0x1c/4]=(i&1)?0x30:0x28;active[0x10c/4]=fmt[i];
  assert(!lya_boe_dfc_initialize(&io,&s,&bad)&&s.staged&&!mutex&&!view&&step==10);
  struct lya_pipeline_state before=s;assert(lya_boe_dfc_check_active(&io,&before,&bad)==-EIO&&before.faulted);
  latch();/* First frame may change both format registers. */active[0x1c/4]=0x30;active[0x10c/4]=0x18;
  assert(!lya_boe_dfc_check_active(&io,&s,&bad)&&!s.staged);
 }
 for(unsigned i=0;i<10;i++){
  const struct lya_dfc_field *f=&lya_boe_dfc_profile[i];reset();s=(struct lya_pipeline_state){0};drop=i;
  assert(lya_boe_dfc_initialize(&io,&s,&bad)==-EIO&&s.faulted&&!view&&!mutex&&bad==f->offset);
  unsigned n=writes;assert(lya_boe_dfc_initialize(&io,&s,0)==-EIO&&writes==n);
  reset();s=(struct lya_pipeline_state){0};assert(!lya_boe_dfc_initialize(&io,&s,0));latch();active[(f->offset-0x50000)/4]^=1;
  assert(lya_boe_dfc_check_active(&io,&s,&bad)<0&&s.faulted&&bad==f->offset);
 }
 for(unsigned fail=1;fail<=2;fail++){reset();s=(struct lya_pipeline_state){0};deny_view=fail;assert(lya_boe_dfc_initialize(&io,&s,&bad)==-EIO&&s.faulted&&!mutex&&bad==0x500d0);}
 reset();s=(struct lya_pipeline_state){0};deny_lock=1;assert(lya_boe_dfc_initialize(&io,&s,&bad)==-EIO&&s.faulted&&!mutex&&bad==0x10804);
 reset();s=(struct lya_pipeline_state){0};deny_unlock=1;assert(lya_boe_dfc_initialize(&io,&s,&bad)==-EIO&&s.faulted&&mutex&&bad==0x10804);
 reset();s=(struct lya_pipeline_state){0};readiness=-EAGAIN;assert(lya_boe_dfc_initialize(&io,&s,0)==-EAGAIN&&!writes&&!s.staged);
 reset();view=1;assert(lya_boe_dfc_initialize(&io,&s,0)==-EBUSY&&!writes);
 reset();mutex=1;assert(lya_boe_dfc_initialize(&io,&s,0)==-EBUSY&&!writes);
 reset();active[0x10c/4]=0x18;assert(lya_boe_dfc_initialize(&io,&s,0)==-ENODEV&&!writes);
 puts("ACK_BOE_DFC_HOST_PASS four_formats_dynamic_pair_geometry_banks_mutex_sticky_faults");
}
'''
with tempfile.TemporaryDirectory() as td:
 p=Path(td);(p/'test.c').write_text(code)
 subprocess.run(['cc','-std=c11','-O2','-Wall','-Wextra','-Werror','-I'+str(ROOT/'device/huawei/lya/ack/display'),str(p/'test.c'),'-o',str(p/'test')],check=True)
 subprocess.run([str(p/'test')],check=True)
print('ACK_BOE_DFC_SOURCE_PASS 10_writes_both_actual_online_sources_four_RGB_formats')
