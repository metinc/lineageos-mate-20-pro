#!/usr/bin/env python3
"""Exercise the diagnostic KMS hold callbacks with modeled fence primitives."""
from pathlib import Path
import subprocess
import tempfile

root=Path(__file__).resolve().parents[1]
src=(root/'device/huawei/lya/ack/display/lya-dss-hold.inc').read_text()
src=src.replace('#include "lya-dss-retain.inc"', r'''
static int lya_retain_prepare(struct drm_plane *p,struct drm_plane_state *s) {(void)p;(void)s;assert(0);return -EINVAL;}
static bool lya_retain_mark(struct lya_boot_display *l,struct drm_plane_state *s) {(void)l;(void)s;assert(0);return false;}
static int lya_retain_retire(struct lya_boot_display *l,struct drm_plane_state *s) {(void)l;(void)s;assert(0);return -EINVAL;}
static void lya_retain_cleanup(struct drm_plane *p,struct drm_plane_state *s) {(void)p;(void)s;assert(0);}
''')
end=src.index('\nstatic int lya_diag_hold_prepare(')
code=r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <errno.h>
#include <stdlib.h>
#include <stdint.h>
typedef uint64_t u64;
#define ARRAY_SIZE(x) (sizeof(x)/sizeof((x)[0]))
#define WRITE_ONCE(x, value) ((x) = (value))
#define current get_current()
struct mutex {int locked;};
static void mutex_lock(struct mutex *m) {assert(!m->locked);m->locked=1;}
static void mutex_unlock(struct mutex *m) {assert(m->locked);m->locked=0;}
struct dma_fence {int refs,signaled,container;struct dma_fence *child;};
struct dma_fence_unwrap {struct dma_fence *chain;};
#define dma_fence_unwrap_for_each(child, cursor, head) \
 for ((cursor)->chain=NULL,(child)=(head)->child?(head)->child:(head);(child);(child)=NULL)
