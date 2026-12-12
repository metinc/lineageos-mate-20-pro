#!/usr/bin/env python3
"""Exercise actual private CCF callbacks and retained parent pins with mocked IO."""
from pathlib import Path
import subprocess
import tempfile
ROOT=Path(__file__).resolve().parents[1]
text=(ROOT/'device/huawei/lya/ack/usb/lya-dsi0-clocks-owner.inc').read_text()
a=text.index('struct lya_dsi0_clock_owner;');b=text.index('static unsigned long lya_dsi0_rate(')
structs=text[a:b]
a=text.index('static int lya_dsi0_prepare(');b=text.index('static const struct clk_ops',a)
callbacks=text[a:b]
code=r'''
#include <assert.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include "lya-usb-gates-core.h"
#include "lya-dsi-resources-core.h"
#define container_of(p,t,m) ((t *)((char *)(p)-offsetof(t,m)))
struct mutex {int unused;};struct clk_hw {int unused;};struct clk_parent_data {struct clk_hw *hw;};
struct clk {unsigned gets;int error;};
struct lya_usb_gates {void *base[3];struct lya_gate_io io;int root_error;};
static int clk_prepare_enable(struct clk *c){if(c->error)return c->error;c->gets++;return 0;}
static int lya_clock_root_valid(struct lya_usb_gates *g){return g->root_error;}
static unsigned readl(void *p){return *(unsigned*)p;}
struct model {unsigned r[256],writes,drop;};
static unsigned rd(void *ctx,enum lya_gate_block b,unsigned off){struct model *m=ctx;assert(b==LYA_GATE_CRG);return m->r[off/4];}
static void wr(void *ctx,enum lya_gate_block b,unsigned off,unsigned v){
 struct model *m=ctx;assert(b==LYA_GATE_CRG);m->writes++;if(m->drop)return;
 unsigned latch,status;
 if(off==0x30 || off==0x34){latch=0x38;status=0x3c;}else{assert(off==0x50 || off==0x54);latch=0x58;status=0x5c;}
 if(off==0x30 || off==0x50){m->r[latch/4]|=v;m->r[status/4]|=v;}
 else{m->r[latch/4]&=~v;m->r[status/4]&=~v;}
}
static void delay(void *ctx){(void)ctx;}
''' + structs + callbacks + r'''
int main(void){
 struct model m={0};struct lya_usb_gates g={.base={m.r},.io={&m,rd,wr,delay}};
 struct lya_dsi0_clock_owner d={.g=&g,.client=&m};struct clk parent={0};
 struct lya_dsi0_clock c={.owner=&d,.pin=&parent};
 for(unsigned id=0;id<3;id++){
  memset(&m,0,sizeof(m));d.failed=false;d.adopting=true;parent=(struct clk){0};
  c=(struct lya_dsi0_clock){.owner=&d,.pin=&parent,.id=id};const struct lya_gate_desc *f=&lya_dsi0_gate_descs[id];
  m.r[f->latch/4]=f->mask|1;m.r[f->status/4]=f->mask|1;
  assert(!lya_dsi0_prepare(&c.hw) && c.owned && c.parent_pinned && parent.gets==1 && !m.writes);
  lya_dsi0_unprepare(&c.hw);assert(!d.failed && !c.owned && parent.gets==1 && m.r[f->latch/4]==1);
  d.adopting=false;assert(!lya_dsi0_prepare(&c.hw) && c.owned && parent.gets==1 && m.r[f->latch/4]==(f->mask|1));
  m.drop=1;lya_dsi0_unprepare(&c.hw);assert(d.failed && c.owned && parent.gets==1);
  unsigned writes=m.writes;assert(lya_dsi0_prepare(&c.hw)==-EIO && m.writes==writes);
 }
 memset(&m,0,sizeof(m));d.failed=false;d.adopting=false;parent=(struct clk){0};
 c=(struct lya_dsi0_clock){.owner=&d,.pin=&parent};m.r[0x38/4]=1U<<29;m.r[0x3c/4]=1U<<29;
 assert(lya_dsi0_prepare(&c.hw)==-EBUSY && !c.owned && !m.writes && c.parent_pinned);
 memset(&m,0,sizeof(m));parent=(struct clk){.error=-EAGAIN};c=(struct lya_dsi0_clock){.owner=&d,.pin=&parent};
 assert(lya_dsi0_prepare(&c.hw)==-EAGAIN && !c.parent_pinned && !m.writes);
 parent.error=0;m.drop=1;assert(lya_dsi0_prepare(&c.hw)==-ETIMEDOUT && d.failed && c.owned && c.parent_pinned && parent.gets==1);
 d.failed=false;c=(struct lya_dsi0_clock){.owner=&d,.id=3};d.cfgdiv_valid=false;m.r[0xec/4]=2;
 assert(!lya_dsi0_prepare(&c.hw) && d.cfgdiv_valid && d.cfgdiv==2);
 m.r[0xec/4]=3;assert(lya_dsi0_prepare(&c.hw)==-ERANGE);
 puts("ACK_DSI0_CLOCKS_HOST_PASS explicit_adoption_parent_pins_faults_and_divider_checked");
}
'''
with tempfile.TemporaryDirectory() as td:
 p=Path(td);(p/'linux').mkdir()
 (p/'linux/types.h').write_text('#pragma once\n#include <stdbool.h>\n#include <stdint.h>\ntypedef uint16_t u16;typedef uint32_t u32;typedef uint64_t u64;\n')
 (p/'linux/errno.h').write_text('#include <asm-generic/errno.h>\n')
 (p/'linux/math64.h').write_text('#include <linux/types.h>\nstatic inline u64 div64_u64(u64 a,u64 b){return a/b;}\n')
 (p/'t.c').write_text(code)
 subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-I',str(p),'-I',str(ROOT/'device/huawei/lya/ack/usb'),'-I',str(ROOT/'device/huawei/lya/ack/display'),str(p/'t.c'),'-o',str(p/'t')],check=True)
 subprocess.run([str(p/'t')],check=True)
