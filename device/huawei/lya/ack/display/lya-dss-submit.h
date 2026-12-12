/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_DSS_SUBMIT_H
#define LYA_DSS_SUBMIT_H
#include <linux/types.h>
struct dma_fence;
struct lya_dss_irq;
struct lya_dss_fence_tracker;
struct lya_direct_io;
struct lya_direct_frame;
/* Caller must own/quiesce the old display, have waited the producer fence,
 * pinned the buffer, and registered the IRQ bridge. It must attach this fence
 * to the buffer's reservation and export it to explicit-sync clients before
 * submitting. A post-programming error is NOT permission to release buffers.
 */
int lya_dss_submit_frame(struct lya_dss_irq *irq, struct lya_dss_fence_tracker *tracker,
                         struct dma_fence *fence, const struct lya_direct_io *io,
                         const struct lya_direct_frame *frame, bool *programmed);
#endif