struct lya_dss_fence_tracker {int pending;};
struct drm_gem_object {int refs;void *resv;};
struct drm_framebuffer {struct drm_gem_object *obj;};
struct drm_plane_state {struct drm_framebuffer *fb;struct dma_fence *fence;};
struct drm_device {};
struct drm_plane {struct drm_device *dev;};
struct lya_diag_hold;
struct lya_boot_display {struct lya_diag_hold *diag_hold;bool faulted;};
static struct lya_boot_display lya;
static bool hold_locked(void);
static void (*during_resv)(void);
static int aborts,gen,fail_merge,generic_prepares,merges;static bool provide_producer,fail_resv,fail_abort;
static struct dma_fence reads[64],producers[64],explicit_fence;
static struct dma_fence merged_fence,failed_child;
static struct lya_boot_display *to_lya(struct drm_device *d) {(void)d;return &lya;}
static int drm_gem_plane_helper_prepare_fb(struct drm_plane *p,struct drm_plane_state *s) {(void)p;(void)s;generic_prepares++;return 0;}
static struct drm_gem_object *drm_gem_fb_get_obj(struct drm_framebuffer *f,int i) {(void)i;return f->obj;}
static void drm_gem_object_get(struct drm_gem_object *o) {o->refs++;}
static void drm_gem_object_put(struct drm_gem_object *o) {o->refs--;}
static struct dma_fence *dma_fence_get(struct dma_fence *f) {if(f)f->refs++;return f;}
static int dma_fence_get_status(struct dma_fence *f) {return f->signaled;}
static void dma_fence_put(struct dma_fence *f) {if(f){assert(f->refs>0);f->refs--;}}
static struct dma_fence *dma_fence_unwrap_merge(struct dma_fence *a,struct dma_fence *b) {
 assert(a && b);merges++;if(fail_merge)return NULL;
 merged_fence.refs=1;return &merged_fence;
}
static void lya_dss_fence_tracker_init(struct lya_dss_fence_tracker *t) {t->pending=0;}
static int lya_dss_resv_prepare(void *r,struct lya_dss_fence_tracker *t,struct dma_fence **p,struct dma_fence **f) {
 assert(!hold_locked());
 if(during_resv) { void (*hook)(void)=during_resv; during_resv=NULL; hook(); }
 if(fail_resv)return -EINTR;
 assert(r && !t->pending && gen<64);t->pending=1;reads[gen].refs=2;
 *f=&reads[gen];*p=provide_producer?&producers[gen]:NULL;if(*p){(*p)->refs=1;(*p)->signaled=1;}gen++;return 0;
}
static int lya_dss_fence_abort_unsubmitted(struct lya_dss_fence_tracker *t,struct dma_fence *f) {
 if(fail_abort)return -EINVAL;
 assert(t->pending && !f->signaled);t->pending=0;f->signaled=1;f->refs--;aborts++;return 0;
}
static int lya_dss_fence_retire_replaced(struct lya_dss_fence_tracker *t,struct dma_fence *f) {
 assert(t->pending && !f->signaled);t->pending=0;f->signaled=1;f->refs--;return 0;
}
''' + src[:end] + r'''
static bool hold_locked(void) { return lya.diag_hold && lya.diag_hold->lock.locked; }
static struct drm_plane *concurrent_plane;
static struct drm_plane_state *concurrent_state, *preparing_state;
static void check_reserved_slot(void) {
 assert(lya_diag_prepare_fb(concurrent_plane,concurrent_state)==-EBUSY);
 assert(!lya_diag_hold_mark(&lya,preparing_state));
}
int main(void) {
 struct drm_device d;struct drm_plane p={&d};struct lya_diag_hold hold={0};
 int reservations[6]={0};struct drm_gem_object a={1,&reservations[0]},b={1,&reservations[1]},c={1,&reservations[2]};
 struct drm_gem_object alias={1,&reservations[0]};
 struct drm_framebuffer fa={&a},fb={&b},fc={&c},falias={&alias};
 struct drm_plane_state sa={.fb=&fa},sb={.fb=&fb},sc={.fb=&fc},salias={.fb=&falias};
 assert(!lya_diag_prepare_fb(&p,&sa) && generic_prepares==1);
 lya.diag_hold=&hold;provide_producer=true;explicit_fence.refs=1;sa.fence=&explicit_fence;
 concurrent_plane=&p;concurrent_state=&salias;preparing_state=&sa;during_resv=check_reserved_slot;
 producers[0].container=1;explicit_fence.container=1;
 assert(!lya_diag_prepare_fb(&p,&sa) && a.refs==2 && sa.fence==&merged_fence && merges==1);
 assert(explicit_fence.refs==1 && producers[0].refs==1);
 assert(lya_diag_prepare_fb(&p,&salias)==-EBUSY && alias.refs==1 && gen==1);
 /* The merge can discard signaled fences: original explicit and implicit
  * statuses must still be checked before the first hardware write. */
 assert(!lya_diag_hold_mark(&lya,&sa));
 explicit_fence.signaled=-EIO;assert(!lya_diag_hold_mark(&lya,&sa));
 explicit_fence.signaled=1;failed_child.signaled=-EIO;explicit_fence.child=&failed_child;
 assert(!lya_diag_hold_mark(&lya,&sa));explicit_fence.child=NULL;
 producers[0].signaled=-EIO;
 assert(!lya_diag_hold_mark(&lya,&sa));
 producers[0].signaled=1;assert(lya_diag_hold_mark(&lya,&sa));lya_diag_cleanup_fb(&p,&sa);
 assert(a.refs==2 && !reads[0].signaled && hold.slots[0].state==NULL);
 assert(lya_diag_prepare_fb(&p,&sa)==-EBUSY);
 assert(lya_diag_prepare_fb(&p,&salias)==-EBUSY && alias.refs==1 && gen==1);
 assert(!lya_diag_prepare_fb(&p,&sb) && b.refs==2);
 lya_diag_cleanup_fb(&p,&sb);assert(b.refs==1 && reads[1].signaled && aborts==1);
 fail_merge=1;explicit_fence.refs=1;sc.fence=&explicit_fence;
 assert(lya_diag_prepare_fb(&p,&sc)==-ENOMEM && c.refs==1 && reads[2].signaled && aborts==2);
 assert(sc.fence==&explicit_fence && explicit_fence.refs==1 && producers[2].refs==0);
 fail_merge=0;sc.fence=NULL;assert(!lya_diag_prepare_fb(&p,&sc) && c.refs==2);
 assert(lya_diag_hold_mark(&lya,&sc));lya_diag_cleanup_fb(&p,&sc);
#ifdef CONFIG_HUAWEI_LYA_DSS_DELAYED_RETIRE
 assert(!reads[3].signaled && !lya_diag_prepare_fb(&p,&sb));
 lya_diag_cleanup_fb(&p,&sb);assert(reads[4].signaled);
 int base=gen;
 struct lya_diag_hold delayed={.recycle=true};lya.diag_hold=&delayed;provide_producer=false;
 struct drm_gem_object x={1,&reservations[3]},y={1,&reservations[4]},z={1,&reservations[5]};
 struct drm_gem_object xalias={1,&reservations[3]};struct drm_framebuffer fxalias={&xalias};
 struct drm_plane_state sxalias={.fb=&fxalias};
 struct drm_framebuffer fx={&x},fy={&y},fz={&z};
 struct drm_plane_state sx={.fb=&fx},sy={.fb=&fy},sz={.fb=&fz},sx2={.fb=&fx};
 assert(!lya_diag_prepare_fb(&p,&sx) && !lya_diag_prepare_fb(&p,&sy) && !lya_diag_prepare_fb(&p,&sz));
 assert(lya_diag_hold_mark(&lya,&sx) && !lya_diag_retire_replaced(&lya,&sx));
 lya_diag_cleanup_fb(&p,&sx);
 assert(lya_diag_prepare_fb(&p,&sxalias)==-EBUSY && xalias.refs==1);
 assert(!reads[base].signaled && !reads[base+1].signaled && !reads[base+2].signaled);
 assert(lya_diag_hold_mark(&lya,&sy) && !lya_diag_retire_replaced(&lya,&sy));
 lya_diag_cleanup_fb(&p,&sy);
 assert(!reads[base].signaled && !reads[base+1].signaled && !reads[base+2].signaled);
 assert(lya_diag_hold_mark(&lya,&sz) && !lya_diag_retire_replaced(&lya,&sz));
 lya_diag_cleanup_fb(&p,&sz);
 assert(reads[base].signaled && !reads[base+1].signaled && !reads[base+2].signaled && x.refs==1);
 assert(!lya_diag_prepare_fb(&p,&sxalias));
 lya_diag_cleanup_fb(&p,&sxalias);assert(xalias.refs==1);
 assert(!lya_diag_prepare_fb(&p,&sx2) && lya_diag_hold_mark(&lya,&sx2));
 assert(!lya_diag_retire_replaced(&lya,&sx2));
 assert(reads[base+1].signaled && !reads[base+2].signaled && !reads[base+4].signaled);
 assert(delayed.completed_epoch==4 && !delayed.lock.locked);
 struct drm_plane_state sy2={.fb=&fy};
 assert(!lya_diag_prepare_fb(&p,&sy2) && lya_diag_hold_mark(&lya,&sy2));
 delayed.completed_epoch=~(u64)0;
 assert(lya_diag_retire_replaced(&lya,&sy2)==-EINVAL);
 assert(!reads[base+2].signaled && !reads[base+4].signaled && !reads[base+5].signaled);
#else
 assert(!reads[3].signaled && lya_diag_prepare_fb(&p,&sb)==-ENOSPC);
 struct lya_diag_hold recycle={.recycle=true};lya.diag_hold=&recycle;provide_producer=false;
 struct drm_gem_object x={1,&reservations[3]},y={1,&reservations[4]};
 struct drm_framebuffer fx={&x},fy={&y};
 struct drm_plane_state sx={.fb=&fx},sy={.fb=&fy},sx2={.fb=&fx};
 assert(!lya_diag_prepare_fb(&p,&sx));assert(lya_diag_hold_mark(&lya,&sx));
 lya_diag_cleanup_fb(&p,&sx);assert(x.refs==2 && !reads[4].signaled);
 assert(!lya_diag_prepare_fb(&p,&sy));assert(lya_diag_hold_mark(&lya,&sy));
 assert(!lya_diag_retire_replaced(&lya,&sy));
 assert(x.refs==1 && reads[4].signaled && y.refs==2 && !reads[5].signaled);
 lya_diag_cleanup_fb(&p,&sy);
 assert(!lya_diag_prepare_fb(&p,&sx2));assert(lya_diag_hold_mark(&lya,&sx2));
 assert(!lya_diag_retire_replaced(&lya,&sx2));
 assert(y.refs==1 && reads[5].signaled && x.refs==2 && !reads[6].signaled);
 assert(!hold.lock.locked);
#endif
#ifdef CONFIG_HUAWEI_LYA_DSS_FOUR_SLOTS
 /* Capacity must increase without permitting aliasing or early retirement. */
 struct lya_diag_hold four={.recycle=true};lya.diag_hold=&four;provide_producer=false;
 int storage[5]={0};struct drm_gem_object objects[5];struct drm_framebuffer fb4[5];struct drm_plane_state states[5];
 int four_base=gen;
 for (int i=0;i<5;i++) {objects[i]=(struct drm_gem_object){1,&storage[i]};fb4[i]=(struct drm_framebuffer){&objects[i]};states[i]=(struct drm_plane_state){.fb=&fb4[i]};}
 for (int i=0;i<4;i++) assert(!lya_diag_prepare_fb(&p,&states[i]));
 assert(lya_diag_prepare_fb(&p,&states[4])==-ENOSPC);
 for (int i=0;i<4;i++) {
  assert(lya_diag_hold_mark(&lya,&states[i]));
  assert(!lya_diag_retire_replaced(&lya,&states[i]));
  for (int j=0;j<4;j++) assert(!!reads[four_base+j].signaled == (j+2<=i));
  lya_diag_cleanup_fb(&p,&states[i]);
 }
#endif
 /* A failed producer is never programmed; cleanup drops both retained input
  * references and aborts only the unsubmitted display-read fence. */
 struct lya_diag_hold blocked={.recycle=true};lya.diag_hold=&blocked;provide_producer=true;
 int storage_failed=0;struct drm_gem_object obj_failed={1,&storage_failed};
 struct drm_framebuffer fb_failed={&obj_failed};
 struct dma_fence bad_producer={.refs=1,.signaled=-EIO};
 struct drm_plane_state failed={.fb=&fb_failed,.fence=&bad_producer};
 int bad_index=gen;
 assert(!lya_diag_prepare_fb(&p,&failed));
 assert(bad_producer.refs==1 && producers[bad_index].refs==1);
 assert(!lya_diag_hold_mark(&lya,&failed) && !reads[bad_index].signaled);
 lya_diag_cleanup_fb(&p,&failed);
 assert(reads[bad_index].signaled && obj_failed.refs==1);
 assert(!bad_producer.refs && !producers[bad_index].refs);
 /* An interrupted reservation acquisition must free its reserved slot and
  * object reference so a subsequent retry can use the same storage. */
 struct lya_diag_hold interrupted={0};lya.diag_hold=&interrupted;provide_producer=false;
 int interrupted_storage=0;struct drm_gem_object interrupted_obj={1,&interrupted_storage};
 struct drm_framebuffer interrupted_fb={&interrupted_obj};
 struct drm_plane_state interrupted_state={.fb=&interrupted_fb};
 fail_resv=true;assert(lya_diag_prepare_fb(&p,&interrupted_state)==-EINTR);
 assert(interrupted_obj.refs==1 && !interrupted.slots[0].obj && !interrupted.slots[0].preparing);
 fail_resv=false;assert(!lya_diag_prepare_fb(&p,&interrupted_state));
 lya_diag_cleanup_fb(&p,&interrupted_state);assert(interrupted_obj.refs==1);
 /* An inconsistent tracker must not release the backing object or fence. */
 struct lya_diag_hold unsafe={0};lya.diag_hold=&unsafe;lya.faulted=false;
 int unsafe_storage=0;struct drm_gem_object unsafe_obj={1,&unsafe_storage};
 struct drm_framebuffer unsafe_fb={&unsafe_obj};
 struct drm_plane_state unsafe_state={.fb=&unsafe_fb};
 int unsafe_index=gen;
 assert(!lya_diag_prepare_fb(&p,&unsafe_state));
 fail_abort=true;lya_diag_cleanup_fb(&p,&unsafe_state);fail_abort=false;
 assert(lya.faulted && unsafe_obj.refs==2 && !reads[unsafe_index].signaled);
 assert(unsafe.slots[0].obj==&unsafe_obj && unsafe.slots[0].state==NULL);
 assert(unsafe.slots[0].read_fence==&reads[unsafe_index]);
 assert(lya_diag_prepare_fb(&p,&unsafe_state)==-EBUSY);
 /* A merge failure combined with an inconsistent tracker must also pin all
  * slot references rather than releasing potentially live display storage. */
 struct lya_diag_hold unsafe_merge={0};lya.diag_hold=&unsafe_merge;lya.faulted=false;
 int merge_storage=0;struct drm_gem_object merge_obj={1,&merge_storage};
 struct drm_framebuffer merge_fb={&merge_obj};
 struct dma_fence merge_input={.refs=1,.signaled=1};
 struct drm_plane_state merge_state={.fb=&merge_fb,.fence=&merge_input};
 int merge_index=gen;
 provide_producer=true;fail_merge=1;fail_abort=true;
 assert(lya_diag_prepare_fb(&p,&merge_state)==-ENOMEM);
 fail_merge=0;fail_abort=false;
 assert(lya.faulted && merge_obj.refs==2 && !reads[merge_index].signaled);
 assert(unsafe_merge.slots[0].obj==&merge_obj && unsafe_merge.slots[0].state==NULL);
 assert(unsafe_merge.slots[0].read_fence==&reads[merge_index]);
 assert(unsafe_merge.slots[0].explicit_producer==&merge_input && merge_input.refs==2);
 assert(unsafe_merge.slots[0].implicit_producer==&producers[merge_index]);
 assert(lya_diag_prepare_fb(&p,&merge_state)==-EBUSY);
 {
  struct lya_diag_hold drained={.recycle=true};
  int identity[2];
  struct drm_gem_object first={1,&identity[0]},second={1,&identity[1]};
  struct drm_framebuffer first_fb={&first},second_fb={&second};
  struct drm_plane_state first_state={.fb=&first_fb},second_state={.fb=&second_fb};
  lya.diag_hold=&drained;lya.faulted=false;
  fail_merge=0;fail_abort=false;provide_producer=false;
  int first_fence=gen;
  assert(!lya_diag_prepare_fb(&p,&first_state));
  assert(lya_diag_hold_mark(&lya,&first_state));
  assert(!lya_diag_retire_drained(&lya,&first_state));
  assert(!reads[first_fence].signaled && first.refs==2);
  lya_diag_cleanup_fb(&p,&first_state);
  assert(!lya_diag_prepare_fb(&p,&second_state));
  assert(lya_diag_hold_mark(&lya,&second_state));
  assert(!lya_diag_retire_drained(&lya,&second_state));
  assert(reads[first_fence].signaled && first.refs==1);
  assert(!reads[first_fence+1].signaled && second.refs==2);
 }
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-hold-') as tmp:
    p=Path(tmp);(p/'test.c').write_text(code)
    for option in ([], ['-DCONFIG_HUAWEI_LYA_DSS_DELAYED_RETIRE'],
                   ['-DCONFIG_HUAWEI_LYA_DSS_DELAYED_RETIRE', '-DCONFIG_HUAWEI_LYA_DSS_FOUR_SLOTS']):
        subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror',*option,str(p/'test.c'),'-o',str(p/'test')],check=True)
        subprocess.run([str(p/'test')],check=True)
print('DSS diagnostic hold: two buffers, rollback and non-release after programming passed')
