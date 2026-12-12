/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_DSS_IRQ_H
#define LYA_DSS_IRQ_H
#include <linux/types.h>
#include <linux/bits.h>
struct device;
struct notifier_block;
struct lya_dss_irq;

#define LYA_DSS_IRQ_FRAME_END BIT(1)
#define LYA_DSS_IRQ_UNDERFLOW BIT(2)
#define LYA_DSS_IRQ_ACTIVE_START BIT(7)
#define LYA_DSS_IRQ_ACTIVE_END BIT(8)
#define LYA_DSS_IRQ_TE BIT(12)
#define LYA_DSS_IRQ_EVENTS (LYA_DSS_IRQ_FRAME_END | LYA_DSS_IRQ_ACTIVE_START | \
			    LYA_DSS_IRQ_ACTIVE_END | LYA_DSS_IRQ_TE)

/* IRQ-context notifier: callback must not sleep or retain the data pointer. */
struct lya_dss_irq_event {
	u32 events;
	u64 timestamp_ns;
};
struct lya_dss_irq *devm_lya_dss_irq_get(struct device *consumer);
int lya_dss_irq_register(struct lya_dss_irq *irq, struct notifier_block *nb);
int lya_dss_irq_unregister(struct lya_dss_irq *irq, struct notifier_block *nb);
/* Process context only. The same task must clear/end the gate. A caller must
 * first ensure the previous display transaction is quiescent, and must clear
 * pending events after programming the new frame and before arming its fence.
 */
int lya_dss_irq_gate_begin(struct lya_dss_irq *irq);
/* Observe pending bits before the normal begin clears them; inspect newly
 * pending bits only while this task owns the gate. Neither read clears status. */
int lya_dss_irq_gate_observe(struct lya_dss_irq *irq, u32 *pending);
int lya_dss_irq_gate_pending(struct lya_dss_irq *irq, u32 *pending);
int lya_dss_irq_gate_clear(struct lya_dss_irq *irq);
int lya_dss_irq_gate_end(struct lya_dss_irq *irq);
/* Permanently stop a held gate without DSS MMIO if bus restart is uncertain. */
int lya_dss_irq_gate_abort(struct lya_dss_irq *irq);
#endif
