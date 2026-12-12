#!/usr/bin/env python3
"""Exercise actual shared display-read ownership, cancellation and drain races."""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / 'device/huawei/lya/ack/display/lya-dss-hold.inc').read_text()
source = source[:source.index('\nstatic int lya_diag_hold_prepare(')]
CODE = r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <errno.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
typedef uint64_t u64;
#define GFP_KERNEL 0
#define current get_current()
#define ARRAY_SIZE(x) (sizeof(x)/sizeof((x)[0]))
#define WRITE_ONCE(x,v) ((x)=(v))
static int allocations;
static bool fail_allocation, fail_abort;
static void *alloc(size_t n) {if(fail_allocation)return NULL;void *p=calloc(1,n);if(p)allocations++;return p;}
#define kzalloc(n,flags) alloc(n)
static void kfree(void *p) {if(p){allocations--;free(p);}}
struct mutex {bool locked;};
static void mutex_lock(struct mutex *m) {assert(!m->locked);m->locked=true;}
static void mutex_unlock(struct mutex *m) {assert(m->locked);m->locked=false;}
struct dma_fence {int refs,status;struct dma_fence *child;};
struct dma_fence_unwrap {struct dma_fence *chain;};
#define dma_fence_unwrap_for_each(c,it,h) \
 for ((it)->chain=NULL,(c)=(h)->child?(h)->child:(h);(c);(c)=NULL)
