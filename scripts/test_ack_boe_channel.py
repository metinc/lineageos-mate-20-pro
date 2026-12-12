#!/usr/bin/env python3
"""Check reset/rebuild ordering against Huawei packets and injected faults."""
import json
import subprocess
import tempfile
from pathlib import Path
from analyze_ack_rdma_init import ROOT, traces as rdma_traces
from analyze_ack_dfc_init import traces as dfc_traces

rdma, inputs = rdma_traces(buffer_ctrl=0xc)
dfc, more = dfc_traces()
inputs.update(more)
expected = [row for row in rdma[0][1] if row[0] != 0x500d0] + dfc[0][1]
assert expected == [row for row in rdma[1][1] if row[0] != 0x500d0] + dfc[1][1]
code = r'''
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include "lya-boe-channel.h"
static unsigned active[0xb00/4],program[0xb00/4],view,mutex,ldi,writes,reset_count;
static unsigned fault,deny_view,deny_lock,deny_unlock,lose_reset,reset_bad,emit;
static int readiness;
static struct lya_rdma_buffer park={0x40000000,5760ULL*3120,5760,0x30};
static unsigned rd(void *ctx,unsigned off){(void)ctx;
 if(off==0x10804)return mutex;if(off==0x7d024)return ldi;
 if(off==0x80000||off==0x80074)return 1;
 if(off==0x500d0)return view;
 assert(off>=0x50000&&off<0x50b00&&!(off&3));
 return (view?program:active)[(off-0x50000)/4];
}
static void wr(void *ctx,unsigned off,unsigned v){(void)ctx;writes++;
 if(off==0x10804){if((deny_lock&&(v&1))||(deny_unlock&&!(v&1)))return;mutex=v;return;}
 if(off==0x500d0){if((deny_view==1&&v)||(deny_view==2&&!v))return;view=v;return;}
 assert(mutex&1);
 if(emit)printf("%x ffffffff %x\n",off,v);
 if(off==0x50a00){
  if(v){reset_count++;if(!lose_reset){memset(program,0,sizeof(program));program[0xd4/4]=reset_bad==1?0xe000:0xf000;program[0x800/4]=reset_bad==2?0xd:0xc;}}
  active[0xa00/4]=v;return;
 }
 assert(view&&off>=0x50000&&off<0x50b00&&!(off&3));
 program[(off-0x50000)/4]=off==fault?(v^1):v;
}
static int ready(void *ctx){(void)ctx;return readiness;}
static void reset(void){
 memset(active,0,sizeof(active));memset(program,0xa5,sizeof(program));
 active[0x60/4]=park.address;active[0x1c/4]=0x30;active[0x10c/4]=0x8a;
 active[0xd4/4]=0xf001;active[0x800/4]=0x1020304;
 view=mutex=ldi=writes=reset_count=deny_view=deny_lock=deny_unlock=lose_reset=reset_bad=emit=0;
 readiness=0;fault=~0U;
}
int main(void){struct lya_pipeline_io io={0,rd,wr,ready};
 struct lya_channel_state s={0};struct lya_pipeline_state r={0},d={0};unsigned bad=0;
 reset();emit=1;assert(!lya_boe_channel_initialize(&io,&s,&r,&d,&park,&bad));emit=0;
 assert(reset_count==1&&s.staged&&r.staged&&d.staged&&!view&&!mutex);
 assert(s.reset_ctrl==0xf000&&s.reset_buffer==0xc&&program[0x800/4]==0xc);
 struct lya_channel_state before=s;
 /* RDMA/DFC checks, not a request readback, establish the active frame. */
 assert(lya_boe_rdma_check_active(&io,&r,&park,&bad)==-EIO);
 r.faulted=0;memcpy(active,program,sizeof(active));
 assert(!lya_boe_rdma_check_active(&io,&r,&park,&bad));
 assert(!lya_boe_dfc_check_active(&io,&d,&bad));
 assert(!lya_boe_channel_check_active(&io,&s,&bad));
 active[0x800/4]^=1;assert(lya_boe_channel_check_active(&io,&before,&bad)==-EIO&&before.faulted);
 for(unsigned n=0;n<24;n++){
  reset();s=(struct lya_channel_state){0};r=d=(struct lya_pipeline_state){0};
  fault=n<13?lya_boe_rdma_profile[n].offset:n==13?0x50800:lya_boe_dfc_profile[n-14].offset;
  assert(lya_boe_channel_initialize(&io,&s,&r,&d,&park,&bad)==-EIO&&s.faulted&&r.faulted&&d.faulted&&bad==fault);
  unsigned old=writes;assert(lya_boe_channel_initialize(&io,&s,&r,&d,&park,0)==-EIO&&old==writes);
 }
 for(unsigned n=0;n<7;n++){
  reset();s=(struct lya_channel_state){0};r=d=(struct lya_pipeline_state){0};
  switch(n){case 0:lose_reset=1;break;case 1:deny_view=1;break;case 2:deny_view=2;break;case 3:deny_lock=1;break;case 4:deny_unlock=1;break;case 5:reset_bad=1;break;case 6:reset_bad=2;break;}
  assert(lya_boe_channel_initialize(&io,&s,&r,&d,&park,&bad)==-EIO&&s.faulted&&r.faulted&&d.faulted);
 }
 for(unsigned n=0;n<8;n++){
  reset();s=(struct lya_channel_state){0};r=d=(struct lya_pipeline_state){0};
  switch(n){case 0:readiness=-EAGAIN;break;case 1:ldi=1;break;case 2:view=1;break;case 3:mutex=1;break;case 4:active[0x60/4]+=16;break;case 5:active[0xd8/4]=1;break;case 6:active[0x534/4]=1;break;case 7:active[0x10c/4]=0x18;break;}
  assert(lya_boe_channel_initialize(&io,&s,&r,&d,&park,0)<0&&!writes&&!reset_count);
 }
}
'''
with tempfile.TemporaryDirectory() as td:
    p = Path(td)
    (p / 'test.c').write_text(code)
    subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                    '-Wno-misleading-indentation',
                    '-I' + str(ROOT / 'device/huawei/lya/ack/display'),
                    str(p / 'test.c'), '-o', str(p / 'test')], check=True)
    observed = [tuple(int(v, 16) for v in line.split()) for line in
                subprocess.check_output([str(p / 'test')], text=True).splitlines()]
assert observed == expected, (observed, expected)
out = ROOT / 'work/display-reliability/channel-reset-buffer'
out.mkdir(parents=True, exist_ok=True)
(out / 'source-traces.json').write_text(json.dumps(
    {'expected': expected, 'observed': observed, 'inputs': inputs}, indent=2) + '\n')
print('ACK_BOE_CHANNEL_PASS both_Huawei_packets_reset_buffer_independent_of_inherited_policy_sticky_faults')
