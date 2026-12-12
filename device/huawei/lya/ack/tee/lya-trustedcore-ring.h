/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_TRUSTEDCORE_RING_H
#define LYA_TRUSTEDCORE_RING_H

#include "lya-trustedcore-bootstrap.h"

#define LYA_TC_PENDING 0xffff2000U
#define LYA_TC_PENDING2 0xffff2001U
#define LYA_TC_SS_AGENT_MSG 11723U
#define LYA_TC_MT_AGENT_MSG 11724U
#define LYA_TC_SHADOW_AGENT_FLAG 0x80000000U

enum lya_tc_ring_usage { LYA_TC_RING_CLEAR, LYA_TC_RING_RESEND, LYA_TC_RING_RESERVE };

/* These must perform the actual per-session token/timestamp and checksum
 * protocol. Both run outside the shared lock, while in+doing reserve the
 * slot. Missing callbacks never publish a command. This interface does not
 * provide session lookup/authorization or a dummy authentication backend.
 */
struct lya_tc_ring_auth {
	void *context;
	int (*timestamp)(void *, struct lya_tc_command *);
	int (*checksum)(void *, struct lya_tc_command *);
};

struct lya_tc_ring_io {
	void *context;
	/* Acquire/release semantics on queue.smc_lock, shared with firmware.
	 * On error lock must leave the local preemption/IRQ state unchanged.
	 * unlock must restore local preemption even when the wire word is bad.
	 */
	int (*lock)(void *, u32 *);
	int (*unlock)(void *, u32 *);
	void (*sync_wire)(void *);
};

struct lya_tc_ring {
	struct lya_tc_queue *queue;
	struct lya_tc_ring_auth auth;
	struct lya_tc_ring_io io;
	unsigned int lock_budget;
	bool poisoned;
};

/* Boot-lifetime, zero-initialized state. Bind only after the real successful
 * bootstrap. Defaults use ACK cmpxchg_acquire/release, preempt_disable and
 * the original ISB/WMB publication barrier. No SMC or driver is installed.
 */
int lya_tc_ring_init(struct lya_tc_ring *, const struct lya_tc_bootstrap *,
		    const struct lya_tc_ring_auth *, unsigned int lock_budget);
int lya_tc_ring_enqueue(struct lya_tc_ring *, const struct lya_tc_command *);
int lya_tc_ring_reuse(struct lya_tc_ring *, unsigned int index);
/* Copy is raw wire data, not an authenticated reply. Caller must perform
 * original response/session checks before user copies or agent dispatch.
 * RESEND/RESERVE retain out[] contents for reuse; never zero them early.
 * Index lifetime/ownership belongs to the submitting kernel caller.
 */
int lya_tc_ring_copy_out(struct lya_tc_ring *, unsigned int index,
		       struct lya_tc_command *, enum lya_tc_ring_usage *);
int lya_tc_ring_copy_shadow_agent(struct lya_tc_ring *, struct lya_tc_command *);
/* Only after copy_out returned RESERVE for SS/MT and the transport verified
 * a terminal response. This is not cancellation of an active firmware slot.
 */
int lya_tc_ring_release_terminal(struct lya_tc_ring *, unsigned int, const struct lya_tc_command *);
/* No cancel/free helper is provided for a possibly active firmware slot. */

#endif
