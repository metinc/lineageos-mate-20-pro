// SPDX-License-Identifier: GPL-2.0-only
/* Experimental composition of interrupt gate, present sequence and fence. */
#include <linux/errno.h>
#include <linux/ktime.h>
#include <linux/module.h>
#include "lya-dss-direct.h"
#include "lya-dss-fence.h"
#include "lya-dss-irq.h"
#include "lya-dss-submit.h"

int lya_dss_submit_frame(struct lya_dss_irq *irq, struct lya_dss_fence_tracker *tracker,
                         struct dma_fence *fence, const struct lya_direct_io *io,
                         const struct lya_direct_frame *frame, bool *programmed)
{
 int ret, end_ret;

 if (!programmed) return -EINVAL;
 *programmed = false;
 if (!irq || !tracker || !fence || !io || !frame) return -EINVAL;
 ret = lya_dss_fence_submit_begin(tracker, fence);
 if (ret) return ret;
 ret = lya_dss_irq_gate_begin(irq);
 if (ret) {
  lya_dss_fence_submit_cancel(tracker, fence);
  return ret;
 }
 ret = lya_dss_direct_execute(io, frame);
 if (!ret) {
  *programmed = true;
  /* Discard anything latched while programming. If the new frame finished
   * too early its fence deliberately remains unsignaled until recovery.
   */
  ret = lya_dss_irq_gate_clear(irq);
  if (!ret) ret = lya_dss_fence_arm(tracker, fence, ktime_get_ns());
 }
 end_ret = lya_dss_irq_gate_end(irq);
 if (!*programmed)
  lya_dss_fence_submit_cancel(tracker, fence);
 return ret ? ret : end_ret;
}
EXPORT_SYMBOL_GPL(lya_dss_submit_frame);
MODULE_LICENSE("GPL");
