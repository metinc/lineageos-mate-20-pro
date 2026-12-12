/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_DSS_FENCE_H
#define LYA_DSS_FENCE_H
#include <linux/dma-fence.h>
#include <linux/notifier.h>
#include <linux/spinlock.h>
#include <linux/types.h>

/* Exactly one in-flight presentation. The IRQ must be quiesced before the
 * tracker is destroyed; externally held fences own their lock and can outlive
 * the tracker. This is unconnected experimental code, not a hardware claim.
 */
struct lya_dss_fence_tracker {
 spinlock_t lock;
 struct dma_fence *pending;
 u64 context, next_seq, arm_ns;
 bool submitting, armed, saw_active_start;
};
struct lya_dss_fence_bridge {
 struct notifier_block notifier;
 struct lya_dss_fence_tracker *tracker;
};
void lya_dss_fence_bridge_init(struct lya_dss_fence_bridge *bridge,
                               struct lya_dss_fence_tracker *tracker);
void lya_dss_fence_tracker_init(struct lya_dss_fence_tracker *tracker);
struct dma_fence *lya_dss_fence_begin(struct lya_dss_fence_tracker *tracker);
int lya_dss_fence_submit_begin(struct lya_dss_fence_tracker *tracker, struct dma_fence *fence);
int lya_dss_fence_submit_cancel(struct lya_dss_fence_tracker *tracker, struct dma_fence *fence);
int lya_dss_fence_arm(struct lya_dss_fence_tracker *tracker, struct dma_fence *fence, u64 timestamp_ns);
int lya_dss_fence_abort_unsubmitted(struct lya_dss_fence_tracker *tracker, struct dma_fence *fence);
/* Caller must prove a later buffer has finished scanout before using this. */
int lya_dss_fence_retire_replaced(struct lya_dss_fence_tracker *tracker, struct dma_fence *fence);
void lya_dss_fence_irq(struct lya_dss_fence_tracker *tracker, u32 events, u64 timestamp_ns);
bool lya_dss_fence_is_idle(struct lya_dss_fence_tracker *tracker);
#endif
