#!/usr/bin/env python3
"""Exercise the real direct KMS update orchestration with modeled hardware."""
from pathlib import Path
import subprocess
import tempfile

root=Path(__file__).resolve().parents[1]
src=(root/'device/huawei/lya/ack/display/lya-dss-kms-direct.inc').read_text()
start=src.index('static int lya_kms_direct_update(')
end=src.index('\nstatic int lya_kms_direct_prepare(',start)
live_start=src.index('static int lya_kms_direct_timeout(')
clock_start=src.index('static u32 lya_ldi_clock_read(')
clock_end=src.index('\n#endif',clock_start)
code=r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <errno.h>
#define __iomem
typedef uint64_t u64;typedef uint32_t u32;typedef int64_t s64;
#include "lya-dss-vactive-token.h"
#include "lya-dss-ldi-window.h"
#include "lya-dss-porch-window.h"
#ifdef CONFIG_HUAWEI_LYA_DSS_LDI_CLOCK_DIAG
#include "lya-ldi-clock-core.h"
struct clk {int enabled;unsigned long rate;};
struct lya_usb_voltage {int held;};
static int clk_prepare_enable(struct clk *c) {c->enabled++;return 0;}
static void clk_disable_unprepare(struct clk *c) {c->enabled--;}
static unsigned long clk_get_rate(struct clk *c) {return c->rate;}
static int lya_usb_clocks_health(struct clk *c) {return c->enabled?0:-1;}
static int lya_ldi_ppll2_health(struct clk *c) {return c->enabled?0:-1;}
static int lya_ldi_voltage_health(struct lya_usb_voltage *v) {return v->held?0:-1;}
static int lya_ldi_voltage_enable(struct lya_usb_voltage *v) {v->held++;return 0;}
static int lya_ldi_voltage_disable(struct lya_usb_voltage *v) {v->held--;return 0;}
#endif
#define CONFIG_HUAWEI_LYA_DSS_FRAME_OBSERVE 1
#ifndef CONFIG_HUAWEI_LYA_DSS_LDI_STOP_WINDOW
#define CONFIG_HUAWEI_LYA_DSS_REUSE_VACTIVE 1
#endif
#define CONFIG_HUAWEI_LYA_DSS_DEFER_RETIRE_REFRESH 1
#define CONFIG_HUAWEI_LYA_DSS_ORDERED_RETIRE 1
#define CONFIG_HUAWEI_LYA_DSS_MIF_TRACE 1
#define CONFIG_HUAWEI_LYA_DSS_LATCH_RETRY 1
struct lya_frame_observation {bool armed,complete;u32 address;};
struct drm_format_info {unsigned format;};
struct drm_gem_object {u64 size;};
struct drm_gem_dma_object {struct drm_gem_object base;u64 dma_addr;};
#define to_drm_gem_dma_obj(obj) ((struct drm_gem_dma_object *)(obj))
struct drm_framebuffer {struct drm_gem_object *obj;unsigned offsets[1],pitches[1];struct drm_format_info *format;};
struct drm_plane_state {struct drm_framebuffer *fb;};
struct lya_direct_io {int unused;};
struct mutex {int held;};
static void mutex_lock(struct mutex *m) {assert(!m->held);m->held=1;}
static void mutex_unlock(struct mutex *m) {assert(m->held);m->held=0;}
struct lya_direct_frame {u64 dma_address,physical_address,size;unsigned expected_current_address,pitch,fourcc;bool defer_refresh,flush_overlay,flush_pipeline,fhd_active,qualify_fhd;};
struct lya_boot_display;
struct drm_atomic_state {int unused;};
struct drm_crtc_state {int event; bool active, modeset;};
#ifdef CONFIG_HUAWEI_LYA_DSS_FLIP_DONE_TAIL
static bool overlap_retirement;
static int device_refs;
static bool drm_atomic_crtc_needs_modeset(struct drm_crtc_state *s) { return s->modeset; }
static bool drm_dev_enter(int *dev, int *idx) { assert(dev); *idx=7; device_refs++; return true; }
static void drm_dev_exit(int idx) { assert(idx==7 && device_refs==1); device_refs--; }
#define smp_store_release(p, v) (*(p)=(v))
#endif
#define lockdep_assert_held(m) ((void)(m))
struct lya_kms_direct {struct drm_atomic_state *retire_owner; struct drm_plane_state *retire_plane; struct lya_direct_frame retire_frame; s64 retire_seq; int retire_dev_idx; int (*resume_panel)(struct lya_boot_display *);int (*check_panel_active)(struct lya_boot_display *);struct lya_direct_frame last_frame;struct lya_direct_io io;struct mutex commit_lock;bool fhd_active,qualify_fhd,started,pipeline_flush,porch_window,porch_stop_written,stopped_handoff,stopped_owned,latch_present;u32 stopped_address;u64 stopped_drains;u32 porch_pending;struct lya_porch_token porch_token;unsigned char *smmu,*mif;u64 consumed_active_seq;
#ifdef CONFIG_HUAWEI_LYA_DSS_LDI_CLOCK_DIAG
unsigned char *media_crg;struct clk *ppll0,*ppll2;struct lya_usb_voltage *ldi_voltage;struct lya_ldi_clock_state clock_state;bool clock_resources,clock_irq_gated,bus_drain;u64 completed_drains;
#endif
};
struct lya_diag_hold {bool recycle;bool drained_retire;};
struct lya_boot_display {struct {int dev;} sysfb;struct lya_kms_direct *direct;struct lya_diag_hold *diag_hold;u64 frame;int active_start_seq,active_start_ns,active_token_lock,frame_end_seq,frame_end_lock,active_start_wait,io,frame_observe_lock;u32 frame_end_address;u64 frame_end_ns;int ldi_window_lock;struct lya_ldi_window ldi_window;void *dss_irq;unsigned char *rdma,*refresh;bool faulted;struct lya_frame_observation frame_observe;};
static int fail,trace[12],n,logs,refreshes,retired,fast_trial;
static struct drm_gem_object *drm_gem_fb_get_obj(struct drm_framebuffer *fb,int p) {(void)p;return fb->obj;}
static s64 atomic64_read(int *p) {return *p;}
static s64 atomic64_read_acquire(int *p) {return *p;}
static u64 fake_now=20000000;
static __attribute__((unused)) u64 ktime_get_ns(void) {return fake_now;}
static void lya_display_refresh(int *io) {(void)io;trace[n++]=1;refreshes++;
#if defined(CONFIG_HUAWEI_LYA_DSS_LDI_STOP_WINDOW) && defined(CONFIG_HUAWEI_LYA_DSS_DEFER_PROGRAM_REFRESH)
 if(fail==0 && refreshes==((lya.direct->porch_window || fast_trial)?1:2))assert(lya.ldi_window.stopped);
#endif
if(lya.ldi_window.armed && fail!=1 && fail!=20){lya_ldi_window_stopped(&lya.ldi_window);}if((fail==9 && refreshes==2) || (fail==18 && refreshes==3))*(u32 *)(lya.rdma+0x60)=0x100010;if(fail!=1 && !(fail==8 && refreshes==2) && !(fail==19 && refreshes==3))lya.active_start_seq++;if((refreshes==3 || ((lya.direct->porch_window || fast_trial) && refreshes==2) || ((fail==13 || fail==20) && refreshes==2) || (fail==18 && refreshes==4)) && fail!=10){lya.frame_end_seq++;lya.frame_end_address=fail==11?0x36500000:0x100010;lya.frame_observe.complete=fail!=11 && fail!=17;}}
#define drm_info(dev, ...) ((void)(dev))
static uintptr_t mif_base;static unsigned mif_offsets[8],mif_count;static bool mif_log;
static u32 readl(void *p) {uintptr_t a=(uintptr_t)p;if(mif_log && a>=mif_base && a<mif_base+0x1000){assert(mif_count<8);mif_offsets[mif_count++]=a-mif_base;}return *(u32 *)p;}
#if defined(CONFIG_HUAWEI_LYA_DSS_DIAG_DATA_GATE) || defined(CONFIG_HUAWEI_LYA_DSS_LDI_CLOCK_DIAG)
static void *clock_reg;
static void writel(u32 value,void *p) {if(p==clock_reg){u32 mask=value>>16;*(u32 *)p=(*(u32 *)p&~mask)|(value&mask);}else if(fail!=25)*(u32 *)p=value;}
#endif
static bool trace_on;
static unsigned frame_logs;
static bool tracing_is_on(void) { return trace_on; }
#define pr_info(...) (frame_logs++)
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
static void fake_log(const char *fmt, ...) {(void)fmt;logs++;}
#define drm_err(dev,...) do {(void)(dev);fake_log(__VA_ARGS__);} while (0)
#define READ_ONCE(v) (v)
#define WRITE_ONCE(v,x) ((v)=(x))
#define spin_lock_irqsave(p,flags) do {assert(!*(p));*(p)=1;(flags)=0;} while(0)
#define spin_unlock_irqrestore(p,flags) do {assert(*(p));*(p)=0;(void)(flags);} while(0)
static void fake_trace(const char *fmt, ...) {(void)fmt;}
#define trace_printk(...) fake_trace(__VA_ARGS__)
static void lya_frame_observation_reset(struct lya_frame_observation *o) {o->armed=false;o->complete=false;o->address=0;}
static bool lya_frame_observation_arm(struct lya_frame_observation *o,u32 a) {assert(a);o->armed=true;o->address=a;return true;}
static bool display_live(struct lya_boot_display *p) {(void)p;return true;}
'''
# Define the object used by the refresh mock before the extracted function.
code=code.replace('static int fail,trace[12],n,logs,refreshes,retired,fast_trial;',
                  'static int fail,trace[12],n,logs,refreshes,retired,fast_trial; static struct lya_boot_display lya;')
direct_header=(root/'device/huawei/lya/ack/display/lya-dss-direct.h').read_text()
geometry_start=direct_header.index('static inline bool lya_direct_geometry_matches(')
geometry_end=direct_header.index('static inline int lya_direct_present(',geometry_start)
code += direct_header[geometry_start:geometry_end]
code += '\n#ifdef CONFIG_HUAWEI_LYA_DSS_LDI_CLOCK_DIAG\n' + src[clock_start:clock_end] + '\n#endif\n'
code += r'''
#define msecs_to_jiffies(ms) (ms)
static void fake_wait_hook(int timeout)
{
 if(timeout==25 && (fail==15 || fail==16)){
  lya.frame_end_seq++;
  lya.frame_end_address=fail==15?0x100010:0x36500000;
  lya.frame_observe.complete=fail==15;
 }
 if(timeout!=1000 || fail<29 || refreshes<3)
  return;
 lya.frame_end_seq++;
 lya.frame_end_address=0x100010;
 lya.frame_observe.complete=fail==29 && refreshes==4;
 if(fail==31)
  *(u32 *)(lya.rdma+0x64)=1;
}
#define wait_event_timeout(q,condition,timeout) ((void)(q),fake_wait_hook(timeout),(condition)?1L:0L)
static __attribute__((unused)) int lya_dss_irq_gate_pending(void *irq,u32 *pending) {assert(irq);*pending=0;return 0;}
static __attribute__((unused)) int lya_dss_irq_gate_observe(void *irq,u32 *pending) {assert(irq);*pending=0;return 0;}
static int lya_dss_irq_gate_begin(void *irq) {assert(irq);trace[n++]=2;if(fail==14)fake_now=50000001;if(fail==21)*(u32 *)(lya.refresh+0x54)=8;if(fail==22)lya.active_start_seq++;if(fail==24)fake_now=34000001;return fail==2?-EBUSY:0;}
static bool lya_diag_hold_mark(struct lya_boot_display *p,struct drm_plane_state *s) {(void)p;(void)s;trace[n++]=3;return fail!=3;}
static int lya_diag_retire_replaced(struct lya_boot_display *p,struct drm_plane_state *s) {(void)p;(void)s;retired++;return fail==12?-EINVAL:0;}
#ifdef CONFIG_HUAWEI_LYA_DSS_LDI_CLOCK_DIAG
static int drains,aborted,drained_retired,active_checks,active_error;
static int check_panel_active(struct lya_boot_display *p) {
 assert(p->direct->commit_lock.held && drains==1 && retired==1);
 active_checks++;return active_error;
}
static int lya_ldi_bus_drain(struct lya_usb_voltage *v) {assert(v->held);assert(!(*(u32 *)(lya.refresh+0x24)&1));drains++;return fail==28?-ETIMEDOUT:0;}
static int lya_dss_irq_gate_abort(void *irq) {assert(irq);aborted++;return 0;}
static int lya_diag_retire_drained(struct lya_boot_display *p,struct drm_plane_state *s) {assert(drains && !aborted);drained_retired++;return lya_diag_retire_replaced(p,s);}
#endif
static int lya_dss_direct_execute(const struct lya_direct_io *io,const struct lya_direct_frame *f) {
 assert(f->flush_pipeline==lya.direct->pipeline_flush);
#ifdef CONFIG_HUAWEI_LYA_DSS_OVL_FLUSH
 assert(f->flush_overlay);
#else
 assert(!f->flush_overlay);
#endif
#ifdef CONFIG_HUAWEI_LYA_DSS_DIAG_DATA_GATE
 assert((*(u32 *)(lya.refresh+0x24) & 5)==4);
#endif
#ifdef CONFIG_HUAWEI_LYA_DSS_DEFER_PROGRAM_REFRESH
 assert(f->defer_refresh);
#else
 assert(!f->defer_refresh);
#endif
 (void)io;assert(lya.direct->commit_lock.held);trace[n++]=4;assert(f->dma_address==0x100010 && f->physical_address==0x100010 && f->size==17971200);
 assert(f->expected_current_address==0x36500000 && f->pitch==5760 && f->fourcc==7);
 *(u32 *)(lya.rdma+0x60)=fail==7?0:((fail==9 || fail==18 || fail==19)?f->expected_current_address:(u32)f->dma_address);
 *(u32 *)(lya.rdma+0x64)=f->pitch/16U;
 return fail==4?-ENODEV:0;
}
static int lya_dss_irq_gate_clear(void *irq) {assert(irq);trace[n++]=6;return fail==6?-EIO:0;}
static int lya_dss_irq_gate_end(void *irq) {assert(irq);trace[n++]=5;return fail==5?-EIO:0;}
#ifdef CONFIG_HUAWEI_LYA_DSS_COMPLETED_EVENT
static int latch_events,event_race;
static void lya_latch_present_event(struct lya_boot_display *p,struct drm_crtc_state *cs) {
 assert(p==&lya);
 if(cs) {assert(cs->event && !retired && !drains);cs->event=0;latch_events++;if(event_race){p->frame_end_seq++;p->frame_end_address=0x100010;p->frame_observe.complete=true;}}
}
#endif
''' + src[live_start:start] + src[start:end] + r'''
int main(void) {
 struct lya_kms_direct direct={0};struct drm_gem_dma_object obj={{17971216},0x100000};
 u32 mif[1024]={0};direct.mif=(unsigned char *)mif;mif_base=(uintptr_t)mif;
 struct drm_format_info fmt={7};struct drm_framebuffer fb={&obj.base,{16},{5760},&fmt};
 struct drm_plane_state state={&fb};
 {
  lya=(struct lya_boot_display){.frame_end_seq=7,.frame_end_address=0x1110};
  u64 baseline=lya_frame_end_snapshot(&lya);
  assert(baseline==7 && !lya_frame_end_matches(&lya,baseline,0x1110));
  lya.frame_end_seq=8;
  assert(!lya_frame_end_matches(&lya,baseline,0x2220));
  assert(lya_frame_end_matches(&lya,baseline,0x1110));
  assert(!lya.frame_end_lock);
 }
 {
  static const unsigned expected[]={0x614,0x624,0x634,0x644,0x794,0x7a4,0x7b4,0x7c4};
  lya=(struct lya_boot_display){.direct=&direct};mif_count=0;mif_log=true;
  lya_kms_trace_mif(&lya,"test");mif_log=false;assert(mif_count==8);
  for(unsigned i=0;i<8;i++)assert(mif_offsets[i]==expected[i]);
 }
 {
  u32 regs[64]={0};lya=(struct lya_boot_display){.direct=&direct,.refresh=(unsigned char *)regs,.rdma=(unsigned char *)regs};
  assert(lya_kms_direct_live(&lya));
  lya.faulted=true;assert(!lya_kms_direct_live(&lya));
  direct.started=true;assert(!lya_kms_direct_live(&lya));direct.started=false;
 }
#ifndef CONFIG_HUAWEI_LYA_DSS_LDI_STOP_WINDOW
 for(fail=0;fail<=9;fail++) {
  direct.pipeline_flush=fail&1;
  u32 regs[64]={0},smmu[64]={0};direct.started=false;direct.consumed_active_seq=0;direct.smmu=(unsigned char *)smmu;lya=(struct lya_boot_display){.direct=&direct,.frame=0x36500000,.dss_irq=&direct,.refresh=(unsigned char *)regs,.rdma=(unsigned char *)regs};n=0;logs=0;refreshes=0;
  int ret=lya_kms_direct_update(&lya,&state,NULL,NULL);assert((ret==0)==(fail==0 || fail==9));
  assert(logs==(fail==1 || fail==3 || fail==4 || fail==6 || fail==7 || fail==8));
  assert(trace[0]==1);
  if(fail==1){assert(ret==-ETIMEDOUT && n==1 && !direct.started);continue;}
  assert(trace[1]==2);
  if(fail==2){assert(n==2 && !direct.started);continue;}
  assert(trace[2]==3);
  if(fail==3){assert(n==4 && !direct.started);continue;}
  assert(trace[3]==4);
  if(fail==4){assert(n==5 && trace[4]==5);continue;}
  assert(trace[4]==6 && trace[5]==5);
  if(fail!=6)assert(lya.frame_observe.armed && lya.frame_observe.address==0x100010);
  else assert(!lya.frame_observe.armed);
  assert(!lya.frame_observe_lock);
  if(fail==5 || fail==6)assert(n==6);
  else if(fail==7)assert(n==8 && trace[6]==1 && trace[7]==1 && refreshes==3);
  else assert(n==7 && trace[6]==1 && refreshes==2);
  if(fail==8)assert(ret==-ETIMEDOUT);
  assert(direct.started==(fail==0 || fail==5 || fail==6 || fail==7 || fail==8 || fail==9));
  assert(lya.frame==(direct.started?0x100010:0x36500000));
 }
 for(fail=0;fail<=12;fail++) {
  if(fail>0 && fail<10)continue;
  u32 regs[64]={0},smmu[64]={0};struct lya_diag_hold hold={.recycle=true};
  direct.started=false;direct.consumed_active_seq=0;direct.smmu=(unsigned char *)smmu;
  lya=(struct lya_boot_display){.direct=&direct,.diag_hold=&hold,.frame=0x36500000,.dss_irq=&direct,.refresh=(unsigned char *)regs,.rdma=(unsigned char *)regs};
  n=logs=refreshes=retired=0;
  int ret=lya_kms_direct_update(&lya,&state,NULL,NULL);
  assert(refreshes==3);
  if(fail==10 || fail==11)assert(ret==-ETIMEDOUT && retired==0);
  else if(fail==12)assert(ret==-EINVAL && retired==1);
  else assert(ret==0 && retired==1);
 }
 {
  u32 regs[64]={0},smmu[64]={0};struct lya_diag_hold hold={.recycle=true};
  fail=13;direct.started=false;direct.consumed_active_seq=9;direct.smmu=(unsigned char *)smmu;
  lya=(struct lya_boot_display){.direct=&direct,.diag_hold=&hold,.frame=0x36500000,.dss_irq=&direct,.refresh=(unsigned char *)regs,.rdma=(unsigned char *)regs,.active_start_seq=10,.active_start_ns=19999999};
  n=logs=refreshes=retired=0;
  assert(!lya_kms_direct_update(&lya,&state,NULL,NULL));
  assert(trace[0]==2 && refreshes==2 && retired==1 && direct.consumed_active_seq==10);
 }
 {
  u32 regs[64]={0},smmu[64]={0};struct lya_diag_hold hold={.recycle=true};
  fail=14;fake_now=20000000;direct.started=false;direct.consumed_active_seq=9;direct.smmu=(unsigned char *)smmu;
  lya=(struct lya_boot_display){.direct=&direct,.diag_hold=&hold,.frame=0x36500000,.dss_irq=&direct,.refresh=(unsigned char *)regs,.rdma=(unsigned char *)regs,.active_start_seq=10,.active_start_ns=19999999};
  n=logs=refreshes=retired=0;
  assert(!lya_kms_direct_update(&lya,&state,NULL,NULL));
  assert(trace[0]==2 && trace[1]==5 && trace[2]==1 && trace[3]==2);
  assert(refreshes==3 && retired==1 && direct.consumed_active_seq==11);
 }
 for(fail=15;fail<=16;fail++) {
  u32 regs[64]={0},smmu[64]={0};struct lya_diag_hold hold={.recycle=true};
  direct.started=false;direct.consumed_active_seq=0;direct.smmu=(unsigned char *)smmu;
  lya=(struct lya_boot_display){.direct=&direct,.diag_hold=&hold,.frame=0x36500000,.dss_irq=&direct,.refresh=(unsigned char *)regs,.rdma=(unsigned char *)regs};
  n=logs=refreshes=retired=0;
  assert(!lya_kms_direct_update(&lya,&state,NULL,NULL));
  assert(refreshes==(fail==15?2:3) && retired==1);
 }
 {
  u32 regs[64]={0},smmu[64]={0};struct lya_diag_hold hold={.recycle=true};
  fail=17;direct.started=false;direct.consumed_active_seq=0;direct.smmu=(unsigned char *)smmu;
  lya=(struct lya_boot_display){.direct=&direct,.diag_hold=&hold,.frame=0x36500000,.dss_irq=&direct,.refresh=(unsigned char *)regs,.rdma=(unsigned char *)regs};
  n=logs=refreshes=retired=0;
  assert(lya_kms_direct_update(&lya,&state,NULL,NULL)==-ETIMEDOUT);
  assert(refreshes==3 && retired==0 && lya.frame_end_address==0x100010);
 }
 {
  u32 regs[64]={0},smmu[64]={0};struct lya_diag_hold hold={.recycle=true};
  fail=18;direct.started=false;direct.consumed_active_seq=0;direct.smmu=(unsigned char *)smmu;
  lya=(struct lya_boot_display){.direct=&direct,.diag_hold=&hold,.frame=0x36500000,.dss_irq=&direct,.refresh=(unsigned char *)regs,.rdma=(unsigned char *)regs};
  n=logs=refreshes=retired=0;
  assert(!lya_kms_direct_update(&lya,&state,NULL,NULL));
  assert(refreshes==4 && retired==1 && !logs && lya.frame_end_address==0x100010);
 }
 {
  u32 regs[64]={0},smmu[64]={0};struct lya_diag_hold hold={.recycle=true};
  fail=19;direct.started=false;direct.consumed_active_seq=0;direct.smmu=(unsigned char *)smmu;
  lya=(struct lya_boot_display){.direct=&direct,.diag_hold=&hold,.frame=0x36500000,.dss_irq=&direct,.refresh=(unsigned char *)regs,.rdma=(unsigned char *)regs};
  n=logs=refreshes=retired=0;
  assert(lya_kms_direct_update(&lya,&state,NULL,NULL)==-ETIMEDOUT);
  assert(refreshes==3 && retired==0);
 }
#ifdef CONFIG_HUAWEI_LYA_DSS_WAIT_TE_WINDOW
 for(fail=20;fail<=24;fail++) {
  u32 regs[64]={0},smmu[64]={0};struct lya_diag_hold hold={.recycle=true};
  direct.started=false;direct.consumed_active_seq=9;direct.smmu=(unsigned char *)smmu;
  lya=(struct lya_boot_display){.direct=&direct,.diag_hold=&hold,.frame=0x36500000,.dss_irq=&direct,.refresh=(unsigned char *)regs,.rdma=(unsigned char *)regs,.active_start_seq=10,.active_start_ns=1000000};
  regs[0x54/4]=fail==23?8:0x80;fake_now=28000000;n=logs=refreshes=retired=0;
  assert(!lya_kms_direct_update(&lya,&state,NULL,NULL));
  if(fail==20)assert(trace[0]==2 && refreshes==2 && retired==1);
  else if(fail==23)assert(trace[0]==1 && refreshes==3 && retired==1);
  else assert(trace[0]==2 && trace[1]==5 && trace[2]==1 && refreshes==3 && retired==1);
 }
#endif
#else
 for(fail=0;fail<=4;fail++) {
  u32 regs[64]={0},smmu[64]={0};struct lya_diag_hold hold={.recycle=true};
  direct.started=false;direct.smmu=(unsigned char *)smmu;
  lya=(struct lya_boot_display){.direct=&direct,.diag_hold=&hold,.frame=0x36500000,.dss_irq=&direct,.refresh=(unsigned char *)regs,.rdma=(unsigned char *)regs};
  n=logs=refreshes=retired=0;
  int ret=lya_kms_direct_update(&lya,&state,NULL,NULL);
  assert((ret==0)==(fail==0));
  assert(!lya.ldi_window.armed && !lya.ldi_window.stopped && !lya.ldi_window_lock);
  if(fail==0)assert(retired==1 && refreshes==3);
  else assert(retired==0 && refreshes>=2);
 }
 {
  u32 regs[64]={0},smmu[64]={0};struct lya_diag_hold hold={.recycle=true};
  fail=20;direct.started=false;direct.smmu=(unsigned char *)smmu;
  lya=(struct lya_boot_display){.direct=&direct,.diag_hold=&hold,.frame=0x36500000,.dss_irq=&direct,.refresh=(unsigned char *)regs,.rdma=(unsigned char *)regs};
  n=logs=refreshes=retired=0;
  assert(lya_kms_direct_update(&lya,&state,NULL,NULL)==-EIO);
  assert(!lya.ldi_window.armed && !lya.ldi_window.stopped && refreshes==2 && retired==0);
 }
#ifdef CONFIG_HUAWEI_LYA_DSS_DIAG_DATA_GATE
 {
  u32 regs[64]={0},smmu[64]={0};struct lya_diag_hold hold={.recycle=true};
  fail=0;direct.started=false;direct.smmu=(unsigned char *)smmu;
  regs[0x24/4]=0xa0;
  lya=(struct lya_boot_display){.direct=&direct,.diag_hold=&hold,.frame=0x36500000,.dss_irq=&direct,.refresh=(unsigned char *)regs,.rdma=(unsigned char *)regs};
  n=logs=refreshes=retired=0;
  assert(!lya_kms_direct_update(&lya,&state,NULL,NULL));
  assert(regs[0x24/4]==0xa4 && retired==1);
 }
 {
  u32 regs[64]={0},smmu[64]={0};struct lya_diag_hold hold={.recycle=true};
  fail=25;direct.started=false;direct.smmu=(unsigned char *)smmu;
  lya=(struct lya_boot_display){.direct=&direct,.diag_hold=&hold,.frame=0x36500000,.dss_irq=&direct,.refresh=(unsigned char *)regs,.rdma=(unsigned char *)regs};
  n=logs=refreshes=retired=0;
  assert(lya_kms_direct_update(&lya,&state,NULL,NULL)==-EIO);
  assert(!lya.ldi_window.armed && !lya.ldi_window.stopped && retired==0);
 }
 {
  u32 regs[64]={0},smmu[64]={0};struct lya_diag_hold hold={.recycle=true};
  fail=26;direct.started=false;direct.smmu=(unsigned char *)smmu;
  regs[0x24/4]=0xa1;
  lya=(struct lya_boot_display){.direct=&direct,.diag_hold=&hold,.frame=0x36500000,.dss_irq=&direct,.refresh=(unsigned char *)regs,.rdma=(unsigned char *)regs};
  n=logs=refreshes=retired=0;
  assert(lya_kms_direct_update(&lya,&state,NULL,NULL)==-EIO);
  assert(regs[0x24/4]==0xa1 && retired==0);
 }
#endif
#endif
#ifdef CONFIG_HUAWEI_LYA_DSS_LDI_CLOCK_DIAG
 {
  u32 regs[64]={0},smmu[64]={0},media[64]={0};
  struct lya_diag_hold hold={.recycle=true};
  struct clk p0={.rate=1660000000UL},p2={.rate=1920000000UL};
  struct lya_usb_voltage vote={0};
  direct=(struct lya_kms_direct){.smmu=(unsigned char *)smmu,.mif=(unsigned char *)mif,.media_crg=(unsigned char *)media,
      .ppll0=&p0,.ppll2=&p2,.ldi_voltage=&vote};
  media[0x60/4]=0x4885;clock_reg=&media[0x60/4];
  lya=(struct lya_boot_display){.direct=&direct,.diag_hold=&hold,.frame=0x36500000,.dss_irq=&direct,.refresh=(unsigned char *)regs,.rdma=(unsigned char *)regs};
  fail=0;n=logs=refreshes=retired=0;
  assert(!lya_kms_direct_update(&lya,&state,NULL,NULL));
  assert(media[0x60/4]==0x4905 && direct.clock_state.dirty && direct.clock_resources);
  assert(p0.enabled==1 && p2.enabled==1 && vote.held==1 && !direct.clock_irq_gated && retired==1);
  p2.enabled=0;direct.started=false;lya.faulted=false;lya.frame=0x36500000;fail=27;
  n=logs=refreshes=retired=0;
  assert(lya_kms_direct_update(&lya,&state,NULL,NULL)==-EIO);
  assert(media[0x60/4]==0x4885 && !direct.clock_state.dirty && direct.clock_resources && retired==0);
 }
 for(int scenario=0;scenario<4;scenario++) {
  u32 regs[64]={0};struct lya_usb_voltage vote={.held=1};
  direct=(struct lya_kms_direct){.ldi_voltage=&vote};
  lya=(struct lya_boot_display){.direct=&direct,.dss_irq=&direct,.refresh=(unsigned char *)regs};
  fail=scenario==0?0:scenario==1?28:scenario==2?2:25;
  regs[0x24/4]=0xa1;n=drains=aborted=retired=drained_retired=0;
  int ret=lya_kms_direct_drain(&lya, false);
  assert(ret==(scenario==0?0:scenario==1?-ETIMEDOUT:scenario==2?-EBUSY:-EIO));
  assert(drains==(scenario<2) && aborted==(scenario==1));
  assert(!retired && !drained_retired);
  assert(direct.completed_drains==(scenario==0));
 }
 for(int scenario=0;scenario<3;scenario++) {
  u32 regs[64]={0},smmu[64]={0},media[64]={0};
  struct lya_diag_hold hold={.recycle=true};
  struct clk p0={.rate=1660000000UL},p2={.rate=1920000000UL};
  struct lya_usb_voltage vote={0};
  direct=(struct lya_kms_direct){.smmu=(unsigned char *)smmu,.mif=(unsigned char *)mif,.media_crg=(unsigned char *)media,
      .ppll0=&p0,.ppll2=&p2,.ldi_voltage=&vote,.bus_drain=true,.check_panel_active=check_panel_active};
  media[0x60/4]=0x4885;clock_reg=&media[0x60/4];
  lya=(struct lya_boot_display){.direct=&direct,.diag_hold=&hold,.frame=0x36500000,.dss_irq=&direct,.refresh=(unsigned char *)regs,.rdma=(unsigned char *)regs};
  fail=scenario==1?28:0;n=logs=refreshes=retired=drains=aborted=drained_retired=active_checks=0;active_error=scenario==2?-EIO:0;
  int ret=lya_kms_direct_update(&lya,&state,NULL,NULL);
  assert(ret==(scenario==1?-ETIMEDOUT:active_error));
  assert(drains==1 && aborted==(scenario==1));
  assert(retired==(scenario!=1) && drained_retired==(scenario!=1));
  assert(active_checks==(scenario!=1));
  assert(lya.faulted==!!scenario);
 }
 /* Frame-end IRQs alone cannot release the producer. After a restart only
  * fresh ordered completion followed by a bus drain permits retirement. */
 for(fail=29;fail<=31;fail++) {
  u32 regs[64]={0},smmu[64]={0};
  struct lya_diag_hold hold={.recycle=true};
  struct lya_usb_voltage vote={.held=1};
  direct=(struct lya_kms_direct){.smmu=(unsigned char *)smmu,
   .mif=(unsigned char *)mif,.ldi_voltage=&vote,.bus_drain=true};
  regs[0x24/4]=1;
  lya=(struct lya_boot_display){.direct=&direct,.diag_hold=&hold,.frame=0x36500000,
   .dss_irq=&direct,.refresh=(unsigned char *)regs,.rdma=(unsigned char *)regs};
  n=logs=refreshes=retired=drains=aborted=drained_retired=0;
  int ret=lya_kms_direct_update(&lya,&state,NULL,NULL);
  assert(ret==(fail==29?0:fail==30?-ETIMEDOUT:-EIO));
  assert(refreshes==(fail==31?3:4) && lya.faulted==(fail!=29));
  assert(retired==(fail==29) && drained_retired==(fail==29) && drains==(fail==29));
 }
 for(int blanking=0;blanking<3;blanking++) {
  u32 regs[64]={0},smmu[64]={0};struct lya_diag_hold hold={.recycle=true};
  struct lya_usb_voltage vote={.held=1};
  direct=(struct lya_kms_direct){.smmu=(unsigned char *)smmu,.mif=(unsigned char *)mif,
   .ldi_voltage=&vote,.bus_drain=true,.porch_window=true,.started=true,.completed_drains=7,
   .porch_token={.end_seq=4,.active_seq=8,.drain_seq=7,.time_ns=20000000,.address=0x36500000}};
  regs[0x24/4]=1;regs[0x54/4]=blanking==0?0x40:blanking==1?4:2;regs[0x60/4]=0x36500000;
  lya=(struct lya_boot_display){.direct=&direct,.diag_hold=&hold,.frame=0x36500000,.dss_irq=&direct,
   .refresh=(unsigned char *)regs,.rdma=(unsigned char *)regs,.frame_end_seq=4,.active_start_seq=8,.frame_end_ns=20000000};
  fake_now=20100000;fail=0;n=logs=refreshes=retired=drains=aborted=drained_retired=active_checks=0;
  assert(!lya_kms_direct_update(&lya,&state,NULL,NULL));
  assert(refreshes==2 && retired==1 && drained_retired==1 && drains==1);
  assert(!lya.ldi_window.stopped && !lya.ldi_window.armed && !direct.clock_irq_gated);
  assert(direct.completed_drains==8 && direct.porch_token.end_seq==5);
 }

 /* Hold only after a successful real drain, and never restart LDI here. */
 for(int scenario=0;scenario<3;scenario++) {
  u32 regs[64]={0};struct lya_usb_voltage vote={.held=1};
  direct=(struct lya_kms_direct){.ldi_voltage=&vote};
  lya=(struct lya_boot_display){.direct=&direct,.dss_irq=&direct,.frame=0x36500000,
   .refresh=(unsigned char *)regs,.rdma=(unsigned char *)regs};
  fail=scenario==1?28:scenario==2?25:0;
  regs[0x24/4]=1;n=drains=aborted=retired=drained_retired=refreshes=0;
  int ret=lya_kms_direct_drain(&lya,true);
  assert(ret==(scenario==0?0:scenario==1?-ETIMEDOUT:-EIO));
  assert(direct.stopped_owned==(scenario==0));
  assert(!retired && !drained_retired && !refreshes);
  if(!ret)assert(!(regs[0x24/4]&1) && lya.ldi_window.stopped &&
   direct.stopped_address==0x36500000 && direct.stopped_drains==1);
 }
 /* A retained disabled window is consumed once, then the new frame still
  * completes/drains before retirement. A black park opts out of retaining it. */
 for(int scenario=0;scenario<13;scenario++) {
  u32 regs[64]={0},smmu[64]={0};struct lya_diag_hold hold={.recycle=true};
  struct lya_usb_voltage vote={.held=1};
  direct=(struct lya_kms_direct){.smmu=(unsigned char *)smmu,.mif=(unsigned char *)mif,
   .ldi_voltage=&vote,.bus_drain=true,.started=true,.completed_drains=7,
   .stopped_handoff=true,.stopped_owned=true,.stopped_address=0x36500000,.stopped_drains=7};
  regs[0x60/4]=0x36500000;
  lya=(struct lya_boot_display){.direct=&direct,.diag_hold=&hold,.frame=0x36500000,.dss_irq=&direct,
   .refresh=(unsigned char *)regs,.rdma=(unsigned char *)regs,.ldi_window={.stopped=true}};
  if(scenario==1)regs[0x60/4]++;
  if(scenario==2)regs[0x24/4]=1;
  if(scenario==3)direct.stopped_drains++;
  if(scenario==4)lya.ldi_window.armed=true;
  if(scenario==5)lya.ldi_window.stopped=false;
  if(scenario==6)direct.pipeline_flush=true;
  if(scenario==7)direct.started=false;
  if(scenario==8)lya.faulted=true;
  if(scenario==9)direct.stopped_handoff=false;
  if(scenario==10)direct.stopped_address++;
  fail=scenario==11?2:0;fast_trial=1;
  n=logs=refreshes=retired=drains=aborted=drained_retired=active_checks=0;
  mutex_lock(&direct.commit_lock);
  int ret=lya_kms_direct_update_locked(&lya,&state,scenario!=12,NULL,NULL);
  mutex_unlock(&direct.commit_lock);
  if(scenario>0 && scenario<12) {
   assert(ret==(scenario==11?-EBUSY:-EIO));
   assert(!retired && !drains && direct.stopped_owned);
  } else {
   assert(!ret && refreshes==2 && retired==1 && drained_retired==1 && drains==1);
   assert(direct.completed_drains==8 && !direct.clock_irq_gated);
   assert(direct.stopped_owned==(scenario==0));
   assert(lya.ldi_window.stopped==(scenario==0));
   assert(!lya.ldi_window.armed);
  }
 }
 fast_trial=0;
 {
  u32 regs[64]={0},smmu[64]={0};struct lya_diag_hold hold={.recycle=true};
  struct lya_usb_voltage vote={.held=1};
  direct=(struct lya_kms_direct){.smmu=(unsigned char *)smmu,.mif=(unsigned char *)mif,
   .ldi_voltage=&vote,.bus_drain=true,.stopped_handoff=true,.check_panel_active=check_panel_active};
  regs[0x24/4]=1;regs[0x60/4]=0x36500000;
  lya=(struct lya_boot_display){.direct=&direct,.diag_hold=&hold,.frame=0x36500000,.dss_irq=&direct,
   .refresh=(unsigned char *)regs,.rdma=(unsigned char *)regs};
  fail=0;active_error=0;n=logs=refreshes=retired=drains=aborted=drained_retired=active_checks=0;
  assert(!lya_kms_direct_update(&lya,&state,NULL,NULL));
  assert(refreshes==3 && retired==1 && drained_retired==1 && active_checks==1);
  assert(direct.stopped_owned && lya.ldi_window.stopped && !(regs[0x24/4]&1));
 }

#ifdef CONFIG_HUAWEI_LYA_DSS_COMPLETED_EVENT
 for(int event_case=0;event_case<5;event_case++) {
  u32 regs[64]={0},smmu[64]={0};struct lya_diag_hold hold={.recycle=true};
  struct lya_usb_voltage vote={.held=1};struct drm_crtc_state cs={.event=1};
  direct=(struct lya_kms_direct){.smmu=(unsigned char *)smmu,.mif=(unsigned char *)mif,
   .ldi_voltage=&vote,.bus_drain=true,.stopped_handoff=true,.latch_present=true};
  regs[0x24/4]=1;regs[0x60/4]=0x36500000;
  lya=(struct lya_boot_display){.direct=&direct,.diag_hold=&hold,.frame=0x36500000,.dss_irq=&direct,
   .refresh=(unsigned char *)regs,.rdma=(unsigned char *)regs};
  fail=event_case==1?10:event_case==2?28:event_case==3?7:0;
  event_race=event_case==4;
  trace_on=event_case==4;
  frame_logs=0;
  n=logs=refreshes=retired=drains=aborted=drained_retired=latch_events=0;
  int ret=lya_kms_direct_update(&lya,&state,NULL,&cs);
  assert(ret==((event_case==0 || event_case==4)?0:event_case==3?-EIO:-ETIMEDOUT));
  assert(latch_events==(event_case!=3) && cs.event==(event_case==3));
  assert(retired==(event_case==0 || event_case==4) && drained_retired==(event_case==0 || event_case==4));
  assert(frame_logs==(unsigned)(event_case==4));
  if(event_case==4)assert(refreshes==2);
 }
#ifdef CONFIG_HUAWEI_LYA_DSS_FLIP_DONE_TAIL
 for (int scenario=0; scenario<5; scenario++) {
  u32 regs[64]={0}, smmu[64]={0};
  struct lya_diag_hold hold={.recycle=true,.drained_retire=true};
  struct lya_usb_voltage vote={.held=1};
  struct drm_crtc_state cs={.event=1,.active=true,.modeset=scenario==1};
  struct drm_atomic_state owner={0};
  direct=(struct lya_kms_direct){.smmu=(unsigned char *)smmu,.mif=(unsigned char *)mif,
    .ldi_voltage=&vote,.bus_drain=true,.stopped_handoff=true,.latch_present=true};
  regs[0x1c/4]=0x28; regs[0x24/4]=1; regs[0x60/4]=0x36500000;
  regs[8/4]=359; regs[12/4]=3119; regs[0xd4/4]=scenario==2?0:0xf001;
  lya=(struct lya_boot_display){.direct=&direct,.diag_hold=&hold,.frame=0x36500000,
    .dss_irq=&direct,.refresh=(unsigned char *)regs,.rdma=(unsigned char *)regs};
  n=logs=refreshes=retired=drains=aborted=drained_retired=latch_events=event_race=0;
  fail=scenario==3?10:scenario==4?28:0;
  overlap_retirement=true;
  int ret=lya_kms_direct_update(&lya,&state,&owner,&cs);
  if (scenario==2) {
   assert(ret==-EIO && lya.faulted && !drains && !retired && !device_refs && cs.event);
  } else if (scenario==1) {
   assert(!ret && !direct.retire_owner && !direct.commit_lock.held && !device_refs && retired);
  } else {
   assert(!ret && !cs.event && latch_events==1 && device_refs==1);
   assert(direct.commit_lock.held && direct.retire_owner==&owner && direct.retire_plane==&state);
   assert(!retired && !drains);
   ret=lya_kms_finish_frame_locked(&lya,direct.retire_plane,direct.retire_frame,direct.retire_seq,true);
   assert((ret==0)==(scenario==0) && drained_retired==(scenario==0));
   mutex_unlock(&direct.commit_lock); drm_dev_exit(direct.retire_dev_idx);
  }
 }
#endif
#endif

#endif
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-kms-direct-') as tmp:
    p=Path(tmp);(p/'test.c').write_text(code);(p/'linux').mkdir()
    (p/'linux/types.h').write_text('#include <stdbool.h>\n#include <stdint.h>\ntypedef uint64_t u64;\n')
    for option in ([], ['-DCONFIG_HUAWEI_LYA_DSS_DEFER_PROGRAM_REFRESH'], ['-DCONFIG_HUAWEI_LYA_DSS_WAIT_TE_WINDOW'], ['-DCONFIG_HUAWEI_LYA_DSS_LDI_STOP_WINDOW'], ['-DCONFIG_HUAWEI_LYA_DSS_LDI_STOP_WINDOW','-DCONFIG_HUAWEI_LYA_DSS_DEFER_PROGRAM_REFRESH'], ['-DCONFIG_HUAWEI_LYA_DSS_LDI_STOP_WINDOW','-DCONFIG_HUAWEI_LYA_DSS_DEFER_PROGRAM_REFRESH','-DCONFIG_HUAWEI_LYA_DSS_DIAG_DATA_GATE'], ['-DCONFIG_HUAWEI_LYA_DSS_LDI_STOP_WINDOW','-DCONFIG_HUAWEI_LYA_DSS_DEFER_PROGRAM_REFRESH','-DCONFIG_HUAWEI_LYA_DSS_OVL_FLUSH'], ['-DCONFIG_HUAWEI_LYA_DSS_LDI_STOP_WINDOW','-DCONFIG_HUAWEI_LYA_DSS_DEFER_PROGRAM_REFRESH','-DCONFIG_HUAWEI_LYA_DSS_LDI_CLOCK_DIAG'], ['-DCONFIG_HUAWEI_LYA_DSS_LDI_STOP_WINDOW','-DCONFIG_HUAWEI_LYA_DSS_DEFER_PROGRAM_REFRESH','-DCONFIG_HUAWEI_LYA_DSS_LDI_CLOCK_DIAG','-DCONFIG_HUAWEI_LYA_DSS_COMPLETED_EVENT','-DCONFIG_HUAWEI_LYA_DSS_FLIP_DONE_TAIL']):
        subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror',*option,'-I',str(p),
                        '-I',str(root/'device/huawei/lya/ack/display'),str(p/'test.c'),'-o',str(p/'test')],check=True)
        subprocess.run([str(p/'test')],check=True)
print('DSS direct KMS: refresh, active-start, IRQ gate, retention and failures passed')
