// SPDX-License-Identifier: GPL-2.0-only
/* Experimental implicit synchronization for a single scanout buffer. */
#include <linux/dma-fence.h>
#include <linux/dma-fence-unwrap.h>
#include <linux/dma-resv.h>
#include <linux/err.h>
#include <linux/errno.h>
#include <linux/module.h>
#include "lya-dss-fence.h"
#include "lya-dss-resv.h"

static int lya_resv_fence_error(struct dma_fence *fence)
{
 struct dma_fence_unwrap iter;
 struct dma_fence *child;
 int status = dma_fence_get_status(fence);

 if (status < 0)
  return status;
 dma_fence_unwrap_for_each(child, &iter, fence) {
  status = dma_fence_get_status(child);
  if (status < 0) {
   dma_fence_put(iter.chain);
   return status;
  }
 }
 return 0;
}

int lya_dss_resv_prepare(struct dma_resv *resv,
                         struct lya_dss_fence_tracker *tracker,
                         struct dma_fence **producer,
                         struct dma_fence **display_read)
{
 struct dma_fence *read_fence, *write_fence = NULL;
 struct dma_fence *existing;
 struct dma_resv_iter cursor;
 int ret;

 if (!producer || !display_read || producer == display_read)
  return -EINVAL;
 *producer = NULL;
 *display_read = NULL;
 if (!resv || !tracker)
  return -EINVAL;
 read_fence = lya_dss_fence_begin(tracker);
 if (IS_ERR(read_fence))
  return PTR_ERR(read_fence);
 ret = dma_resv_lock_interruptible(resv, NULL);
 if (ret)
  goto abort;
 /* The unlocked snapshot below skips signaled fences. Inspect any still
  * retained completed producer errors while holding the reservation lock.
  * Producers may have already removed earlier errors, so this is not a
  * guarantee that every historical implicit error is observable. */
 dma_resv_for_each_fence(&cursor, resv, DMA_RESV_USAGE_WRITE, existing) {
  ret = lya_resv_fence_error(existing);
  if (ret < 0)
   goto unlock;
 }
 /* Snapshot before adding our own READ fence, under the same lock. */
 ret = dma_resv_get_singleton(resv, DMA_RESV_USAGE_WRITE, &write_fence);
 if (ret)
  goto unlock;
 /* A pending producer may have failed after the first check and been
  * skipped by the snapshot. The reservation lock keeps the same entries
  * present until after this second check. Fences included in the snapshot
  * remain referenced and are checked by the caller after they signal. */
 dma_resv_for_each_fence(&cursor, resv, DMA_RESV_USAGE_WRITE, existing) {
  ret = lya_resv_fence_error(existing);
  if (ret < 0)
   goto unlock;
 }
 ret = dma_resv_reserve_fences(resv, 1);
 if (ret)
  goto unlock;
 dma_resv_add_fence(resv, read_fence, DMA_RESV_USAGE_READ);
 dma_resv_unlock(resv);
 *producer = write_fence;
 *display_read = read_fence;
 return 0;

unlock:
 dma_resv_unlock(resv);
 dma_fence_put(write_fence);
abort:
 lya_dss_fence_abort_unsubmitted(tracker, read_fence);
 dma_fence_put(read_fence);
 return ret;
}
EXPORT_SYMBOL_GPL(lya_dss_resv_prepare);
MODULE_LICENSE("GPL");

/* Join a still-published display read only when no producer is pending. The
 * caller pins the read's lifetime across this transaction. In particular do
 * not turn an in-place producer waiting on that read into a KMS dependency.
 */
int lya_dss_resv_retain(struct dma_resv *resv, struct dma_fence *display_read)
{
 struct dma_resv_iter cursor;
 struct dma_fence *fence, *child;
 struct dma_fence_unwrap iter;
 int ret;

 if (!resv || !display_read || dma_fence_get_status(display_read))
  return -EINVAL;
 ret = dma_resv_lock_interruptible(resv, NULL);
 if (ret)
  return ret;
 dma_resv_for_each_fence(&cursor, resv, DMA_RESV_USAGE_WRITE, fence) {
  ret = dma_fence_get_status(fence);
  if (ret <= 0) {
   ret = ret ?: -EAGAIN;
   goto unlock;
  }
  dma_fence_unwrap_for_each(child, &iter, fence) {
   ret = dma_fence_get_status(child);
   if (ret <= 0) {
    dma_fence_put(iter.chain);
    ret = ret ?: -EAGAIN;
    goto unlock;
   }
  }
 }
 /* Reassert the same READ fence under the producer lock, with no interval
  * in which a writer may miss the retained scanout dependency. */
 ret = dma_resv_reserve_fences(resv, 1);
 if (!ret)
  dma_resv_add_fence(resv, display_read, DMA_RESV_USAGE_READ);
unlock:
 dma_resv_unlock(resv);
 return ret;
}
EXPORT_SYMBOL_GPL(lya_dss_resv_retain);