static struct dma_fence *dma_fence_get(struct dma_fence *f) {if(f)f->refs++;return f;}
static void dma_fence_put(struct dma_fence *f) {if(f){assert(f->refs>0);f->refs--;}}
static int dma_fence_get_status(struct dma_fence *f) {return f->status;}
static bool merge_success;
static struct dma_fence merged_fence;
static struct dma_fence *dma_fence_unwrap_merge(struct dma_fence *a,struct dma_fence *b) {
 if(!merge_success)return NULL;
 assert(a==b);merged_fence=(struct dma_fence){.refs=1,.child=a};return &merged_fence;
}
struct lya_dss_fence_tracker {bool pending;};
static void lya_dss_fence_tracker_init(struct lya_dss_fence_tracker *t) {t->pending=false;}
struct reservation {struct dma_fence *producer;};
struct drm_gem_object {int refs;struct reservation *resv;};
struct drm_framebuffer {struct drm_gem_object *obj;};
struct drm_plane_state {struct drm_framebuffer *fb;struct dma_fence *fence;};
struct drm_device {};
struct drm_plane {struct drm_device *dev;};
struct lya_diag_hold;
struct lya_boot_display {struct lya_diag_hold *diag_hold;bool faulted;};
static struct lya_boot_display lya;
static bool locked(void);
static struct lya_boot_display *to_lya(struct drm_device *d) {(void)d;return &lya;}
static struct drm_gem_object *drm_gem_fb_get_obj(struct drm_framebuffer *f,int i) {(void)i;return f->obj;}
static void drm_gem_object_get(struct drm_gem_object *o) {o->refs++;}
static void drm_gem_object_put(struct drm_gem_object *o) {assert(o->refs>1);o->refs--;}
static int drm_gem_plane_helper_prepare_fb(struct drm_plane *p,struct drm_plane_state *s) {(void)p;(void)s;return 0;}
static struct dma_fence reads[64];
static int gen,retain_error;
static void (*resv_hook)(void);
static void hook(void) {assert(!locked());if(resv_hook){void (*f)(void)=resv_hook;resv_hook=NULL;f();}}
static int lya_dss_resv_prepare(struct reservation *r,struct lya_dss_fence_tracker *t,
 struct dma_fence **producer,struct dma_fence **read) {
 hook();assert(gen<64 && !t->pending);t->pending=true;
 *read=&reads[gen++];**read=(struct dma_fence){.refs=2};
 *producer=dma_fence_get(r->producer);return 0;
}
static int lya_dss_resv_retain(struct reservation *r,struct dma_fence *read) {
 hook();assert(!read->status);
 if(retain_error)return retain_error;
 return r->producer && r->producer->status<=0 ? -EAGAIN:0;
}
static int lya_dss_fence_abort_unsubmitted(struct lya_dss_fence_tracker *t,struct dma_fence *f) {
 if(fail_abort)return -EIO;
 assert(t->pending && !f->status);t->pending=false;f->status=-ECANCELED;dma_fence_put(f);return 0;
}
static int lya_dss_fence_retire_replaced(struct lya_dss_fence_tracker *t,struct dma_fence *f) {
 assert(t->pending && !f->status);t->pending=false;f->status=1;dma_fence_put(f);return 0;
}
''' + source + r'''
static bool locked(void) {return lya.diag_hold->lock.locked;}
static struct drm_device dev;
static struct drm_plane plane={&dev};
static struct drm_plane_state *nested, *replacement;
static void reject_nested_prepare(void) {
 assert(lya_diag_prepare_fb(&plane,nested)==-EBUSY);
 assert(!lya_diag_hold_mark(&lya,nested));
}
static void present(struct drm_plane_state *state) {
 assert(!lya_diag_prepare_fb(&plane,state));
 assert(lya_diag_hold_mark(&lya,state));
 assert(!lya_diag_retire_drained(&lya,state));
 lya_diag_cleanup_fb(&plane,state);
}
static void replace_during_prepare(void) {present(replacement);}
static unsigned slots(void) {
 unsigned n=0;for(unsigned i=0;i<ARRAY_SIZE(lya.diag_hold->slots);i++)n+=!!lya.diag_hold->slots[i].obj;return n;
}
int main(void) {
 struct lya_diag_hold hold={.recycle=true,.drained_retire=true};lya.diag_hold=&hold;
 struct reservation ra={0},rb={0},rc={0};
 struct drm_gem_object a={1,&ra},alias={1,&ra},b={1,&rb},c={1,&rc};
 struct drm_framebuffer fa={&a},falias={&alias},fb={&b},fc={&c};
 struct drm_plane_state states[100]={0},sa={.fb=&fa},sb={.fb=&fb},sc={.fb=&fc},sx={.fb=&falias};
 nested=&sx;resv_hook=reject_nested_prepare;present(&sa);
 fail_allocation=true;assert(lya_diag_prepare_fb(&plane,&sx)==-ENOMEM);fail_allocation=false;
 assert(gen==1 && a.refs==2 && !reads[0].status && slots()==1 && allocations==1);
 for(unsigned i=0;i<100;i++) {
  states[i].fb=i&1?&fa:&falias;
  present(&states[i]);
  assert(gen==1 && !reads[0].status && slots()==1 && allocations==1);
 }
 /* Cancellation preserves the read exported before the repeated presents. */
 assert(!lya_diag_prepare_fb(&plane,&sx));assert(slots()==2);
 lya_diag_cleanup_fb(&plane,&sx);
 assert(slots()==1 && !reads[0].status && allocations==1);
 struct dma_fence pending={.refs=1},failed={.refs=1,.status=-EIO};
 sx.fence=&pending;assert(!lya_diag_prepare_fb(&plane,&sx));
 assert(!lya_diag_hold_mark(&lya,&sx));lya_diag_cleanup_fb(&plane,&sx);
 sx.fence=&failed;assert(!lya_diag_prepare_fb(&plane,&sx));
 assert(!lya_diag_hold_mark(&lya,&sx));lya_diag_cleanup_fb(&plane,&sx);
 sx.fence=NULL;ra.producer=&pending;
 assert(!lya_diag_prepare_fb(&plane,&sx) && !lya.faulted);
 assert(!lya_diag_hold_mark(&lya,&sx));lya_diag_cleanup_fb(&plane,&sx);
 dma_fence_put(sx.fence);sx.fence=NULL;
 ra.producer=NULL;assert(!reads[0].status && slots()==1 && allocations==1);
 int b_read=gen;present(&sb);assert(reads[0].status==1 && !reads[0].refs && a.refs==1 && alias.refs==1);
 assert(!reads[b_read].status && slots()==1 && allocations==1);
 /* Queue a new A producer before B has retired old A. It must get an
  * independent read so B can release old A and unblock that producer. */
 present(&sa);int old_a=gen-1;
 assert(!lya_diag_prepare_fb(&plane,&sb));b_read=gen-1;
 ra.producer=&pending;
 assert(!lya_diag_prepare_fb(&plane,&sx));int future_a=gen-1;
 assert(future_a!=old_a && !reads[old_a].status && !reads[future_a].status);
 assert(!lya_diag_hold_mark(&lya,&sx));
 assert(lya_diag_hold_mark(&lya,&sb));assert(!lya_diag_retire_drained(&lya,&sb));
 assert(reads[old_a].status==1 && !reads[old_a].refs && !reads[future_a].status);
 pending.status=1;
 assert(lya_diag_hold_mark(&lya,&sx));assert(!lya_diag_retire_drained(&lya,&sx));
 assert(reads[b_read].status==1 && !reads[future_a].status);
 lya_diag_cleanup_fb(&plane,&sb);lya_diag_cleanup_fb(&plane,&sx);
 dma_fence_put(sx.fence);sx.fence=NULL;ra.producer=NULL;pending.status=0;
 present(&sb);assert(reads[future_a].status==1);b_read=gen-1;
 /* Explicit + implicit references to the same pending GPU producer must
  * merge successfully without losing either original dependency. */
 present(&sa);old_a=gen-1;
 assert(!lya_diag_prepare_fb(&plane,&sb));b_read=gen-1;
 ra.producer=&pending;sx.fence=dma_fence_get(&pending);merge_success=true;
 assert(!lya_diag_prepare_fb(&plane,&sx));future_a=gen-1;
 assert(sx.fence==&merged_fence && !lya_diag_hold_mark(&lya,&sx));
 assert(lya_diag_hold_mark(&lya,&sb));assert(!lya_diag_retire_drained(&lya,&sb));
 assert(reads[old_a].status==1 && !reads[future_a].status);
 pending.status=1;merged_fence.status=1;
 assert(lya_diag_hold_mark(&lya,&sx));assert(!lya_diag_retire_drained(&lya,&sx));
 lya_diag_cleanup_fb(&plane,&sx);lya_diag_cleanup_fb(&plane,&sb);
 dma_fence_put(sx.fence);sx.fence=NULL;ra.producer=NULL;pending.status=0;merge_success=false;
 present(&sb);b_read=gen-1;
 assert(reads[future_a].status==1 && pending.refs==1 && !merged_fence.refs);
 /* Pending alias pins its shared read across a different buffer's drain. */
 present(&sa);assert(reads[b_read].status==1);int saved=gen-1;
 nested=&sx;replacement=&sb;resv_hook=replace_during_prepare;
 assert(!lya_diag_prepare_fb(&plane,&sx));
 assert(!reads[saved].status && slots()==2); /* prepared alias still owns it */
 assert(lya_diag_hold_mark(&lya,&sx));assert(!lya_diag_retire_drained(&lya,&sx));
 lya_diag_cleanup_fb(&plane,&sx);
 assert(!reads[saved].status && slots()==1);
 present(&sc);assert(reads[saved].status==1 && !reads[saved].refs);
 /* A replacement may drain while retain discovers the new pending writer.
  * Splitting must release only the temporary old membership, then publish
  * a fresh read which cancellation can discard without touching B. */
 present(&sa);saved=gen-1;ra.producer=&pending;replacement=&sb;
 resv_hook=replace_during_prepare;
 assert(!lya_diag_prepare_fb(&plane,&sx));int split_read=gen-1;
 assert(reads[saved].status==1 && !reads[saved].refs);
 assert(!reads[split_read].status && !lya_diag_hold_mark(&lya,&sx));
 lya_diag_cleanup_fb(&plane,&sx);
 assert(reads[split_read].status==-ECANCELED && !reads[split_read].refs);
 dma_fence_put(sx.fence);sx.fence=NULL;ra.producer=NULL;
 assert(!lya.faulted && slots()==1 && allocations==1);
 /* Interrupted alias prepare can retire the final read once a concurrent
  * replacement's successful drain already removed its hardware ownership. */
 present(&sa);saved=gen-1;replacement=&sb;resv_hook=replace_during_prepare;retain_error=-EINTR;
 assert(lya_diag_prepare_fb(&plane,&sx)==-EINTR);retain_error=0;
 assert(reads[saved].status==1 && !reads[saved].refs && slots()==1 && !lya.faulted);
 assert(allocations==1 && a.refs==1 && alias.refs==1);
 /* A fresh pending producer cannot be marked. Cancellation frees its read. */
 rc.producer=&pending;assert(!lya_diag_prepare_fb(&plane,&sc));
 assert(!lya_diag_hold_mark(&lya,&sc));saved=gen-1;
 lya_diag_cleanup_fb(&plane,&sc);
 assert(reads[saved].status==-ECANCELED && !reads[saved].refs && c.refs==1);
 rc.producer=NULL;dma_fence_put(sc.fence);sc.fence=NULL;
 /* Once a potentially visible write was marked, cleanup never retires it
  * without completion/drain proof, even if another buffer later completes. */
 assert(!lya_diag_prepare_fb(&plane,&sc));saved=gen-1;
 assert(lya_diag_hold_mark(&lya,&sc));lya_diag_cleanup_fb(&plane,&sc);
 present(&sa);
 assert(!reads[saved].status && c.refs==2 && slots()==2);
 assert(lya_diag_retire_replaced(&lya,&sa)==-EINVAL);
 assert(!lya.faulted && !hold.lock.locked);
 /* A failed fresh merge cancels only its unsubmitted read. */
 struct dma_fence ready_exp={.refs=1,.status=1},ready_imp={.refs=1,.status=1};
 sb.fence=&ready_exp;rb.producer=&ready_imp;saved=gen;
 assert(lya_diag_prepare_fb(&plane,&sb)==-ENOMEM);
 assert(reads[saved].status==-ECANCELED && !reads[saved].refs);
 assert(ready_exp.refs==1 && ready_imp.refs==1 && b.refs==1);
 /* If cancellation cannot be proven, retain that epoch and fault updates. */
 fail_abort=true;saved=gen;
 assert(lya_diag_prepare_fb(&plane,&sb)==-ENOMEM);
 assert(lya.faulted && !reads[saved].status && b.refs==2);
 assert(ready_exp.refs==2 && ready_imp.refs==2);
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-retain-') as td:
    source_path = Path(td) / 'test.c'
    source_path.write_text(CODE)
    binary = Path(td) / 'test'
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    '-DCONFIG_HUAWEI_LYA_DSS_DELAYED_RETIRE', '-DCONFIG_HUAWEI_LYA_DSS_FOUR_SLOTS',
                    '-I' + str(ROOT / 'device/huawei/lya/ack/display'), str(source_path), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print('ACK_DSS_RETAIN_HOST_PASS')
