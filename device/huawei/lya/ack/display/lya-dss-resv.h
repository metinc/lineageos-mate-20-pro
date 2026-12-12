/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_DSS_RESV_H
#define LYA_DSS_RESV_H
struct dma_fence;
struct dma_resv;
struct lya_dss_fence_tracker;

/* Snapshot existing implicit producer fences and publish a display READ fence
 * in the same reservation lock critical section. On success the caller owns
 * both returned references (producer may be NULL). It must also wait on any
 * explicit producer fence before submission. If submission never writes any
 * registers, cancel the read fence with lya_dss_fence_abort_unsubmitted().
 * Once the hardware may read the buffer, do not cancel the fence or unpin it
 * until a verified completion or a verified hardware shutdown.
 */
int lya_dss_resv_prepare(struct dma_resv *resv,
                         struct lya_dss_fence_tracker *tracker,
                         struct dma_fence **producer,
                         struct dma_fence **display_read);
/* Reassert an existing pending READ after checking all retained producers.
 * Returns -EAGAIN for a pending producer; no new read fence is created.
 * Caller must independently check its explicit producer and pin this read. */
int lya_dss_resv_retain(struct dma_resv *resv, struct dma_fence *display_read);
#endif
