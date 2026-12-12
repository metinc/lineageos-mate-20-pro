/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_USB_ACTIVE_ABB_H
#define LYA_USB_ACTIVE_ABB_H

#include <linux/errno.h>
#include <linux/types.h>

#define LYA_ABB_AP	0x01U
#define LYA_ABB_LPM3	0x02U
#define LYA_ABB_ENABLE	0x01U

/* Callers serialize their local users. The hardware lock covers every RMW. */
struct lya_abb_io {
	int (*lock)(void *context);
	void (*unlock)(void *context);
	u32 (*votes)(void *context);
	int (*set_votes)(void *context, u32 votes);
	int (*pmic_read)(void *context, u8 *value);
	int (*pmic_write)(void *context, u8 value);
};

struct lya_abb_state {
	bool held;
	/* We enabled it, or took a shared source over from the LPM3 owner. */
	bool release_source;
	bool faulted;
};

/* Change only the ABB enable bit; never overwrite unrelated PMIC settings. */
static inline int lya_abb_power(const struct lya_abb_io *io, void *context,
			       bool enabled)
{
	u8 value;
	int ret;

	ret = io->pmic_read(context, &value);
	if (ret)
		return ret;
	if (!!(value & LYA_ABB_ENABLE) == enabled)
		return 0;
	value = enabled ? value | LYA_ABB_ENABLE : value & ~LYA_ABB_ENABLE;
	return io->pmic_write(context, value);
}

static inline int lya_abb_acquire(struct lya_abb_state *state,
				const struct lya_abb_io *io, void *context)
{
	bool changed = false;
	u32 votes;
	u8 value;
	int ret;

	if (state->faulted)
		return -EIO;
	ret = io->lock(context);
	if (ret)
		return ret;
	votes = io->votes(context);
	if (state->held) {
		/* CCF may prepare again after a failed void unprepare callback. */
		if (!(votes & LYA_ABB_AP)) {
			state->faulted = true;
			ret = -EIO;
			goto unlock;
		}
		ret = io->pmic_read(context, &value);
		if (!ret && !(value & LYA_ABB_ENABLE)) {
			state->faulted = true;
			ret = -EIO;
		}
		goto unlock;
	}
	/* An inherited AP vote has no known local owner; do not adopt/release it. */
	if (votes & LYA_ABB_AP) {
		ret = -EBUSY;
		goto unlock;
	}
	ret = io->pmic_read(context, &value);
	if (ret)
		goto unlock;
	if ((votes & LYA_ABB_LPM3) && !(value & LYA_ABB_ENABLE)) {
		/* Do not repair an inconsistent source owned by the other CPU. */
		ret = -EIO;
		goto unlock;
	}
	if (!(votes & LYA_ABB_LPM3)) {
		if (!(value & LYA_ABB_ENABLE)) {
			ret = io->pmic_write(context, value | LYA_ABB_ENABLE);
			if (ret) {
				/* A failed transfer may still have reached the PMIC. */
				if (lya_abb_power(io, context, false))
					state->faulted = true;
				goto unlock;
			}
			changed = true;
		}
	}
	ret = io->set_votes(context, votes | LYA_ABB_AP);
	if (ret) {
		/* Clear our tentative AP bit before rolling back its power source. */
		if (io->set_votes(context, io->votes(context) & ~LYA_ABB_AP)) {
			state->faulted = true;
			goto unlock;
		}
		if (changed && lya_abb_power(io, context, false))
			state->faulted = true;
		goto unlock;
	}
	state->held = true;
	state->release_source = changed || (votes & LYA_ABB_LPM3);
unlock:
	io->unlock(context);
	return ret;
}

static inline int lya_abb_release(struct lya_abb_state *state,
				const struct lya_abb_io *io, void *context)
{
	bool powered_off = false;
	u32 votes;
	int ret;

	if (state->faulted)
		return -EIO;
	if (!state->held)
		return 0;
	ret = io->lock(context);
	if (ret)
		return ret;
	votes = io->votes(context);
	if (!(votes & LYA_ABB_AP)) {
		state->faulted = true;
		ret = -EIO;
		goto unlock;
	}
	if (state->release_source && !(votes & LYA_ABB_LPM3)) {
		ret = lya_abb_power(io, context, false);
		if (ret) {
			/* Retain the AP vote; restore its source after an uncertain write. */
			if (lya_abb_power(io, context, true))
				state->faulted = true;
			goto unlock;
		}
		powered_off = true;
	}
	ret = io->set_votes(context, votes & ~LYA_ABB_AP);
	if (ret) {
		if (powered_off && lya_abb_power(io, context, true))
			state->faulted = true;
		/* Preserve our vote if its failed clear actually took effect. */
		if (io->set_votes(context, io->votes(context) | LYA_ABB_AP))
			state->faulted = true;
		goto unlock;
	}
	state->held = false;
	state->release_source = false;
unlock:
	io->unlock(context);
	return ret;
}

#endif
