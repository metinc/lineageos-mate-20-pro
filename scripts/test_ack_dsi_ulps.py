#!/usr/bin/env python3
"""Exercise real four-lane ULPS code with delayed PHY transitions/failures."""
from pathlib import Path
import subprocess
import tempfile
ROOT = Path(__file__).resolve().parents[1]
panel=(ROOT/'device/huawei/lya/ack/display/lya-dss-panel.inc').read_text()
start=panel.index('static int lya_panel_resume_locked(')
resume=panel[start:panel.index('\n}',start)+2]
CODE = r'''
#include <assert.h>
#include <stdbool.h>
#include <errno.h>
#include <string.h>
#include "lya-dsi-ulps.h"
#include "lya-panel-brightness.h"
#include "lya-panel-power.h"
#include "lya-boe-ldi.h"
#include "lya-boe-dsi-host.h"
#include "lya-boe-r66451-commands.h"
struct model {
 unsigned int regs[64], offsets[1024], values[1024], writes, us;
 unsigned int transition, reads, fail, stuck_clock;
};
static unsigned int rd(void *ctx, unsigned int off) {
 struct model *m=ctx;
 if(off==0xb0 && m->transition && ++m->reads==3) {
  switch(m->transition) {
   case 1: m->regs[off/4]=LYA_DPHY_ALL_STOP|LYA_DPHY_ALL_ACTIVE|1;break;
   case 2: m->regs[off/4]&=~LYA_DPHY_DATA_ACTIVE;break;
   case 3: m->regs[off/4]&=~(LYA_DPHY_ALL_ACTIVE|1U);break;
   case 4: m->regs[off/4]=LYA_DPHY_ALL_ACTIVE|1;break;
   case 5: m->regs[off/4]=LYA_DPHY_ALL_ACTIVE|LYA_DPHY_ALL_STOP|1;break;
  }
  m->transition=0;
 }
 return m->regs[off/4];
}
static void wr(void *ctx,unsigned int off,unsigned int value) {
 struct model *m=ctx;assert(m->writes<1024);
 m->offsets[m->writes]=off;m->values[m->writes++]=value;
 if(!(off==0x94 && m->stuck_clock))m->regs[off/4]=value;
 m->reads=0;
 if(off==0x94 && !(value&3))m->transition=1;
 if(off==0xa8) m->transition=value==4?2:value==5?3:value==15?4:5;
 if(m->transition==m->fail)m->transition=0;
}
static void delay(void *ctx,unsigned int us) {((struct model*)ctx)->us+=us;}
static void init(struct model *m) {
 memset(m,0,sizeof(*m));
 m->regs[0]=0x01201210;m->regs[1]=1;m->regs[0x34/4]=1;
 m->regs[0xa4/4]=3;m->regs[0x74/4]=0x15;
 m->regs[0xb0/4]=LYA_DPHY_DATA_STOP|LYA_DPHY_ALL_ACTIVE|1;
 m->regs[0x94/4]=0x103; /* unrelated bits survive */
}
#define CONFIG_HUAWEI_LYA_DSS_LDI_CLOCK_DIAG 1
#define READ_ONCE(x) (x)
#define pr_info(...) ((void)0)
struct lya_panel_power {int error;};
int lya_panel_power_on(struct lya_panel_power *p) {return p ? p->error : 0;}
struct lya_panel {
 struct lya_dsi_io io;struct lya_dsi_ulps ulps;struct lya_panel_brightness brightness;struct lya_panel_power *power;
 unsigned int sleeping,use_ulps,ldi_ctrl;int park,park_fb;struct {int staged;} pipeline_state;
 unsigned int native_dsc,native_dphy,native_dsi_host,native_ldi,ldi_pending_active,native_power,native_resources,resource_drained,native_pctrl,native_pipeline;struct lya_dsc_io dsc_io;
};
static bool test_fhd;
#define LYA_BOE_FHD_SCANOUT test_fhd
struct scanout {bool fhd_active,qualify_fhd,pipeline_flush;struct {unsigned dma_address;} last_frame;};
struct lya_boot_display {struct scanout *direct;int plane;unsigned int frame;struct lya_panel *panel;unsigned int faulted;unsigned char *refresh;struct {struct {void *dev;} dev;} sysfb;};
static int clock_error, power_error, resource_error;
static int park_step, active_error;
static int lya_panel_disable_locked(struct lya_boot_display *l) {
 assert(!park_step++);l->panel->sleeping=1;return 0;
}
static int lya_diag_prepare_fb(int *plane,int *park) {
 assert(park_step++==1 && plane && park);return 0;
}
static int lya_kms_direct_update_locked(struct lya_boot_display *l,int *park,bool handoff,void *event,void *owner) {
 assert(!owner);
 assert(park_step++==2 && l->direct->qualify_fhd && park==&l->panel->park && !handoff && !event);
 return 0;
}
static void lya_diag_cleanup_fb(int *plane,int *park) {assert(park_step++==3 && plane && park);}
static int lya_panel_check_active(struct lya_boot_display *l) {
 assert(park_step++==4 && !l->direct->qualify_fhd);return active_error;
}
static int lya_panel_pipeline_initialize(struct lya_boot_display *l) {(void)l;return 0;}
static int lya_panel_pctrl_initialize(struct lya_boot_display *l) {(void)l;return 0;}
static int lya_panel_resources_wake(struct lya_boot_display *l) {(void)l;return resource_error;}
static unsigned int clock_calls, power_calls;
static int lya_dss_power_pin(void *dev) {(void)dev;power_calls++;return power_error;}
static int lya_ldi_clock_acquire(struct lya_boot_display *l) {(void)l;clock_calls++;return clock_error;}
static void writel(unsigned int value,void *address) {*(unsigned int *)address=value;}
static unsigned int readl(void *address) {return *(unsigned int *)address;}
''' + resume + r'''
int main(void) {
 struct model m;struct lya_dsi_ulps s;struct lya_dsi_io io={&m,rd,wr,delay};
 init(&m);memset(&s,0,sizeof(s));
 assert(!lya_dsi_ulps_enter(&io,&s) && s.active && s.lpclk==0x103);
 assert(m.writes==3 && m.offsets[0]==0x94 && m.values[0]==0x100);
 assert(m.values[1]==4 && m.values[2]==5 && !(m.regs[0xb0/4]&1));
 assert(!lya_dsi_ulps_enter(&io,&s) && m.writes==3);
 assert(!lya_dsi_ulps_exit(&io,&s) && !s.active);
 assert(m.writes==8 && m.values[3]==15 && m.values[4]==0);
 assert(m.offsets[5]==0x94 && m.values[5]==0x103);
 assert(m.offsets[6]==4 && m.values[6]==0 && m.offsets[7]==4 && m.values[7]==1);
 assert(m.us>=1005 && m.us<2000);
 assert(!lya_dsi_ulps_exit(&io,&s) && m.writes==8);
 for(unsigned int fail=1;fail<=3;fail++) {
  init(&m);memset(&s,0,sizeof(s));m.fail=fail;
  assert(lya_dsi_ulps_enter(&io,&s)==-ETIMEDOUT && !s.active);
  assert(m.writes==fail && m.us<=1100);
 }
 for(unsigned int fail=4;fail<=5;fail++) {
  init(&m);memset(&s,0,sizeof(s));assert(!lya_dsi_ulps_enter(&io,&s));m.fail=fail;
  assert(lya_dsi_ulps_exit(&io,&s)==-ETIMEDOUT && s.active);
  assert(m.writes==fail && m.us<=2200); /* no HS restore or reset after uncertainty */
 }
 init(&m);memset(&s,0,sizeof(s));m.regs[0xa4/4]=2;
 assert(lya_dsi_ulps_enter(&io,&s)==-ENODEV && !m.writes);
 init(&m);m.regs[0xa8/4]=4;
 assert(lya_dsi_ulps_enter(&io,&s)==-EINVAL && !m.writes);
 init(&m);m.regs[0x74/4]=0;
 assert(lya_dsi_ulps_enter(&io,&s)==-ETIMEDOUT && !m.writes);
 init(&m);m.regs[0xb0/4]&=~0x10U;
 assert(lya_dsi_ulps_enter(&io,&s)==-ETIMEDOUT && !m.writes);
 init(&m);assert(!lya_dsi_ulps_enter(&io,&s));m.stuck_clock=1;
 assert(lya_dsi_ulps_exit(&io,&s)==-EIO && s.active && m.writes==6);
 /* Actual resume path must keep LDI off and omit panel packets after uncertainty. */
 struct lya_panel p={.io=io,.sleeping=1,.use_ulps=1,.ldi_ctrl=5,.brightness={700,0}};
 unsigned int ldi[16]={0};struct lya_boot_display l={.panel=&p,.refresh=(unsigned char*)ldi};
 init(&m);assert(!lya_dsi_ulps_enter(&io,&p.ulps));
 assert(!lya_panel_resume_locked(&l));
 assert(!p.sleeping && !p.ulps.active && p.brightness.applied==700 && ldi[9]==5);
 assert(m.offsets[m.writes-2]==0x70 && m.values[m.writes-2]==0xbc0251);
 for(unsigned int fail=4;fail<=5;fail++) {
  init(&m);memset(&p.ulps,0,sizeof(p.ulps));p.sleeping=1;p.brightness.applied=0;ldi[9]=0;
  assert(!lya_dsi_ulps_enter(&io,&p.ulps));m.fail=fail;
  assert(lya_panel_resume_locked(&l)==-ETIMEDOUT && p.sleeping && p.ulps.active);
  assert(!ldi[9] && !p.brightness.applied && m.writes==fail);
 }
 struct lya_panel_power power={-EIO};p.power=&power;unsigned int writes=m.writes;
 assert(lya_panel_resume_locked(&l)==-EIO && m.writes==writes && !ldi[9]);
 power.error=0;clock_error=-EAGAIN;
 assert(lya_panel_resume_locked(&l)==-EAGAIN && m.writes==writes && !ldi[9]);
 clock_error=0;p.native_dsc=1;p.dsc_io=(struct lya_dsc_io){&m,rd,wr};
 m.regs[0x24/4]=1;
 assert(lya_panel_resume_locked(&l)==-EBUSY && m.writes==writes && !ldi[9]);
 assert(p.sleeping && p.ulps.active && !p.brightness.applied);
 p.native_power=1;power_error=-EAGAIN;unsigned int clocks=clock_calls;
 assert(lya_panel_resume_locked(&l)==-EAGAIN && power_calls==1 && clock_calls==clocks && m.writes==writes && !ldi[9]);
 power_error=0;clock_error=-ETIMEDOUT;
 assert(lya_panel_resume_locked(&l)==-ETIMEDOUT && power_calls==2 && clock_calls==clocks+1 && m.writes==writes && !ldi[9]);
 clock_error=0;p.native_resources=1;resource_error=-EIO;
 assert(lya_panel_resume_locked(&l)==-EIO && m.writes==writes && !ldi[9]);
 /* Qualify on the original full-size park before accepting small buffers. */
 struct scanout direct={.pipeline_flush=true};
 l.direct=&direct;l.faulted=0;test_fhd=true;
 p=(struct lya_panel){.io=io,.park_fb=1,.pipeline_state={1}};
 for(int pass=0;pass<2;pass++){
  init(&m);park_step=0;p.sleeping=0;active_error=pass?0:-EIO;
  assert(lya_panel_resume_locked(&l)==active_error);
  assert(park_step==5 && direct.fhd_active==(pass!=0) && !direct.qualify_fhd);
 }
 assert(!lya_panel_resume_locked(&l) && park_step==5);
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-ulps-') as td:
    p=Path(td);(p/'test.c').write_text(CODE)
    subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-I'+str(ROOT/'device/huawei/lya/ack/display'),str(p/'test.c'),'-o',str(p/'test')],check=True)
    subprocess.run([str(p/'test')],check=True)
print('ACK_DSI_ULPS_HOST_PASS')
