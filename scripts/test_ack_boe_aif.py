#!/usr/bin/env python3
"""Check source-owned AIF routing and stopped/drained programming failures."""
import subprocess
import tempfile
from pathlib import Path
from analyze_ack_aif_init import ROOT, traces

rows, _ = traces()
for seed, packet in zip((0, 0xa5a5a5a5), (rows[0][:3], rows[0][3:])):
    assert packet == [(0x70c0, 0xffffffff, (seed ^ 0x70c0) | 1),
                      (0x70c4, 0xffffffff, seed ^ 0x70c4),
                      (0x70c8, 0xffffffff, seed ^ 0x70c8)]

code = r'''
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include "lya-boe-aif.h"
static unsigned active,program,view,mutex,ldi,ctrl,tile,writes,drop,deny_view,deny_lock,deny_unlock;
static int readiness;
static unsigned rd(void *ctx,unsigned off){(void)ctx;switch(off){
 case 0x70c0:return view?program:active;case 0x7840:return view;
 case 0x10804:return mutex;case 0x7d024:return ldi;
 case 0x5001c:return ctrl;case 0x50020:return tile;
 default:assert(0);return 0;
}}
static void wr(void *ctx,unsigned off,unsigned v){(void)ctx;writes++;
 switch(off){
 case 0x70c0:assert(mutex&1);assert(view&1);assert((v&~1U)==(program&~1U));if(!drop)program=v;break;
 case 0x7840:if(deny_view==1&&v)return;if(deny_view==2&&!v)return;view=v;break;
 case 0x10804:if(deny_lock&&(v&1))return;if(deny_unlock&&!(v&1))return;mutex=v;break;
 default:assert(0);
 }
}
static int ready(void *ctx){(void)ctx;return readiness;}
static void reset(void){active=0xa5a5a5a4;program=0x5a5a5a5a;ctrl=0x30;
 view=mutex=ldi=tile=writes=drop=deny_view=deny_lock=deny_unlock=0;readiness=0;}
int main(void){struct lya_pipeline_io io={0,rd,wr,ready};struct lya_pipeline_state s={0};unsigned bad=0;
 reset();assert(!lya_boe_aif_initialize(&io,&s,&bad)&&s.staged&&!view&&!mutex&&program==0x5a5a5a5b);
 struct lya_pipeline_state before=s;assert(lya_boe_aif_check_active(&io,&before,&bad)==-EIO&&before.faulted);
 active=program;assert(!lya_boe_aif_check_active(&io,&s,&bad)&&!s.staged);
 for(unsigned n=0;n<5;n++){
  reset();s=(struct lya_pipeline_state){0};switch(n){case 0:drop=1;break;case 1:deny_view=1;break;case 2:deny_view=2;break;case 3:deny_lock=1;break;case 4:deny_unlock=1;break;}
  assert(lya_boe_aif_initialize(&io,&s,&bad)==-EIO&&s.faulted);
  unsigned old=writes;assert(lya_boe_aif_initialize(&io,&s,0)==-EIO&&old==writes);
 }
 for(unsigned n=0;n<6;n++){
  reset();s=(struct lya_pipeline_state){0};switch(n){case 0:readiness=-EAGAIN;break;case 1:ldi=1;break;case 2:view=1;break;case 3:mutex=1;break;case 4:ctrl=0x130;break;case 5:tile=1;break;}
  assert(lya_boe_aif_initialize(&io,&s,0)<0&&!writes&&!s.staged);
 }
 reset();s=(struct lya_pipeline_state){0};assert(!lya_boe_aif_initialize(&io,&s,0));active=program;view=1;
 assert(lya_boe_aif_check_active(&io,&s,0)==-EIO&&s.faulted);
 puts("ACK_BOE_AIF_HOST_PASS route_preservation_banks_mutex_sticky_failures");
}
'''
with tempfile.TemporaryDirectory() as td:
    p = Path(td)
    (p / 'test.c').write_text(code)
    subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                    '-I' + str(ROOT / 'device/huawei/lya/ack/display'),
                    str(p / 'test.c'), '-o', str(p / 'test')], check=True)
    subprocess.run([str(p / 'test')], check=True)
