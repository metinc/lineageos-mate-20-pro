/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_UFS_CLOCK_CORE_H
#define LYA_UFS_CLOCK_CORE_H

#include "lya-usb-gates-core.h"

/* Dedicated UFS branch; SCTRL1b0 bit18 belongs to USB2 and is never changed. */
static const struct lya_gate_desc lya_ufs_clock_gate = {
	LYA_GATE_SC, 0x1b0, 0x1b4, 0x1b8, 0x1bc, 1U << 14, false, true, 0,
};

static inline bool lya_ufs_clock_config_valid(const struct lya_gate_io *io)
{
	u32 first = io->read(io->context, LYA_GATE_SC, 0x274);
	u32 second = io->read(io->context, LYA_GATE_SC, 0x274);

	/* Captured PPLL0 parent and /8 only. Never select another parent/rate. */
	return (first & 0x13f) == 0x107 && (second & 0x13f) == 0x107;
}

/* Called exclusively by CCF .prepare, with the real PPLL0 parent prepared.
 * A sole, quiesced UFS consumer must own the subsystem before requesting it.
 * This is the vendor's gate-off/divider/gate-on prefix, not runtime gating
 * of an active link. No controller is registered by this clock provider.
 */
static inline int lya_ufs_clock_prepare(const struct lya_gate_io *io,
		const struct lya_gate_dependencies *dep, struct lya_gate_lease *lease)
{
	const struct lya_gate_desc *d = &lya_ufs_clock_gate;
	bool inherited;
	int ret;

	if (lease->poisoned || lease->gate.faulted)
		return -EIO;
	if (!lya_ufs_clock_config_valid(io)) {
		if (lease->gate.held)
			lease->poisoned = true;
		return -ERANGE;
	}
	if (lease->gate.held) {
		if (lya_gate_matches(io, d, true))
			return 0;
		lease->poisoned = true;
		return -EIO;
	}
	if (lya_gate_matches(io, d, true))
		inherited = true;
	else if (lya_gate_matches(io, d, false))
		inherited = false;
	else
		return -EIO;
	ret = dep->parent_get(dep->context);
	if (ret)
		return ret;
	lease->pin_held = true;
	/* Recheck after obtaining the extra parent pin, before any write. */
	if (!lya_ufs_clock_config_valid(io) || !lya_gate_matches(io, d, inherited)) {
		dep->parent_put(dep->context);
		lease->pin_held = false;
		return -EAGAIN;
	}
	lease->gate.held = true;
	lease->gate.changed = !inherited;
	lya_gate_write(io, d, false);
	ret = lya_gate_wait(io, d, false);
	if (ret)
		goto restore;
	/* Hiword mask touches only divisor bits 5:0, preserving mux and USB. */
	io->write(io->context, LYA_GATE_SC, 0x274, 0x003f0007);
	if (!lya_ufs_clock_config_valid(io)) {
		ret = -EIO;
		goto restore;
	}
	lya_gate_write(io, d, true);
	ret = lya_gate_wait(io, d, true);
	if (!ret)
		return 0;
restore:
	/* A partial sequence is terminal even if rollback appears successful.
	 * Keep the extra CCF parent pin across its automatic failure unwind.
	 */
	lya_gate_write(io, d, inherited);
	(void)lya_gate_wait(io, d, inherited);
	lease->poisoned = true;
	lease->gate.faulted = true;
	return ret;
}

static inline int lya_ufs_clock_unprepare(const struct lya_gate_io *io,
		const struct lya_gate_dependencies *dep, struct lya_gate_lease *lease)
{
	if (lease->poisoned || lease->gate.faulted)
		return -EIO;
	if (lease->gate.held && !lya_ufs_clock_config_valid(io)) {
		lease->poisoned = true;
		return -EIO;
	}
	/* Preserve an inherited enabled gate, or restore an initially off gate. */
	return lya_gate_unprepare(io, &lya_ufs_clock_gate, dep, lease);
}

#endif
