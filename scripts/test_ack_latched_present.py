#!/usr/bin/env python3
"""Exercise real plane-update event ownership across early/late success/failure."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
src = (root / 'device/huawei/lya/ack/display/lya-dss-display.c').read_text()
body = src[src.index('static void plane_update('):src.index('\nstatic void plane_disable(')]
code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <errno.h>
#define CONFIG_HUAWEI_LYA_DSS_COMPLETED_EVENT 1
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x,v) ((x)=(v))
struct drm_device {int unused;};
struct drm_crtc {int unused;};
struct drm_plane {struct drm_device *dev;};
struct drm_plane_state {bool visible;struct drm_crtc *crtc;};
struct drm_crtc_state {bool active,modeset;void *event;};
struct drm_atomic_state {struct drm_plane_state *plane;struct drm_crtc_state *cs;};
struct lya_boot_display {bool handed_off,faulted;void *direct;struct drm_atomic_state *direct_event_state;int io;};
static struct lya_boot_display lya;
static int gets,puts,sends,updates,result,get_error,errors;
static bool consume,live=true,unplugged;
static struct drm_crtc_state *expected;
static struct lya_boot_display *to_lya(struct drm_device *d) {(void)d;return &lya;}
static struct drm_plane_state *drm_atomic_get_new_plane_state(struct drm_atomic_state *s,struct drm_plane *p) {(void)p;return s->plane;}
static struct drm_crtc_state *drm_atomic_get_new_crtc_state(struct drm_atomic_state *s,struct drm_crtc *c) {(void)c;return s->cs;}
static bool drm_atomic_crtc_needs_modeset(struct drm_crtc_state *s) {return s->modeset;}
static bool drm_dev_enter(struct drm_device *d,int *idx) {(void)d;*idx=1;return !unplugged;}
static void drm_dev_exit(int idx) {assert(idx==1);}
static bool lya_kms_direct_live(struct lya_boot_display *p) {assert(p==&lya);return live;}
static void lya_screen_console_stop(void) {}
static int drm_crtc_vblank_get(struct drm_crtc *c) {assert(c);gets++;return get_error;}
static void drm_crtc_vblank_put(struct drm_crtc *c) {assert(c);puts++;}
static int lya_kms_direct_update(struct lya_boot_display *p,struct drm_plane_state *ps,struct drm_atomic_state *owner,struct drm_crtc_state *cs) {
 assert(owner && owner->plane==ps);
 assert(p==&lya && ps && cs==expected);updates++;
 if(consume && cs) {assert(cs->event);cs->event=NULL;sends++;}
 return result;
}
static bool lya_diag_hold_mark(struct lya_boot_display *p,struct drm_plane_state *s) {(void)p;(void)s;return true;}
static void drm_sysfb_plane_helper_atomic_update(struct drm_plane *p,struct drm_atomic_state *s) {(void)p;(void)s;}
static bool display_live(struct lya_boot_display *p) {(void)p;return true;}
static void lya_display_refresh(int *io) {(void)io;}
#define drm_err(...) (errors++)
''' + body + r'''
int main(void) {
 struct drm_device dev={0};struct drm_crtc crtc={0};struct drm_plane plane={&dev};
 for(int scenario=0;scenario<10;scenario++) {
  struct drm_plane_state ps={true,&crtc};struct drm_crtc_state cs={true,false,&dev};
  struct drm_atomic_state state={&ps,&cs};
  lya=(struct lya_boot_display){.handed_off=true,.direct=&dev};
  gets=puts=sends=updates=errors=0;result=get_error=0;consume=false;
  live=true;unplugged=false;
  if(scenario==0 || scenario==3)consume=true;
  if(scenario==2 || scenario==3)result=-EIO;
  if(scenario==4)get_error=-EINVAL;
  if(scenario==5)cs.modeset=true;
  if(scenario==6)cs.active=false;
  if(scenario==7)ps.visible=false;
  if(scenario==8)unplugged=true;
  if(scenario==9)live=false;
  expected=scenario<4?&cs:NULL;
  plane_update(&plane,&state);
  if(scenario>=7) {assert(!updates && !gets && !puts);continue;}
  assert(updates==1 && gets==(scenario<5) && sends==(consume && scenario<4));
  assert(puts==(scenario==0 || scenario==2 || scenario==3));
  assert(lya.faulted==(scenario==2 || scenario==3));
  assert((lya.direct_event_state==&state)==(scenario==1));
  if(consume)assert(!cs.event);else assert(cs.event==&dev);
 }
 struct drm_plane_state ps={true,&crtc};
 struct drm_crtc_state first={true,false,&dev},second={true,false,&crtc};
 struct drm_atomic_state a={&ps,&first},b={&ps,&second};
 lya=(struct lya_boot_display){.handed_off=true,.direct=&dev};
 gets=puts=sends=updates=0;result=get_error=0;consume=live=true;unplugged=false;
 expected=&first;plane_update(&plane,&a);
 expected=&second;plane_update(&plane,&b);
 assert(!first.event && !second.event && !lya.direct_event_state);
 assert(gets==2 && puts==2 && sends==2 && updates==2);
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-present-') as temporary:
    p = Path(temporary)
    (p / 'test.c').write_text(code)
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    str(p / 'test.c'), '-o', str(p / 'test')], check=True)
    subprocess.run([str(p / 'test')], check=True)
print('LATCHED_PRESENT_EVENT_OWNERSHIP_PASS early_late_failure_modeset_vblank_refs')
