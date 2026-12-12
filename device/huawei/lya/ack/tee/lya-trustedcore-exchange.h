/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_TRUSTEDCORE_EXCHANGE_H
#define LYA_TRUSTEDCORE_EXCHANGE_H

#include "lya-trustedcore-dispatch.h"
#include "lya-trustedcore-command-auth.h"

struct mb_cmd_pack;
struct lya_tc_shadow_io;

/* The GP caller holds its session lock and mailbox allocation across resume.
 * Derive addresses from the owner's allocation before constructing this view.
 */
struct lya_tc_exchange_buffers {
	const __u8 *uuid;
	__u8 *token;
	const __u32 *scrambling;
	__u64 uuid_phys, token_phys;
};

extern const struct lya_tc_ring_auth lya_tc_exchange_ring_auth;

/* Bind once after ring and power initialization so notification registration
 * can use the exchange. Keep providers valid until reboot, pin command
 * payloads before secure entry, and coordinate CPU0 work.
 */
int lya_tc_exchange_bind(const struct lya_tc_bootstrap *boot,
	struct lya_tc_ring *ring, struct lya_tc_secs *power,
	const struct lya_tc_smc_io *smc, const struct lya_tc_dispatch_io *io,
	const struct lya_tc_shadow_io *shadow_io,
	int (*token_clean)(void *, const void *, unsigned int),
	unsigned int budget, unsigned int smc_budget, unsigned int wait_timeout_ms);

/* Reject further submissions while retaining firmware-owned backing. */
void lya_tc_exchange_stop(void);
void lya_tc_exchange_log_queue(void);
int lya_tc_exchange_request_dump(void);

/* Return the verified firmware result in wire. On -EOWNERDEAD the caller
 * must retain published backing because firmware ownership is uncertain.
 */
int lya_tc_exchange_mailbox_command(struct lya_tc_command *wire,
	const struct mb_cmd_pack *pack, const struct lya_tc_exchange_buffers *buffers,
	bool resume);
int lya_tc_exchange_prepare_session(struct lya_tc_session *session, void *wire,
	unsigned int bytes);
int lya_tc_exchange_complete_session(struct lya_tc_session *session,
	const void *wire, unsigned int bytes);

struct lya_tc_exchange_agent_io {
	void *context;
	int (*verify)(void *, const struct lya_tc_command *, const struct lya_tc_command *);
	int (*verify_shadow)(void *, const struct lya_tc_command *);
	int (*handle)(void *, const struct lya_tc_command *);
};

struct lya_tc_exchange_native {
	struct lya_tc_ring ring;
	struct lya_tc_secs power;
	struct lya_tc_exchange_agent_io agent;
};

int lya_tc_exchange_native_io(struct lya_tc_exchange_agent_io *, struct lya_tc_dispatch_io *);
int lya_tc_exchange_native_token_clean(void *, const void *, unsigned int);
/* Serialize initialization of the zeroed boot-lifetime owner. A successful
 * bind installs callbacks only. The caller supplies the verified agent path,
 * checks the CPU0 topology, and arms notifications before publishing clients.
 */
int lya_tc_exchange_native_bind(struct lya_tc_exchange_native *,
	const struct lya_tc_bootstrap *, const struct lya_tc_exchange_agent_io *,
	unsigned int lock_budget, unsigned int budget, unsigned int smc_budget,
	unsigned int timeout_ms);

/* Called by the vendor notification driver after consuming a wake record. */
int smc_wakeup_ca(pid_t caller);
int smc_wakeup_broadcast(void);
int smc_shadow_exit(pid_t caller);
int smc_queue_shadow_worker(u64 target);
void fiq_shadow_work_func(u64 target);

#endif
