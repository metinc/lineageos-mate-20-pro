/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_DSS_FRAME_OBSERVE_H
#define LYA_DSS_FRAME_OBSERVE_H

#include <linux/types.h>
#include "lya-dss-irq.h"

/* A diagnostic observation, not proof that predecessor DMA is retired.
 * The caller serializes arm/event/reset with an IRQ-safe lock. Arm only while
 * IRQ delivery is gated, after the programmed address and stale IRQ clear;
 * reset on any timeout or failure. Never release a buffer based on this alone.
 */
struct lya_frame_observation {
	u32 address;
	bool armed;
	bool started;
	bool complete;
};

static inline bool lya_frame_observation_arm(struct lya_frame_observation *o, u32 address)
{
	if (!o || o->armed || !address)
		return false;
	o->address = address;
	o->armed = true;
	o->started = false;
	o->complete = false;
	return true;
}

static inline void lya_frame_observation_irq(struct lya_frame_observation *o,
					     u32 events, u32 address)
{
	if (!o || !o->armed || o->complete)
		return;
	/* A coalesced start/end does not encode their ordering. */
	if ((events & (LYA_DSS_IRQ_ACTIVE_START | LYA_DSS_IRQ_FRAME_END)) ==
	    (LYA_DSS_IRQ_ACTIVE_START | LYA_DSS_IRQ_FRAME_END)) {
		o->started = false;
		return;
	}
	if (events & LYA_DSS_IRQ_ACTIVE_START)
		o->started = address == o->address;
	if (events & LYA_DSS_IRQ_FRAME_END) {
		if (o->started && address == o->address)
			o->complete = true;
		else
			o->started = false;
	}
}

static inline void lya_frame_observation_reset(struct lya_frame_observation *o)
{
	if (!o)
		return;
	o->armed = false;
	o->started = false;
	o->complete = false;
	o->address = 0;
}
#endif
