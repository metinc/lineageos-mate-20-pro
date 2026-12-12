/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_TRUSTEDCORE_WAIT_H
#define LYA_TRUSTEDCORE_WAIT_H
#include <linux/atomic.h>
#include <linux/spinlock.h>
#include <linux/wait.h>
#include "lya-trustedcore-abi.h"

enum lya_tc_wait_reason { LYA_TC_WAIT_WAKE = 1, LYA_TC_WAIT_SHADOW_EXIT = 2 };
struct lya_tc_wait_entry {
	wait_queue_head_t queue;
	atomic_t reasons;
	__u64 generation;
	__u32 caller_id;
	bool active, waiting;
};
struct lya_tc_wait_registry {
	spinlock_t lock;
	struct lya_tc_wait_entry entry[LYA_TC_MAX_COMMANDS];
	__u64 sequence;
	bool initialized, poisoned;
};
struct lya_tc_wait_handle {
	struct lya_tc_wait_registry *owner;
	__u64 generation;
	unsigned int index;
};
/* Zero-initialized boot-lifetime registry. Attach before queue publication,
 * retain across PENDING and detach only after verified terminal completion or
 * a proven unpublished failure. Detach is not cancellation of a secure call.
 * No global transport lock may be held across wait(). Poison wakes every
 * sleeper and prevents subsequent detach/reuse until reboot.
 */
int lya_tc_wait_init(struct lya_tc_wait_registry *);
int lya_tc_wait_attach(struct lya_tc_wait_registry *, __u32 caller_id, struct lya_tc_wait_handle *);
int lya_tc_wait_detach(const struct lya_tc_wait_handle *);
/* A zero timeout waits for notification, signal or transport poison. */
int lya_tc_wait(const struct lya_tc_wait_handle *, unsigned int timeout_ms);
/* Wake notifications coalesce and remain latched before a thread sleeps.
 * Shadow-exit has priority over an ordinary wake; it returns -ESHUTDOWN.
 * A zero caller is the original no-op; a late/unknown caller returns -ENOENT.
 */
int lya_tc_wait_wake(struct lya_tc_wait_registry *, __u32 caller_id, enum lya_tc_wait_reason);
int lya_tc_wait_broadcast(struct lya_tc_wait_registry *);
void lya_tc_wait_poison(struct lya_tc_wait_registry *);
#endif
