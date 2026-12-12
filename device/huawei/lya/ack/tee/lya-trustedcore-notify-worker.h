/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_TRUSTEDCORE_NOTIFY_WORKER_H
#define LYA_TRUSTEDCORE_NOTIFY_WORKER_H
#include <linux/kthread.h>
#include "lya-trustedcore-notify.h"
#include "lya-trustedcore-wait.h"

struct platform_device;
struct lya_tc_notify_worker_io {
	void *context;
	int (*sync)(void *, bool to_secure);
	int (*timer)(void *, const struct lya_tc_notify_timer *, bool rtc);
	/* Enqueue independent work; do not block this notification worker on a
	 * secure call that may itself require notifications. A missed FIQ event
	 * has broadcast=true and no known target; target must then be ignored.
	 * This does not invent a firmware TCB value for that broadcast request.
	 */
	int (*queue_shadow)(void *, __u64 target, bool fiq, bool broadcast);
	void (*fault)(void *, int error);
};
struct lya_tc_notify_worker {
	struct lya_tc_notify *notify;
	struct lya_tc_wait_registry *waiters;
	struct lya_tc_notify_worker_io io;
	bool faulted;
};
int lya_tc_notify_worker_init(struct lya_tc_notify_worker *, struct lya_tc_notify *,
		struct lya_tc_wait_registry *, const struct lya_tc_notify_worker_io *);
/* Serialized worker context. -EAGAIN requests another bounded drain pass.
 * On fault, pending event/mask and shared memory remain owned until reboot.
 */
int lya_tc_notify_drain(struct lya_tc_notify_worker *, unsigned int budget);

struct lya_tc_notify_irq {
	struct lya_tc_notify_worker core;
	struct kthread_worker *worker;
	struct kthread_work work;
	int irq;
	bool armed;
};
/* Exclusive initialization, zeroed boot-lifetime owner. Creates an idle CPU0
 * worker before registration; no IRQ/SMC is issued. There is no destructor
 * for a possibly published notification owner.
 */
int lya_tc_notify_irq_init(struct lya_tc_notify_irq *, struct lya_tc_notify *,
		struct lya_tc_wait_registry *, const struct lya_tc_notify_worker_io *);
/* Only after real verified notification registration activated the page.
 * Validates measured trusted_core/GICv3 SPI344 level-high. IRQ stays disabled
 * until the worker, affinity and owner are ready. No automatic probe/initcall.
 */
int lya_tc_notify_irq_arm(struct lya_tc_notify_irq *, struct platform_device *);
#endif
