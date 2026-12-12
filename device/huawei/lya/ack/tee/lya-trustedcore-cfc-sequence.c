// SPDX-License-Identifier: GPL-2.0-only
#include <linux/errno.h>
#include "lya-trustedcore-cfc-sequence.h"

/* Retain the original order: even sample, CPU/IRQ guard, even resample,
 * trace start, marker, trace stop, release guard, final sequence comparison.
 * Bound all retries, including repeated sequence changes, unlike the legacy
 * wrapper's counter which only limits the outer odd-spin case.
 */
__attribute__((section(".cfc.text")))
int lya_tc_cfc_sequence_run(const struct lya_tc_cfc_sequence_io *io,
		struct lya_tc_cfc_sequence_state *state, unsigned int budget)
{
	u32 sequence;
	int ret, emitted;

	if (!io || !state || !budget || !io->read_sequence || !io->lock ||
	    !io->unlock || !io->start || !io->stop || !io->emit || !io->relax)
		return -EINVAL;
	if (state->faulted)
		return -EIO;
	while (budget--) {
		if (io->read_sequence(io->context) & 1) {
			io->relax(io->context);
			continue;
		}
		ret = io->lock(io->context);
		if (ret)
			goto fault;
		sequence = io->read_sequence(io->context);
		if (sequence & 1) {
			io->unlock(io->context);
			io->relax(io->context);
			continue;
		}
		ret = io->start(io->context);
		if (ret) {
			/* Start may already have poisoned the trace state. Never emit
			 * a marker or attempt a downstream flush after this error.
			 */
			io->unlock(io->context);
			goto fault;
		}
		emitted = io->emit(io->context);
		ret = io->stop(io->context);
		io->unlock(io->context);
		if (ret)
			goto fault;
		if (emitted) {
			ret = emitted;
			goto fault;
		}
		if (sequence == io->read_sequence(io->context))
			return 0;
		io->relax(io->context);
	}
	ret = -ETIMEDOUT;
fault:
	state->faulted = true;
	return ret;
}
