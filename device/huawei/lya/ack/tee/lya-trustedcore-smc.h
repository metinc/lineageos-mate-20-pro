/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_TRUSTEDCORE_SMC_H
#define LYA_TRUSTEDCORE_SMC_H

#include <linux/types.h>

#define LYA_TC_TSP_REQUEST 0xb2000008U
#define LYA_TC_TSP_CRASH 0xb200000bU
#define LYA_TC_SECURE_CONFIG 0xfU

enum lya_tc_smc_operation {
	LYA_TC_SMC_NORMAL,
	LYA_TC_SMC_SCHEDTO,
	LYA_TC_SMC_START_SHADOW,
	LYA_TC_SMC_START_FIQSHD,
	LYA_TC_SMC_PROBE_ALIVE,
};
enum lya_tc_smc_exit {
	LYA_TC_SMC_EXIT_NORMAL,
	LYA_TC_SMC_EXIT_PREEMPTED,
	LYA_TC_SMC_EXIT_SHADOW,
	LYA_TC_SMC_EXIT_UNSET,
};

struct lya_tc_smc_frame { u64 x[8]; };
struct lya_tc_smc_reply { u64 a[4]; };
struct lya_tc_smc_continuation { u64 exit, ta, target; };
struct lya_tc_smc_state {
	bool poisoned;
	/* Private result metadata for the most recent exchange, not wire ABI. */
	unsigned int preemptions;
};
struct lya_tc_smc_io {
	void *context;
	/* The backend must preserve all input registers in C, perform ISB/WMB
	 * before AND after SMC, and return x0..x3 without truncation. */
	int (*enter)(void *, const struct lya_tc_smc_frame *, struct lya_tc_smc_reply *);
};

/* Install the real ACK arm_smccc_smc backend only; this makes no call.
 * The backend rejects non-CPU0 entry and restores local preemption. Before
 * any hardware use, the future caller must own the live CFC/ring registration,
 * required SECS/SPI power, DMA/cache synchronization and session protocol.
 * There is no initcall, userspace API or automatic firmware registration.
 */
int lya_tc_smc_native_init(struct lya_tc_smc_io *);
/* Caller-owned state and continuation must be serialized for the whole run.
 * No retry follows an unknown/failed entry: firmware may retain its buffers.
 * A poisoned state must not trigger queue reclamation or active-slot reuse.
 */
int lya_tc_smc_config_call(const struct lya_tc_smc_io *, struct lya_tc_smc_state *,
			 u64 page_phys, unsigned int budget, u64 *status);
/* Installed REE SIQ uses a single mode-1 request outside the shared ring. */
int lya_tc_smc_request_dump(const struct lya_tc_smc_io *);
int lya_tc_smc_send(const struct lya_tc_smc_io *, struct lya_tc_smc_state *,
		   enum lya_tc_smc_operation, u64 caller_id,
		   struct lya_tc_smc_continuation *, unsigned int budget, u64 *status);
/* Actual raw shadow_thread_fn start: initial x4 is the opaque TCB from the
 * notification. Generic smp_smc_send does not set x4 for START_SHADOW, so that
 * older generic contract is kept separate. Requires exit=UNSET on entry;
 * returns on first non-preempted exit, not at the end of the shadow lifetime.
 * Caller owns power, idle/probe loops, agents, wake registration and cleanup.
 */
int lya_tc_smc_shadow_start(const struct lya_tc_smc_io *, struct lya_tc_smc_state *,
		u64 caller_id, u64 target, struct lya_tc_smc_continuation *,
		unsigned int budget, u64 *status);

#endif
