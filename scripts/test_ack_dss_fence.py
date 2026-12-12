#!/usr/bin/env python3
"""Run actual experimental DMA-fence tracker against modeled kernel primitives."""
from pathlib import Path
import subprocess,tempfile
root=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix='lya-fence-') as tmp:
 p=Path(tmp);(p/'linux').mkdir()
 (p/'linux/types.h').write_text('#include <stdbool.h>\n#include <stdint.h>\ntypedef uint32_t u32; typedef uint64_t u64;\n')
 (p/'linux/errno.h').write_text('#include <asm-generic/errno.h>\n')
 (p/'linux/bits.h').write_text('#define BIT(n) (1U << (n))\n')
 (p/'linux/notifier.h').write_text('struct notifier_block {int (*notifier_call)(struct notifier_block *,unsigned long,void *); struct notifier_block *next; int priority;};\n#define NOTIFY_DONE 0\n#define NOTIFY_OK 1\n')
 (p/'linux/spinlock.h').write_text('typedef int spinlock_t;\n#define spin_lock_init(p) (*(p)=0)\n#define spin_lock_irqsave(p,f) ((void)(p),(f)=0)\n#define spin_unlock_irqrestore(p,f) ((void)(p),(void)(f))\n')
 (p/'linux/module.h').write_text('#include <stddef.h>\n#define EXPORT_SYMBOL_GPL(x)\n#define MODULE_LICENSE(x)\n#define container_of(p,t,m) ((t *)((char *)(p)-offsetof(t,m)))\n')
 (p/'linux/slab.h').write_text('#include <stdlib.h>\n#define GFP_KERNEL 0\n#define kzalloc(n,f) calloc(1,n)\n#define kfree(p) free(p)\n')
 (p/'linux/err.h').write_text('#include <stdint.h>\n#define ERR_PTR(x) ((void *)(intptr_t)(x))\n#define IS_ERR(p) ((uintptr_t)(p)>=(uintptr_t)-4095)\n#define PTR_ERR(p) ((intptr_t)(p))\n')
 (p/'linux/dma-fence.h').write_text(r'''
#ifndef TEST_FENCE_H
#define TEST_FENCE_H
#include <stdbool.h>
#include <stdint.h>
#include <linux/spinlock.h>
struct dma_fence;
struct dma_fence_ops {const char *(*get_driver_name)(struct dma_fence *);const char *(*get_timeline_name)(struct dma_fence *);void (*release)(struct dma_fence *);};
struct dma_fence {const struct dma_fence_ops *ops; spinlock_t *lock; uint64_t context,seqno; int refs,error,signaled;};
static uint64_t dma_fence_context_alloc(unsigned n) {(void)n;return 99;}
static void dma_fence_init64(struct dma_fence *f,const struct dma_fence_ops *o,spinlock_t *l,uint64_t c,uint64_t s) {*f=(struct dma_fence){o,l,c,s,1,0,0};}
static struct dma_fence *dma_fence_get(struct dma_fence *f) {f->refs++;return f;}
static void dma_fence_put(struct dma_fence *f) {if (!--f->refs)f->ops->release(f);}
static void dma_fence_set_error(struct dma_fence *f,int e) {f->error=e;}
static int dma_fence_signal(struct dma_fence *f) {f->signaled=1;return 0;}
#endif
''')
 code=r'''
#include <assert.h>
#include <stdio.h>
#include "lya-dss-fence.c"
int main(void) {
 struct lya_dss_fence_tracker t;lya_dss_fence_tracker_init(&t);assert(lya_dss_fence_is_idle(&t));
 struct lya_dss_fence_bridge bridge; lya_dss_fence_bridge_init(&bridge,&t);
 struct dma_fence *a=lya_dss_fence_begin(&t);assert(!IS_ERR(a)&&!lya_dss_fence_is_idle(&t));
 assert(PTR_ERR(lya_dss_fence_begin(&t))==-EBUSY);
 lya_dss_fence_irq(&t,LYA_DSS_IRQ_ACTIVE_START|LYA_DSS_IRQ_FRAME_END,200);assert(!a->signaled);
 assert(lya_dss_fence_arm(&t,a,100)==-EINVAL);
 assert(lya_dss_fence_submit_begin(&t,a)==0);
 assert(lya_dss_fence_submit_begin(&t,a)==-EINVAL);
 assert(lya_dss_fence_abort_unsubmitted(&t,a)==-EINVAL);
 assert(lya_dss_fence_arm(&t,a,100)==0);assert(lya_dss_fence_arm(&t,a,101)==-EINVAL);
 assert(lya_dss_fence_abort_unsubmitted(&t,a)==-EINVAL);
 lya_dss_fence_irq(&t,LYA_DSS_IRQ_ACTIVE_START,100);assert(!a->signaled);
 lya_dss_fence_irq(&t,LYA_DSS_IRQ_FRAME_END,101);assert(!a->signaled);
 struct lya_dss_irq_event event={.events=LYA_DSS_IRQ_ACTIVE_START|LYA_DSS_IRQ_FRAME_END,.timestamp_ns=102};
 assert(bridge.notifier.notifier_call(&bridge.notifier,0,&event)==NOTIFY_DONE && !a->signaled);
 assert(bridge.notifier.notifier_call(&bridge.notifier,event.events,&event)==NOTIFY_OK && !a->signaled);
 lya_dss_fence_irq(&t,LYA_DSS_IRQ_TE,103);assert(!a->signaled);
 event.events=LYA_DSS_IRQ_FRAME_END;event.timestamp_ns=104;
 assert(bridge.notifier.notifier_call(&bridge.notifier,event.events,&event)==NOTIFY_OK);
 assert(a->signaled && !a->error && lya_dss_fence_is_idle(&t));
 assert(a->refs==1);struct dma_fence *b=lya_dss_fence_begin(&t);assert(!IS_ERR(b) && b->seqno>a->seqno);
 assert(lya_dss_fence_submit_begin(&t,b)==0);
 assert(lya_dss_fence_abort_unsubmitted(&t,b)==-EINVAL);
 assert(lya_dss_fence_submit_cancel(&t,b)==0);
 assert(lya_dss_fence_abort_unsubmitted(&t,b)==0 && b->signaled && b->error==-ECANCELED);
 assert(lya_dss_fence_is_idle(&t));
 struct dma_fence *c=lya_dss_fence_begin(&t);assert(!IS_ERR(c));
 assert(lya_dss_fence_retire_replaced(&t,a)==-EINVAL && !c->signaled);
 assert(!lya_dss_fence_submit_begin(&t,c));
 assert(lya_dss_fence_retire_replaced(&t,c)==-EINVAL && !c->signaled);
 assert(!lya_dss_fence_submit_cancel(&t,c));
 assert(!lya_dss_fence_retire_replaced(&t,c) && c->signaled && !c->error);
 assert(lya_dss_fence_is_idle(&t));dma_fence_put(a);dma_fence_put(b);dma_fence_put(c);
 puts("DSS fence: stale/coalesced IRQ rejection, one in flight, completion and lifetime passed");
}
'''
 (p/'test.c').write_text(code)
 subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-Wno-unused-parameter','-I'+str(p),'-I'+str(root/'device/huawei/lya/ack/display'),str(p/'test.c'),'-o',str(p/'test')],check=True)
 subprocess.run([str(p/'test')],check=True)
