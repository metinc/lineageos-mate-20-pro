/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <stdio.h>
#include "lya-ldi-clock-core.h"

struct mock { u32 reg; unsigned int writes, guards; bool stopped, gated, voltage, old, pinned, ignore, lose_pin; };
static u32 rd(void *c) { return ((struct mock *)c)->reg; }
static void wr(void *c, u32 v) {
 struct mock *m=c; u32 mask=v>>16; m->writes++;
 if (!m->ignore) m->reg=(m->reg & ~mask) | (v & mask);
 if (m->lose_pin) m->pinned=false;
}
static bool stopped(void *c) {return ((struct mock *)c)->stopped;}
static bool gated(void *c) {return ((struct mock *)c)->gated;}
static bool voltage(void *c) {return ((struct mock *)c)->voltage;}
static bool old(void *c) {return ((struct mock *)c)->old;}
static bool pinned(void *c) {return ((struct mock *)c)->pinned;}
static struct lya_ldi_clock_io setup(struct mock *m) {
 *m=(struct mock){.reg=0x4885,.stopped=true,.gated=true,.voltage=true,.old=true,.pinned=true};
 return (struct lya_ldi_clock_io){m,rd,wr,stopped,gated,voltage,old,pinned};
}
int main(void) {
 struct mock m; struct lya_ldi_clock_io io; struct lya_ldi_clock_state s;
 for (int i=0;i<5;i++) {
  io=setup(&m);s=(struct lya_ldi_clock_state){0};
  if (i==0) m.stopped=false;
  if (i==1) m.gated=false;
  if (i==2) m.voltage=false;
  if (i==3) m.old=false;
  if (i==4) m.pinned=false;
  assert(lya_ldi_clock_select(&io,&s)==-EAGAIN && !m.writes && !s.dirty);
 }
 io=setup(&m);s=(struct lya_ldi_clock_state){0};
 assert(!lya_ldi_clock_select(&io,&s));assert(s.dirty && m.reg==0x4905 && m.writes==1);
 assert(lya_ldi_clock_select(&io,&s)==-EBUSY);
 assert(!lya_ldi_clock_restore(&io,&s));assert(!s.dirty && m.reg==0x4885 && m.writes==2);
 io=setup(&m);s=(struct lya_ldi_clock_state){0};m.ignore=true;
 assert(lya_ldi_clock_select(&io,&s)==-EIO && s.dirty);
 assert(!lya_ldi_clock_restore(&io,&s) && !s.dirty);
 io=setup(&m);s=(struct lya_ldi_clock_state){0};m.lose_pin=true;
 assert(lya_ldi_clock_select(&io,&s)==-EIO && s.dirty && m.reg==0x4905);
 assert(!lya_ldi_clock_restore(&io,&s) && !s.dirty && m.reg==0x4885);
 io=setup(&m);s=(struct lya_ldi_clock_state){0};m.reg=0x4884;
 assert(lya_ldi_clock_select(&io,&s)==-EINVAL && !m.writes && !s.dirty);
 io=setup(&m);s=(struct lya_ldi_clock_state){0};assert(!lya_ldi_clock_select(&io,&s));
 m.gated=false;assert(lya_ldi_clock_restore(&io,&s)==-EAGAIN && s.dirty && m.writes==1);
 m.gated=true;m.reg=(m.reg & ~LYA_LDI_MUX_MASK)|0x200;
 assert(lya_ldi_clock_restore(&io,&s)==-EIO && s.dirty && m.writes==1);
 io=setup(&m);s=(struct lya_ldi_clock_state){0};assert(!lya_ldi_clock_select(&io,&s));
 m.ignore=true;assert(lya_ldi_clock_restore(&io,&s)==-EIO && s.dirty && m.reg==0x4905);
 m.ignore=false;assert(!lya_ldi_clock_restore(&io,&s) && !s.dirty && m.reg==0x4885);
 puts("LDI_CLOCK_HOST_PASS");return 0;
}
