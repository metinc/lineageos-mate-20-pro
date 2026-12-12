#!/usr/bin/env python3
"""Verify installed BOE power ordering, readback and fatal failure boundaries."""
from pathlib import Path
import subprocess,tempfile
ROOT=Path(__file__).resolve().parents[1]
s=(ROOT/'device/huawei/lya/ack/display/lya-panel-power.c').read_text()
set_function=s[s.index('static int panel_set('):s.index('static void panel_delay(')]
CODE=r'''
#include <assert.h>
#include <errno.h>
#include "lya-panel-power-core.h"
struct regulator {int enabled,votes,fail_set,fail_read;};
struct gpio_desc {int value,stuck,fail_read;};
struct lya_panel_power {struct regulator *iovcc,*vdd;struct gpio_desc *aod,*reset,*vci;};
static int regulator_enable(struct regulator*r) {if(r->fail_set)return -EIO;r->enabled=1;r->votes++;return 0;}
static int regulator_disable(struct regulator*r) {if(r->fail_set)return -EIO;assert(r->votes==1);r->enabled=0;r->votes--;return 0;}
static int regulator_is_enabled(struct regulator*r) {return r->fail_read?-EIO:r->enabled;}
static void gpiod_set_raw_value_cansleep(struct gpio_desc*g,int v) {if(!g->stuck)g->value=v;}
static int gpiod_get_raw_value_cansleep(struct gpio_desc*g) {return g->fail_read?-EIO:g->value;}
''' + set_function + r'''
struct model {unsigned int calls,delays,ms,fail,rail[16],value[16],wait[16];};
static int set(void*ctx,unsigned int rail,unsigned int value) {
 struct model*m=ctx;m->rail[m->calls]=rail;m->value[m->calls++]=value;
 return m->calls==m->fail?-EIO:0;
}
static void delay(void*ctx,unsigned int ms) {
 struct model*m=ctx;m->wait[m->calls-1]=ms;m->delays++;m->ms+=ms;
}
int main(void) {
 struct model m={0};struct lya_panel_power_io io={&m,set,delay};
 enum lya_panel_power_state state=LYA_PANEL_ON;
 assert(!lya_panel_power_run(&io,&state,0) && state==LYA_PANEL_OFF);
 assert(m.calls==4 && m.ms==17);
 assert(m.rail[0]==LYA_PANEL_RESET && !m.value[0] && m.wait[0]==10);
 assert(m.rail[1]==LYA_PANEL_VDD && !m.value[1] && m.wait[1]==5);
 assert(m.rail[2]==LYA_PANEL_VCI && !m.value[2] && m.wait[2]==1);
 assert(m.rail[3]==LYA_PANEL_IOVCC && !m.value[3] && m.wait[3]==1);
 assert(!lya_panel_power_run(&io,&state,0) && m.calls==4);
 m=(struct model){0};assert(!lya_panel_power_run(&io,&state,1) && state==LYA_PANEL_ON);
 assert(m.calls==5 && m.ms==21);
 assert(m.rail[0]==LYA_PANEL_AOD && !m.value[0] && m.wait[0]==1);
 assert(m.rail[1]==LYA_PANEL_IOVCC && m.value[1] && m.wait[1]==5);
 assert(m.rail[2]==LYA_PANEL_VCI && m.value[2] && m.wait[2]==5);
 assert(m.rail[3]==LYA_PANEL_RESET && m.value[3] && m.wait[3]==5);
 assert(m.rail[4]==LYA_PANEL_VDD && m.value[4] && m.wait[4]==5);
 assert(!lya_panel_power_run(&io,&state,1) && m.calls==5);
 for(unsigned int on=0;on<2;on++)for(unsigned int fail=1;fail<=(on?5U:4U);fail++) {
  state=on?LYA_PANEL_OFF:LYA_PANEL_ON;m=(struct model){.fail=fail};
  assert(lya_panel_power_run(&io,&state,on)==-EIO && state==LYA_PANEL_POWER_FAULT);
  assert(m.calls==fail && m.delays==fail-1);
  assert(lya_panel_power_run(&io,&state,!on)==-EIO && m.calls==fail);
 }
 struct regulator i={.enabled=1,.votes=1},v=i;struct gpio_desc a={0},r={.value=1},c=r;
 struct lya_panel_power p={&i,&v,&a,&r,&c};
 assert(!panel_set(&p,LYA_PANEL_IOVCC,0) && !i.votes && !i.enabled);
 assert(!panel_set(&p,LYA_PANEL_IOVCC,1) && i.votes==1 && i.enabled);
 assert(!panel_set(&p,LYA_PANEL_RESET,0) && !r.value);
 r.stuck=1;assert(panel_set(&p,LYA_PANEL_RESET,1)==-EIO && !r.value);
 v.fail_set=1;assert(panel_set(&p,LYA_PANEL_VDD,0)==-EIO && v.votes==1);
 v.fail_set=0;v.fail_read=1;assert(panel_set(&p,LYA_PANEL_VDD,0)==-EIO && !v.votes);
 c.fail_read=1;assert(panel_set(&p,LYA_PANEL_VCI,0)==-EIO);
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-panel-power-') as td:
 p=Path(td);(p/'test.c').write_text(CODE)
 subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-I'+str(ROOT/'device/huawei/lya/ack/display'),str(p/'test.c'),'-o',str(p/'test')],check=True)
 subprocess.run([str(p/'test')],check=True)
print('ACK_PANEL_POWER_HOST_PASS')
