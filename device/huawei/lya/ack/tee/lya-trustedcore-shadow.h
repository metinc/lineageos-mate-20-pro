/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_TRUSTEDCORE_SHADOW_H
#define LYA_TRUSTEDCORE_SHADOW_H
#include <linux/list.h>
#include "lya-trustedcore-ring.h"
#include "lya-trustedcore-secs.h"
#include "lya-trustedcore-smc.h"
#include "lya-trustedcore-wait.h"

struct lya_tc_shadow_io {
	void *context;
	int (*queue_sync)(void *, bool to_secure);
	int (*verify_agent)(void *, const struct lya_tc_command *);
	int (*agent)(void *, struct lya_tc_command *);
	/* Must not wait for the current job or reclaim possibly active memory. */
	void (*fault)(void *, int);
};
enum lya_tc_shadow_phase { LYA_TC_SHADOW_NEW, LYA_TC_SHADOW_ACTIVE, LYA_TC_SHADOW_DONE, LYA_TC_SHADOW_POISONED };
struct lya_tc_shadow {
	enum lya_tc_shadow_phase phase;
	struct lya_tc_ring *ring;
	struct lya_tc_secs *power;
	struct lya_tc_wait_registry *waiters;
	struct lya_tc_wait_handle waiter;
	struct lya_tc_smc_io smc_io;
	struct lya_tc_smc_state smc;
	struct lya_tc_smc_continuation continuation;
	struct lya_tc_shadow_io io;
	struct lya_tc_command agent_command;
	u64 caller, target, wire_status;
	enum lya_tc_smc_operation next_op;
	unsigned int idled, agent_replies;
	bool fiq, started, power_held, attached;
};
/* One serialized shadow lifetime in sleepable CPU0 context. Step returns
 * -EINPROGRESS for a healthy continuing job; idle timeouts are normal and
 * eventually select PROBE_ALIVE. Unknown calls retain power and shared memory.
 * Agent buffers remain owned by their registration protocol; DONE does not
 * authorize their reclamation or cancellation of queued acknowledgements.
 */
int lya_tc_shadow_init(struct lya_tc_shadow *, struct lya_tc_ring *, struct lya_tc_secs *,
		struct lya_tc_wait_registry *, const struct lya_tc_smc_io *, const struct lya_tc_shadow_io *,
		u64 caller, u64 target, bool fiq);
int lya_tc_shadow_step(struct lya_tc_shadow *, unsigned int smc_budget);

struct lya_tc_shadow_service {
	struct mutex lock;
	struct list_head jobs;
	struct lya_tc_ring *ring;
	struct lya_tc_secs *power;
	struct lya_tc_wait_registry *waiters;
	struct lya_tc_smc_io smc_io;
	struct lya_tc_shadow_io io;
	unsigned int active;
	bool initialized, poisoned;
};
/* Boot-lifetime owner; no automatic activation or published-job destructor.
 * The queue creates an independent CPU0 thread for ordinary shadow requests.
 * FIQ requests run to completion in the CPU0 notification worker. Failed
 * published jobs remain retained for reboot.
 */
int lya_tc_shadow_service_init(struct lya_tc_shadow_service *, struct lya_tc_ring *,
		struct lya_tc_secs *, struct lya_tc_wait_registry *, const struct lya_tc_smc_io *,
		const struct lya_tc_shadow_io *);
int lya_tc_shadow_queue(struct lya_tc_shadow_service *, u64 target);
int lya_tc_shadow_run_fiq(struct lya_tc_shadow_service *, u64 caller, u64 target);
int lya_tc_shadow_exit(struct lya_tc_shadow_service *, __u32 caller);
#endif
