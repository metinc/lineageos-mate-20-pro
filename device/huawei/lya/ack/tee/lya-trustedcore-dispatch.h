/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_TRUSTEDCORE_DISPATCH_H
#define LYA_TRUSTEDCORE_DISPATCH_H
#include "lya-trustedcore-ring.h"
#include "lya-trustedcore-secs.h"
#include "lya-trustedcore-smc.h"

struct lya_tc_dispatch_io {
	void *context;
	/* Validate/pin the actual payloads and clean them before queue publication.
	 * On error before publication, caller owns rollback of private auth state.
	 */
	int (*payload_clean)(void *, const struct lya_tc_command *);
	int (*queue_sync)(void *, bool to_secure);
	/* Check identity/ownership before accessing response-derived addresses;
	 * then synchronize payloads and perform session/token/checksum checks.
	 * Required even for errors/pending/agent responses; exemptions must be
	 * the real vendor protocol, not a dummy always-success implementation.
	 */
	int (*reply_verify)(void *, const struct lya_tc_command *, const struct lya_tc_command *);
	/* -EAGAIN requests a ring check and bounded SCHEDTO if still pending. */
	int (*wait)(void *, unsigned int index);
	int (*agent)(void *, const struct lya_tc_command *);
};
enum lya_tc_dispatch_phase {
	LYA_TC_DISPATCH_NEW, LYA_TC_DISPATCH_ACTIVE, LYA_TC_DISPATCH_PENDING,
	LYA_TC_DISPATCH_DONE, LYA_TC_DISPATCH_FAILED, LYA_TC_DISPATCH_POISONED,
};
/* One serialized command lifetime, sleepable CPU0 context. All owners and
 * callbacks outlive pending/agent/wait paths. Caller serializes each command
 * owner and its payloads. The backend coordinates shared cache ownership and
 * CPU0 entries; it must not hold a transport-wide lock across wait/agent paths
 * that need notification/shadow workers to make progress.
 * There is no reset/cancel of published state and no automatic activation.
 */
struct lya_tc_dispatch {
	enum lya_tc_dispatch_phase phase;
	struct lya_tc_ring *ring;
	struct lya_tc_secs *power;
	struct lya_tc_smc_io smc_io;
	struct lya_tc_smc_state smc;
	struct lya_tc_dispatch_io io;
	struct lya_tc_smc_continuation continuation;
	struct lya_tc_command request, response;
	u64 caller_id, wire_status;
	unsigned int index;
	bool published, power_held;
};
int lya_tc_dispatch_init(struct lya_tc_dispatch *, struct lya_tc_ring *, struct lya_tc_secs *,
		const struct lya_tc_smc_io *, const struct lya_tc_dispatch_io *);
/* Returns 0 only for a verified terminal reply; response.ret_val is the TA's
 * result, not this function's transport status. -EINPROGRESS retains PENDING
 * state and all payloads; resume reuses the exact slot. Other post-publication
 * errors poison transport state and retain buffers (and uncertain power).
 */
int lya_tc_dispatch_start(struct lya_tc_dispatch *, const struct lya_tc_command *,
		u64 caller_id, unsigned int budget, unsigned int smc_budget);
int lya_tc_dispatch_resume(struct lya_tc_dispatch *, unsigned int budget, unsigned int smc_budget);
#endif
