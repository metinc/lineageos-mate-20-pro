// SPDX-License-Identifier: GPL-2.0-only
/* Experimental DMA read-fence used by the diagnostic DSS retention path. */
#include <linux/dma-fence.h>
#include <linux/err.h>
#include <linux/errno.h>
#include <linux/module.h>
#include <linux/slab.h>
#include "lya-dss-fence.h"
#include "lya-dss-irq.h"

struct lya_dss_fence {
 struct dma_fence base;
 spinlock_t lock;
};
static const char *lya_fence_driver(struct dma_fence *f) { return "lya-dss"; }
static const char *lya_fence_timeline(struct dma_fence *f) { return "lya-scanout"; }
static void lya_fence_release(struct dma_fence *f)
{
 kfree(container_of(f, struct lya_dss_fence, base));
}
static const struct dma_fence_ops lya_fence_ops = {
 .get_driver_name = lya_fence_driver,
 .get_timeline_name = lya_fence_timeline,
 .release = lya_fence_release,
};
static int lya_dss_fence_notify(struct notifier_block *nb, unsigned long events, void *data)
{
 struct lya_dss_fence_bridge *bridge = container_of(nb, struct lya_dss_fence_bridge, notifier);
 const struct lya_dss_irq_event *event = data;
 if (!bridge->tracker || !event || events != event->events)
  return NOTIFY_DONE;
 lya_dss_fence_irq(bridge->tracker, event->events, event->timestamp_ns);
 return NOTIFY_OK;
}
void lya_dss_fence_bridge_init(struct lya_dss_fence_bridge *bridge,
                               struct lya_dss_fence_tracker *tracker)
{
 bridge->tracker = tracker;
 bridge->notifier.notifier_call = lya_dss_fence_notify;
 bridge->notifier.next = NULL;
 bridge->notifier.priority = 0;
}
EXPORT_SYMBOL_GPL(lya_dss_fence_bridge_init);
void lya_dss_fence_tracker_init(struct lya_dss_fence_tracker *t)
{
 spin_lock_init(&t->lock);
 t->pending = NULL;
 t->context = dma_fence_context_alloc(1);
 t->next_seq = 0;
 t->arm_ns = 0;
 t->submitting = false;
 t->armed = false;
 t->saw_active_start = false;
}
EXPORT_SYMBOL_GPL(lya_dss_fence_tracker_init);
struct dma_fence *lya_dss_fence_begin(struct lya_dss_fence_tracker *t)
{
 struct lya_dss_fence *f;
 unsigned long flags;
 if (!t) return ERR_PTR(-EINVAL);
 f = kzalloc(sizeof(*f), GFP_KERNEL);
 if (!f) return ERR_PTR(-ENOMEM);
 spin_lock_init(&f->lock);
 spin_lock_irqsave(&t->lock, flags);
 if (t->pending) {
  spin_unlock_irqrestore(&t->lock, flags);
  kfree(f);
  return ERR_PTR(-EBUSY);
 }
 dma_fence_init64(&f->base, &lya_fence_ops, &f->lock, t->context, ++t->next_seq);
 t->pending = &f->base;
 t->submitting = false;
 t->armed = false;
 t->saw_active_start = false;
 t->arm_ns = 0;
 dma_fence_get(&f->base); /* caller reference; tracker retains initial reference */
 spin_unlock_irqrestore(&t->lock, flags);
 return &f->base;
}
EXPORT_SYMBOL_GPL(lya_dss_fence_begin);
int lya_dss_fence_submit_begin(struct lya_dss_fence_tracker *t, struct dma_fence *f)
{
 unsigned long flags;
 int ret = 0;
 if (!t || !f) return -EINVAL;
 spin_lock_irqsave(&t->lock, flags);
 if (t->pending != f || t->armed || t->submitting) ret = -EINVAL;
 else t->submitting = true;
 spin_unlock_irqrestore(&t->lock, flags);
 return ret;
}
EXPORT_SYMBOL_GPL(lya_dss_fence_submit_begin);
/* Only call when the direct-present routine made no hardware writes. */
int lya_dss_fence_submit_cancel(struct lya_dss_fence_tracker *t, struct dma_fence *f)
{
 unsigned long flags;
 int ret = 0;
 if (!t || !f) return -EINVAL;
 spin_lock_irqsave(&t->lock, flags);
 if (t->pending != f || t->armed || !t->submitting) ret = -EINVAL;
 else t->submitting = false;
 spin_unlock_irqrestore(&t->lock, flags);
 return ret;
}
EXPORT_SYMBOL_GPL(lya_dss_fence_submit_cancel);
int lya_dss_fence_arm(struct lya_dss_fence_tracker *t, struct dma_fence *f, u64 timestamp_ns)
{
 unsigned long flags;
 int ret = 0;
 if (!t || !f || !timestamp_ns) return -EINVAL;
 spin_lock_irqsave(&t->lock, flags);
 if (t->pending != f || t->armed || !t->submitting) ret = -EINVAL;
 else { t->arm_ns = timestamp_ns; t->armed = true; t->submitting = false; }
 spin_unlock_irqrestore(&t->lock, flags);
 return ret;
}
EXPORT_SYMBOL_GPL(lya_dss_fence_arm);
/* Only call if no register programming or DMA submission occurred. */
int lya_dss_fence_abort_unsubmitted(struct lya_dss_fence_tracker *t, struct dma_fence *f)
{
 unsigned long flags;
 if (!t || !f) return -EINVAL;
 spin_lock_irqsave(&t->lock, flags);
 if (t->pending != f || t->armed || t->submitting) {
  spin_unlock_irqrestore(&t->lock, flags);
  return -EINVAL;
 }
 t->pending = NULL;
 spin_unlock_irqrestore(&t->lock, flags);
 dma_fence_set_error(f, -ECANCELED);
 dma_fence_signal(f);
 dma_fence_put(f); /* tracker reference */
 return 0;
}
EXPORT_SYMBOL_GPL(lya_dss_fence_abort_unsubmitted);
int lya_dss_fence_retire_replaced(struct lya_dss_fence_tracker *t, struct dma_fence *f)
{
 unsigned long flags;
 if (!t || !f) return -EINVAL;
 spin_lock_irqsave(&t->lock, flags);
 /* The KMS retention path does not arm the separate one-shot IRQ bridge. */
 if (t->pending != f || t->armed || t->submitting) {
  spin_unlock_irqrestore(&t->lock, flags);
  return -EINVAL;
 }
 t->pending = NULL;
 spin_unlock_irqrestore(&t->lock, flags);
 dma_fence_signal(f);
 dma_fence_put(f); /* tracker reference */
 return 0;
}
EXPORT_SYMBOL_GPL(lya_dss_fence_retire_replaced);
void lya_dss_fence_irq(struct lya_dss_fence_tracker *t, u32 events, u64 timestamp_ns)
{
 struct dma_fence *done = NULL;
 unsigned long flags;
 if (!t) return;
 spin_lock_irqsave(&t->lock, flags);
 if (t->pending && t->armed && timestamp_ns > t->arm_ns) {
  /* Coalesced start/end as the first observed event is ambiguous. */
  if (t->saw_active_start && (events & LYA_DSS_IRQ_FRAME_END)) {
   done = t->pending;
   t->pending = NULL;
   t->armed = false;
  } else if (events & LYA_DSS_IRQ_ACTIVE_START) {
   t->saw_active_start = true;
  }
 }
 spin_unlock_irqrestore(&t->lock, flags);
 if (done) { dma_fence_signal(done); dma_fence_put(done); }
}
EXPORT_SYMBOL_GPL(lya_dss_fence_irq);
bool lya_dss_fence_is_idle(struct lya_dss_fence_tracker *t)
{
 unsigned long flags;
 bool idle;
 if (!t) return false;
 spin_lock_irqsave(&t->lock, flags);
 idle = !t->pending;
 spin_unlock_irqrestore(&t->lock, flags);
 return idle;
}
EXPORT_SYMBOL_GPL(lya_dss_fence_is_idle);
MODULE_LICENSE("GPL");
