#!/usr/bin/env python3
"""Exercise the production porch protocol with raced events and failed IO."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
code = r'''
#include <assert.h>
#include <errno.h>
#include "lya-dss-porch-window.h"
struct model {
 struct lya_porch_sample samples[3];
 int reads, gate, stops, restarts, ends, stop_error, restart_error, end_error;
 int sample_error, gate_error;
};
static int sample(void *ctx, struct lya_porch_sample *s) {
 struct model *m=ctx;
 assert(m->reads<3);
 *s=m->samples[m->reads++];
 return m->sample_error==m->reads ? -EIO : 0;
}
static int gate(void *ctx) {
 struct model *m=ctx;
 if(m->gate_error)return -EBUSY;
 assert(!m->gate);m->gate=1;return 0;
}
static int end(void *ctx) {
 struct model *m=ctx;
 assert(m->gate);m->gate=0;m->ends++;return m->end_error;
}
static int stop(void *ctx) {
 struct model *m=ctx;
 assert(m->gate);m->stops++;return m->stop_error;
}
static int restart(void *ctx) {
 struct model *m=ctx;
 assert(m->gate && m->stops);m->restarts++;return m->restart_error;
}
static struct lya_porch_token token(void) {
 return (struct lya_porch_token){.end_seq=4,.active_seq=8,.drain_seq=7,
  .time_ns=1000000,.address=0x12345000};
}
static struct model fresh(void) {
 struct lya_porch_sample s={.end_seq=4,.active_seq=8,.drain_seq=7,
  .now_ns=1100000,.address=0x12345000,.vstate=0x40,.enabled=1,.available=1};
 struct model m={.samples={s,s,s}};
 m.samples[2].enabled=0;m.samples[2].vstate=8;
 return m;
}
int main(void) {
 struct model m=fresh();struct lya_porch_token t=token();
 struct lya_porch_io io={&m,sample,gate,end,stop,restart};
 assert(lya_porch_try(0,&t)==-EINVAL);
 assert(lya_porch_try(&io,&t)==1 && m.gate && m.stops==1 && !m.restarts);
 assert(t.used && !lya_porch_try(&io,&t) && m.reads==3);
 /* Every guard is checked before gate, after gate, and after stop. */
 for(int stage=0;stage<3;stage++)for(int fault=0;fault<12;fault++) {
  m=fresh();t=token();
  struct lya_porch_sample *s=&m.samples[stage];
  switch(fault) {
   case 0:s->end_seq++;break;
   case 1:s->active_seq++;break;
   case 2:s->drain_seq++;break;
   case 3:s->address+=0x1000;break;
   case 4:s->now_ns=1500001;break;
   case 5:s->now_ns=999999;break;
   case 6:s->pending=0x1000;break;
   case 7:s->pending=0x80;break;
   case 8:s->pending=2;break;
   case 9:s->pending=4;break;
   case 10:s->available=0;break;
   case 11:if(stage==2)s->enabled=1;else s->vstate=0x80;break;
  }
  assert(!lya_porch_try(&io,&t) && !m.gate);
  assert(m.stops==(stage==2) && m.restarts==(stage==2));
  assert(m.ends==(stage!=0) && t.used==(stage!=0));
 }
 for(int stage=1;stage<=3;stage++) {
  m=fresh();t=token();m.sample_error=stage;
  assert(lya_porch_try(&io,&t)==-EIO && !m.gate);
  assert(m.restarts==(stage==3) && m.ends==(stage!=1));
 }
 m=fresh();t=token();m.gate_error=1;
 assert(lya_porch_try(&io,&t)==-EBUSY && !t.used && !m.stops);
 m=fresh();t=token();m.stop_error=-EIO;
 assert(lya_porch_try(&io,&t)==-EIO && m.restarts==1 && m.ends==1 && !m.gate);
 m=fresh();t=token();m.samples[2].pending=2;m.restart_error=-ENODEV;
 assert(lya_porch_try(&io,&t)==-ENODEV && m.ends==1);
 m=fresh();t=token();m.samples[1].pending=2;m.end_error=-EPERM;
 assert(lya_porch_try(&io,&t)==-EPERM && !m.stops);
 m=fresh();t=token();m.samples[0].now_ns=m.samples[1].now_ns=m.samples[2].now_ns=1500000;
 assert(lya_porch_try(&io,&t)==1);
 for(int state=1;state<=0x200;state<<=1) {
  m=fresh();t=token();m.samples[0].vstate=m.samples[1].vstate=state;
  int allowed=state==2 || state==4 || state==0x40;
  assert(lya_porch_try(&io,&t)==allowed);
  assert(m.stops==allowed && m.gate==allowed);
 }
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-porch-') as temporary:
    path = Path(temporary)
    (path / 'test.c').write_text(code)
    subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-I',
                    str(root / 'device/huawei/lya/ack/display'), str(path / 'test.c'),
                    '-o', str(path / 'test')], check=True)
    subprocess.run([str(path / 'test')], check=True)
print('ACK_PORCH_WINDOW_PASS age_sequences_address_pending_stop_rollback_once')
