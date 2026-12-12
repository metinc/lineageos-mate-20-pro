/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <stdio.h>
#include "lya-ppll2-core.h"
struct mock { u32 en, gate, bypass, c0, c1, media; unsigned int reads, writes; bool unstable, break_after_write; };
static u32 crg(void *p, unsigned int off) {
 struct mock *m=p; ++m->reads;
 switch (off) {case 0x954:return m->en; case 0x958:return m->gate;
 case 0x95c:return m->bypass;case 0x418:return m->media;default:assert(0);return 0;}
}
static u32 pm(void *p, unsigned int off) {
 struct mock *m=p; ++m->reads;
 if (off==0x508) return m->c0 ^ ((m->unstable && m->reads>6) ? (1U<<26) : 0);
 assert(off==0x50c);return m->c1;
}
static void wr(void *p, unsigned int off, u32 value) {
 struct mock *m=p; u32 *reg;
 assert(value==0x00200020U || value==0x00200000U);
 switch(off){case 0x954:reg=&m->en;break;case 0x958:reg=&m->gate;break;
 case 0x95c:reg=&m->bypass;break;default:assert(0);return;}
 *reg=(*reg & ~(value>>16)) | (value & (value>>16));
 m->writes++;
 if (m->break_after_write) m->c0 &= ~(1U<<26);
}
static struct lya_ppll2_io setup(struct mock *m) {
 *m=(struct mock){.en=0x420,.gate=0x7fff,.bypass=0x7bdf,.c0=0x04903206,.c1=0x03000000,.media=0x3e013e6a};
 return (struct lya_ppll2_io){m,crg,pm,wr};
}
int main(void) {
 struct mock m; struct lya_ppll2_io io;
 io=setup(&m);assert(lya_ppll2_valid(&io));
 assert(lya_ppll2_reaffirm(&io) && m.writes==3 && m.en==0x420 && m.gate==0x7fff && m.bypass==0x7bdf);
 for (int i=0;i<9;i++) {
  io=setup(&m);
  switch(i){case 0:m.en &= ~(1U<<5);break;case 1:m.gate &= ~(1U<<5);break;
  case 2:m.bypass|=1U<<5;break;case 3:m.media &= ~(1U<<27);break;
  case 4:m.c0 &= ~(1U<<26);break;case 5:m.c0^=1U<<8;break;
  case 6:m.c1 &= ~(1U<<24);break;case 7:m.c1 &= ~(1U<<25);break;
  case 8:m.unstable=true;break;}
  assert(!lya_ppll2_valid(&io));
  m.reads=0;assert(!lya_ppll2_reaffirm(&io) && !m.writes);
 }
 io=setup(&m);m.break_after_write=true;
 assert(!lya_ppll2_reaffirm(&io) && m.writes==3);
 assert(!lya_ppll2_valid(NULL));puts("PPLL2_HOST_PASS");return 0;
}
