#!/usr/bin/env python3
"""Exercise backlight callbacks and cached brightness with modeled DSI access."""
from pathlib import Path
import subprocess
import tempfile
ROOT = Path(__file__).resolve().parents[1]
panel = (ROOT/'device/huawei/lya/ack/display/lya-dss-panel.inc').read_text()
callbacks = panel[panel.index('static int lya_backlight_update('):panel.index('static const struct backlight_ops')]
CODE = r'''
#include <assert.h>
#include <stdbool.h>
#include <errno.h>
#include <stdio.h>
#include "lya-panel-brightness.h"
#define CONFIG_HUAWEI_LYA_DSS_LDI_CLOCK_DIAG 1
#define max(a,b) ((a) > (b) ? (a) : (b))
#define READ_ONCE(v) (v)
#define WRITE_ONCE(v,x) ((v)=(x))
#define trace_printk(...) ((void)0)
#define pr_info(...) ((void)0)
static unsigned int errors;
#define drm_err(...) (errors++)
struct mutex {bool held;};
static void mutex_lock(struct mutex *m) {assert(!m->held);m->held=true;}
static void mutex_unlock(struct mutex *m) {assert(m->held);m->held=false;}
struct model {unsigned int writes,values[512],offsets[512],delays;bool bad_host;};
static unsigned int rd(void *ctx,unsigned int off) {
 struct model *m=ctx;
 switch(off) {case 0:return m->bad_host?0:0x01201210;case 4:case 0x34:case 0xb0:return 1;case 0x68:return 0;case 0x74:return 0x15;default:assert(0);return 0;}
}
static void wr(void *ctx,unsigned int off,unsigned int value) {
 struct model *m=ctx;assert(m->writes<512);
 m->offsets[m->writes]=off;m->values[m->writes++]=value;
}
static void delay(void *ctx,unsigned int us) {(void)us;((struct model *)ctx)->delays++;}
struct lya_panel {struct lya_dsi_io io;struct lya_panel_brightness brightness;bool sleeping;const unsigned char *hbm_exit;};
static int lya_panel_end_hbm(struct lya_panel *p) {assert(!p->hbm_exit);return 0;}
struct direct {struct mutex commit_lock;};
struct lya_boot_display {struct direct *direct;struct lya_panel *panel;bool faulted;};
struct backlight_device {struct lya_boot_display *data;int brightness,power;};
static void *bl_get_data(struct backlight_device *b) {return b->data;}
static int backlight_get_brightness(struct backlight_device *b) {return b->power?0:b->brightness;}
static bool live=true;
static int clock_error,clock_calls;
static bool lya_kms_direct_live_locked(struct lya_boot_display *l) {assert(l->direct->commit_lock.held);return live;}
static int lya_ldi_clock_acquire(struct lya_boot_display *l) {assert(l->direct->commit_lock.held);clock_calls++;return clock_error;}
''' + callbacks + r'''
int main(void) {
 struct model m={0};struct lya_panel panel={.io={&m,rd,wr,delay},.brightness={0x666,0}};
 struct direct d={0};
 struct lya_boot_display l={.direct=&d,.panel=&panel};
 struct backlight_device b={&l,0x666,0};
 assert(!lya_backlight_update(&b));
 assert(m.writes==2 && m.offsets[0]==0x70 && m.values[0]==0x660651 && m.values[1]==0x339);
 assert(panel.brightness.target==0x666 && lya_backlight_get(&b)==0x666 && clock_calls==1 && !d.commit_lock.held);
 b.brightness=1;assert(!lya_backlight_update(&b));assert(panel.brightness.applied==0x79 && m.values[2]==0x790051);
 b.brightness=4095;assert(!lya_backlight_update(&b));assert(m.values[4]==0xff0f51);
 b.power=4;assert(!lya_backlight_update(&b));assert(panel.brightness.target==0 && !lya_backlight_get(&b));
 panel.sleeping=true;unsigned int saved=m.writes;int clocks=clock_calls;
 b.power=0;b.brightness=700;assert(!lya_backlight_update(&b));
 assert(m.writes==saved && clock_calls==clocks && panel.brightness.target==700 && !lya_backlight_get(&b));
 /* Actual resume and its LDI/DSI ordering are exercised in test_ack_dsi_ulps.py. */
 panel.sleeping=false;
 assert(!lya_backlight_update(&b) && lya_backlight_get(&b)==700);
 assert(m.values[m.writes-2]==0xbc0251 && m.values[m.writes-1]==0x339);
 saved=m.writes;assert(lya_panel_brightness_apply(&panel.io,&panel.brightness,4096,0)==-EINVAL && m.writes==saved);
 live=false;assert(lya_backlight_update(&b)==-EIO && l.faulted && m.writes==saved && errors==1);
 live=true;l.faulted=false;clock_error=-EAGAIN;
 assert(lya_backlight_update(&b)==-EAGAIN && l.faulted && m.writes==saved);
 l.faulted=false;clock_error=0;m.bad_host=true;b.brightness=800;
 assert(lya_backlight_update(&b)==-ENODEV && l.faulted && m.writes==saved && panel.brightness.target==700);
 assert(!d.commit_lock.held);
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-brightness-') as td:
    p=Path(td);(p/'test.c').write_text(CODE)
    subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-I'+str(ROOT/'device/huawei/lya/ack/display'),str(p/'test.c'),'-o',str(p/'test')],check=True)
    subprocess.run([str(p/'test')],check=True)
print('ACK_PANEL_BRIGHTNESS_HOST_PASS')
