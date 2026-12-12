#!/usr/bin/env python3
"""Compare native OVL setup to both source traces and test bank/lock failures."""
import re,subprocess,tempfile
from pathlib import Path
from analyze_ack_ovl_init import ROOT,traces
from ack_boe_register_profile import registers

header = ROOT / 'device/huawei/lya/ack/display/lya-boe-ovl.h'
for width, height in ((1440, 3120), (1080, 2340)):
    actual, _ = traces(width=width, height=height)
    rows = registers(header, 'lya_boe_ovl_profile', width == 1080)
    assert len(rows) == 40 and actual[0] == actual[1] == rows
    assert rows[13] == (0x60050, 0xffffffff, 0x1004000)
code=r'''
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include "lya-boe-ovl.h"
static unsigned active[0x400/4],program[0x400/4],view,mutex,reset_value,step,drop,deny_view,deny_lock,deny_unlock,writes,stuck_reset;
static int readiness;
static unsigned rd(void *ctx,unsigned off){(void)ctx;if(off==0x7d024)return 0;if(off==0x10804)return mutex;if(off==0x60344)return view;if(off==0x60358)return stuck_reset?1:reset_value;assert(off>=0x60000&&off<0x60400&&!(off&3));return (view?program:active)[(off-0x60000)/4];}
static void wr(void *ctx,unsigned off,unsigned v){(void)ctx;writes++;
 if(off==0x10804){if((deny_lock&&(v&1))||(deny_unlock&&!(v&1)))return;mutex=v;return;}
 if(off==0x60344){if(deny_view&&!v)return;view=v;return;}
 assert(off>=0x60000&&off<0x60400&&!(off&3));if(step++==drop)return;
 if(off==0x60358){reset_value=0;if(v){memset(active,0,sizeof(active));memset(program,0,sizeof(program));view=0;}return;}
 assert(mutex&1);program[(off-0x60000)/4]=v;
}
static int ready(void *ctx){(void)ctx;return readiness;}
static void reset(void){memset(active,0xa5,sizeof(active));memset(program,0xa5,sizeof(program));view=mutex=reset_value=step=deny_view=deny_lock=deny_unlock=writes=stuck_reset=0;readiness=0;drop=~0U;}
int main(void){struct lya_pipeline_io io={0,rd,wr,ready};struct lya_pipeline_state s={0};unsigned bad=0;
 reset();assert(!lya_boe_ovl_initialize(&io,&s,&bad)&&s.staged&&!mutex&&!view&&step==40);
 struct lya_pipeline_state before=s;assert(lya_boe_ovl_check_active(&io,&before,&bad)==-EIO&&before.faulted);
 memcpy(active,program,sizeof(active));assert(!lya_boe_ovl_check_active(&io,&s,&bad)&&!s.staged);
 for(unsigned i=0;i<40;i++){
  const struct lya_ovl_field *f=&lya_boe_ovl_profile[i];if(i<2||!f->value)continue;
  reset();s=(struct lya_pipeline_state){0};drop=i;
  assert(lya_boe_ovl_initialize(&io,&s,&bad)==-EIO&&s.faulted&&!view&&!mutex&&bad==f->offset);
  unsigned n=writes;assert(lya_boe_ovl_initialize(&io,&s,0)==-EIO&&writes==n);
 }
 for(unsigned i=2;i<40;i++){
  const struct lya_ovl_field *f=&lya_boe_ovl_profile[i];reset();s=(struct lya_pipeline_state){0};assert(!lya_boe_ovl_initialize(&io,&s,0));memcpy(active,program,sizeof(active));active[(f->offset-0x60000)/4]^=1;
  assert(lya_boe_ovl_check_active(&io,&s,&bad)==-EIO&&s.faulted&&bad==f->offset);
 }
 reset();s=(struct lya_pipeline_state){0};stuck_reset=1;assert(lya_boe_ovl_initialize(&io,&s,&bad)==-EIO&&s.faulted&&!view&&!mutex&&bad==0x60358);
 reset();s=(struct lya_pipeline_state){0};deny_view=1;assert(lya_boe_ovl_initialize(&io,&s,&bad)==-EIO&&s.faulted&&view&&!mutex&&bad==0x60344);
 reset();s=(struct lya_pipeline_state){0};deny_lock=1;assert(lya_boe_ovl_initialize(&io,&s,&bad)==-EIO&&s.faulted&&!mutex&&bad==0x10804);
 reset();s=(struct lya_pipeline_state){0};deny_unlock=1;assert(lya_boe_ovl_initialize(&io,&s,&bad)==-EIO&&s.faulted&&mutex&&bad==0x10804);
 reset();s=(struct lya_pipeline_state){0};readiness=-EAGAIN;assert(lya_boe_ovl_initialize(&io,&s,0)==-EAGAIN&&!writes&&!s.staged);
 reset();view=1;assert(lya_boe_ovl_initialize(&io,&s,0)==-EBUSY&&!writes);
 reset();mutex=1;assert(lya_boe_ovl_initialize(&io,&s,0)==-EBUSY&&!writes);
 puts("ACK_BOE_OVL_HOST_PASS reset_program_active_banks_mutex_and_sticky_faults");
}
'''
with tempfile.TemporaryDirectory() as td:
 p=Path(td);(p/'test.c').write_text(code)
 subprocess.run(['cc','-std=c11','-O2','-Wall','-Wextra','-Werror','-I'+str(ROOT/'device/huawei/lya/ack/display'),str(p/'test.c'),'-o',str(p/'test')],check=True)
 subprocess.run([str(p/'test')],check=True)
print('ACK_BOE_OVL_SOURCE_PASS 40_writes_both_actual_sources_opaque_primary')
