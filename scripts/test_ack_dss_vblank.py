#!/usr/bin/env python3
"""Exercise actual opt-in TE/DRM event callbacks with modeled DRM primitives."""
from pathlib import Path
import subprocess
import tempfile

root=Path(__file__).resolve().parents[1]
src=(root/'device/huawei/lya/ack/display/lya-dss-vblank.inc').read_text()
start=src.index('static int lya_vblank_irq(')
end=src.index('\nstatic void lya_vblank_unregister',start)
code=r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <errno.h>
#include <stdint.h>
#include "lya-dss-ldi-window.h"
typedef uint32_t u32;
#define LYA_DSS_IRQ_TE (1U<<12)
#define LYA_DSS_IRQ_ACTIVE_START (1U<<7)
#define LYA_DSS_IRQ_FRAME_END (1U<<1)
#define CONFIG_HUAWEI_LYA_DSS_FRAME_OBSERVE 1
#define CONFIG_HUAWEI_LYA_DSS_REUSE_VACTIVE 1
#define CONFIG_HUAWEI_LYA_DSS_COMPLETED_EVENT 1
#define NOTIFY_DONE 0
#define NOTIFY_OK 1
#define READ_ONCE(v) (v)
#define WRITE_ONCE(v,x) ((v)=(x))
#define cmpxchg(p,old,newv) ({__typeof__(*(p)) previous=*(p);if(previous==(old))*(p)=(newv);previous;})
#define container_of(ptr,type,member) ((type *)((char *)(ptr)-offsetof(type,member)))
struct notifier_block {int unused;};
struct lya_dss_irq_event {unsigned events;unsigned long timestamp_ns;};
struct drm_device {int event_lock;};
struct drm_crtc {struct drm_device *dev;};
struct dma_fence {int error;};
struct drm_pending_event {struct dma_fence *fence;};
struct drm_pending_vblank_event {struct drm_pending_event base;};
struct drm_crtc_state {bool active,modeset;struct drm_pending_vblank_event *event;};
static void dma_fence_set_error(struct dma_fence *f, int err) {assert(f && err < 0);f->error=err;}
struct drm_atomic_state {struct drm_crtc_state *new;};
struct lya_frame_observation {bool started,complete;};
struct lya_boot_display {struct drm_crtc crtc;struct notifier_block vblank_nb;bool hw_vblank,faulted;int active_start_seq,active_start_ns,active_token_lock,frame_end_seq,frame_end_lock,active_start_wait,frame_observe_lock;uint32_t frame_end_address;unsigned long frame_end_ns;int ldi_window_lock;struct lya_ldi_window ldi_window;unsigned char *rdma,*refresh;struct lya_frame_observation frame_observe;struct drm_atomic_state *direct_event_state;};
static int observations,trace_events;
static void lya_frame_observation_irq(struct lya_frame_observation *o,unsigned events,uint32_t address) {
 assert(address==0x12345000);observations++;
 if(events & LYA_DSS_IRQ_ACTIVE_START)o->started=true;
 if((events & LYA_DSS_IRQ_FRAME_END) && o->started)o->complete=true;
}
#define trace_printk(...) (trace_events++)
static void atomic64_set(int *v,int n) {*v=n;}
static int atomic64_inc_return_release(int *v) {return ++*v;}
static void wake_up_all(int *v) {(*v)++;}
static uint32_t readl(void *p) {return *(uint32_t *)p;}
static bool writel_ignore;
static __attribute__((unused)) void writel(uint32_t v,void *p) {if (!writel_ignore) *(uint32_t *)p=v;}
static struct lya_boot_display lya;static int irq_count,arm_count,send_count,on_count,off_count,get_ret,put_count,last_sent_error;
static struct lya_boot_display *to_lya(struct drm_device *dev) {(void)dev;return &lya;}
static bool accept_vblank=true;
static bool drm_crtc_handle_vblank(struct drm_crtc *c) {(void)c;irq_count++;return accept_vblank;}
static int fingerprint_te_count;
static void lya_fingerprint_hbm_te(unsigned long timestamp_ns) {assert(timestamp_ns==123);fingerprint_te_count++;}
static int drm_crtc_vblank_get(struct drm_crtc *c) {(void)c;return get_ret;}
static void drm_crtc_vblank_put(struct drm_crtc *c) {(void)c;put_count++;}
static void drm_crtc_arm_vblank_event(struct drm_crtc *c,void *e) {assert(c->dev->event_lock && e);arm_count++;}
static void drm_crtc_send_vblank_event(struct drm_crtc *c,void *e) {struct drm_pending_vblank_event *v=e;assert(c->dev->event_lock && e);last_sent_error=v->base.fence?v->base.fence->error:0;send_count++;}
static void drm_crtc_vblank_on(struct drm_crtc *c) {(void)c;on_count++;}
static int panel_calls;
static int lya_panel_disable(struct lya_boot_display *display) {assert(display==&lya);panel_calls++;return 0;}
static void drm_crtc_vblank_off(struct drm_crtc *c) {(void)c;assert(panel_calls==off_count+1);off_count++;}
static struct drm_crtc_state *drm_atomic_get_new_crtc_state(struct drm_atomic_state *s,struct drm_crtc *c) {(void)c;return s->new;}
static bool drm_atomic_crtc_needs_modeset(struct drm_crtc_state *s) {return s->modeset;}
#define spin_lock_irqsave(p,flags) do {assert(!*(p));*(p)=1;(flags)=0;} while(0)
#define spin_unlock_irqrestore(p,flags) do {assert(*(p));*(p)=0;(void)(flags);} while(0)
#define drm_err(dev,fmt,...) ((void)(dev))
''' + src[start:end] + r'''
int main(void) {
 struct drm_device dev={0};lya.crtc.dev=&dev;struct drm_crtc *c=&lya.crtc;
 struct lya_dss_irq_event irq={.events=LYA_DSS_IRQ_TE,.timestamp_ns=123};
 assert(lya_vblank_irq(&lya.vblank_nb,0,&irq)==NOTIFY_DONE && !irq_count && !fingerprint_te_count);
 assert(lya_vblank_irq(&lya.vblank_nb,LYA_DSS_IRQ_TE,&irq)==NOTIFY_OK && irq_count==1 && fingerprint_te_count==1);
 irq.events=1;assert(lya_vblank_irq(&lya.vblank_nb,1,&irq)==NOTIFY_OK && irq_count==1);
 uint32_t regs[32]={0};regs[0x60/4]=0x12345000;lya.rdma=(unsigned char *)regs;
 irq.events=LYA_DSS_IRQ_ACTIVE_START;assert(lya_vblank_irq(&lya.vblank_nb,irq.events,&irq)==NOTIFY_OK);
 assert(lya.active_start_seq==1 && lya.active_start_ns==123 && lya.active_start_wait==1 && !lya.active_token_lock);
 irq.events=LYA_DSS_IRQ_FRAME_END;assert(lya_vblank_irq(&lya.vblank_nb,irq.events,&irq)==NOTIFY_OK);
 assert(lya.frame_end_ns==irq.timestamp_ns && lya.frame_end_seq==1 && lya.frame_end_address==0x12345000 && lya.active_start_wait==2);
 assert(observations==2 && trace_events==1 && !lya.frame_observe_lock && fingerprint_te_count==1);
#ifdef CONFIG_HUAWEI_LYA_DSS_IRQ_TRACE
 {int before=trace_events;accept_vblank=false;irq.events=LYA_DSS_IRQ_TE;
  assert(lya_vblank_irq(&lya.vblank_nb,irq.events,&irq)==NOTIFY_OK && trace_events==before+1);
  accept_vblank=true;}
#endif
#ifdef CONFIG_HUAWEI_LYA_DSS_LDI_STOP_WINDOW
 uint32_t ldi[32]={0};ldi[0x24/4]=0xa5;lya.refresh=(unsigned char *)ldi;
 irq.events=LYA_DSS_IRQ_ACTIVE_START;
 assert(lya_vblank_irq(&lya.vblank_nb,irq.events,&irq)==NOTIFY_OK && ldi[0x24/4]==0xa5);
 assert(lya_ldi_window_arm(&lya.ldi_window));
 assert(lya_vblank_irq(&lya.vblank_nb,irq.events,&irq)==NOTIFY_OK);
 assert(ldi[0x24/4]==0xa4 && lya.ldi_window.stopped && !lya.ldi_window.armed && !lya.ldi_window_lock);
 assert(lya_ldi_window_cancel(&lya.ldi_window));
 assert(lya_vblank_irq(&lya.vblank_nb,irq.events,&irq)==NOTIFY_OK && ldi[0x24/4]==0xa4);
 ldi[0x24/4]=0xa5;writel_ignore=true;assert(lya_ldi_window_arm(&lya.ldi_window));
 assert(lya_vblank_irq(&lya.vblank_nb,irq.events,&irq)==NOTIFY_OK);
 assert(ldi[0x24/4]==0xa5 && !lya.ldi_window.armed && !lya.ldi_window.stopped);
 writel_ignore=false;
#endif
 assert(lya_enable_vblank(c)==-ENODEV);lya.hw_vblank=true;assert(!lya_enable_vblank(c));lya_disable_vblank(c);
 struct dma_fence fence={0};struct drm_pending_vblank_event event={.base={.fence=&fence}};
 struct drm_crtc_state next={.active=true,.modeset=true,.event=&event};struct drm_atomic_state state={&next};
 lya_crtc_atomic_flush(c,&state);assert(!arm_count && next.event);
 lya_crtc_atomic_enable(c,&state);assert(on_count==1 && arm_count==1 && !next.event && !send_count);
 next.modeset=false;next.event=&event;lya_crtc_atomic_flush(c,&state);assert(arm_count==2 && !next.event && !fence.error);
 next.event=&event;get_ret=-EINVAL;lya_crtc_atomic_flush(c,&state);
 assert(arm_count==2 && !next.event && send_count==1 && last_sent_error==-EINVAL && lya.faulted);
 get_ret=0;fence.error=0;next.event=&event;lya_crtc_atomic_flush(c,&state);assert(arm_count==2 && !next.event && send_count==2 && last_sent_error==-EIO);
 fence.error=0;next.event=&event;lya_crtc_atomic_enable(c,&state);assert(!next.event && send_count==3 && on_count==2 && last_sent_error==-EIO);
 lya.faulted=false;
 get_ret=0;next.active=false;next.event=&event;lya_crtc_atomic_disable(c,&state);assert(off_count==1 && send_count==4 && !next.event);
 lya.hw_vblank=false;lya_crtc_atomic_enable(c,&state);assert(on_count==2);
 fence.error=0;lya.hw_vblank=true;next.active=true;next.event=&event;lya.direct_event_state=&state;
 lya_crtc_atomic_flush(c,&state);assert(send_count==5 && arm_count==2 && put_count==1 && !next.event && !lya.direct_event_state);
 assert(!fence.error);struct drm_atomic_state other={&next};next.event=&event;lya.direct_event_state=&other;
 lya_crtc_atomic_flush(c,&state);assert(arm_count==3 && send_count==5 && put_count==1 && lya.direct_event_state==&other);
 next.event=&event;lya.faulted=true;lya_crtc_atomic_flush(c,&other);
 assert(!next.event && !lya.direct_event_state && send_count==6 && put_count==2 && last_sent_error==-EIO);
 event.base.fence=NULL;next.event=&event;lya_crtc_atomic_flush(c,&state);
 assert(!next.event && send_count==7);
 lya.faulted=false;get_ret=-EINVAL;next.event=&event;
 lya_crtc_atomic_flush(c,&state);
 assert(!next.event && lya.faulted && send_count==8 && arm_count==3);
 fence.error=0;event.base.fence=&fence;next.event=&event;next.active=false;
 lya_crtc_atomic_disable(c,&state);
 assert(!next.event && send_count==9 && off_count==2 && last_sent_error==-EIO);
 /* Latch presentation consumes only its own event, exactly once. It
  * neither drops the caller's vblank reference nor changes a read fence. */
 lya.faulted=false;next.active=true;next.modeset=false;next.event=&event;
 int sent=send_count,puts=put_count;
 lya_latch_present_event(&lya,&next);
 assert(send_count==sent+1 && !next.event && put_count==puts);
 lya_latch_present_event(&lya,&next);assert(send_count==sent+1);
 next.event=&event;next.modeset=true;lya_latch_present_event(&lya,&next);
 assert(next.event==&event && send_count==sent+1);
 next.modeset=false;next.active=false;lya_latch_present_event(&lya,&next);
 assert(next.event==&event && send_count==sent+1);
 next.active=true;lya.faulted=true;lya_latch_present_event(&lya,&next);
 lya_latch_present_event(&lya,NULL);
 assert(next.event==&event && send_count==sent+1 && put_count==puts);
 assert(!dev.event_lock);return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-vblank-') as tmp:
    p=Path(tmp);(p/'test.c').write_text(code)
    for option in ([], ['-DCONFIG_HUAWEI_LYA_DSS_LDI_STOP_WINDOW'], ['-DCONFIG_HUAWEI_LYA_DSS_IRQ_TRACE'], ['-DCONFIG_HUAWEI_LYA_DSS_IRQ_TRACE','-DCONFIG_HUAWEI_LYA_DSS_LDI_STOP_WINDOW']):
        subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror',*option,'-I',str(root/'device/huawei/lya/ack/display'),str(p/'test.c'),'-o',str(p/'test')],check=True)
        subprocess.run([str(p/'test')],check=True)
print('DSS TE/DRM callbacks: event arming, modeset and failure handling passed')
