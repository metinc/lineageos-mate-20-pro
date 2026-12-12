/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_TRUSTEDCORE_CFC_SEQUENCE_H
#define LYA_TRUSTEDCORE_CFC_SEQUENCE_H

#include <linux/types.h>

struct lya_tc_cfc_sequence_io {
	void *context;
	/* Acquire read of the actual registered firmware rules-page seqlock. */
	u32 (*read_sequence)(void *);
	/* lock/unlock pin CPU0 and preserve IRQ state. start/stop do not lock. */
	int (*lock)(void *);
	void (*unlock)(void *);
	int (*start)(void *);
	int (*stop)(void *);
	/* Only the real client's short, repeatable marker/data assembly. Never
	 * include session side effects, crypto, user copies or firmware calls.
	 */
	int (*emit)(void *);
	/* Outside the IRQ/preemption guard, including while firmware owns it. */
	void (*relax)(void *);
};

/* Caller-owned and serialized for the full run, not just one trace attempt. */
struct lya_tc_cfc_sequence_state {
	bool faulted;
};

/* No disabled-CFC success path. A future client must bind these callbacks
 * to a verified registered rules page and the actual marker-containing
 * functions. No such client/binding is installed by this component.
 * Every retry resends only the marker; shared session actions stay outside.
 */
int lya_tc_cfc_sequence_run(const struct lya_tc_cfc_sequence_io *io,
		struct lya_tc_cfc_sequence_state *state, unsigned int budget);

#endif
