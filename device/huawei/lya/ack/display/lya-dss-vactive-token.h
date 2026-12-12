/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_DSS_VACTIVE_TOKEN_H
#define LYA_DSS_VACTIVE_TOKEN_H

#include <linux/types.h>

/* Pure diagnostic policy, not connected to KMS. The caller must serialize
 * access, supply a coherent IRQ sequence/timestamp pair, and initialize
 * consumed to the sequence present when the pipeline becomes active. Claiming
 * a token only permits investigating a programming window; it does not prove
 * that hardware is idle or that an old buffer can be released.
 */
static inline bool lya_vactive_token_claim(u64 sequence, u64 timestamp_ns,
					   u64 now_ns, u64 max_age_ns, u64 *consumed)
{
	if (!consumed || !sequence || sequence <= *consumed || !timestamp_ns ||
	    now_ns < timestamp_ns || now_ns - timestamp_ns > max_age_ns)
		return false;
	*consumed = sequence;
	return true;
}
#endif
