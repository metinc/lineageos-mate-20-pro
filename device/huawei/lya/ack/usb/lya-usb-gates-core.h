/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef _LYA_USB_GATES_CORE_H
#define _LYA_USB_GATES_CORE_H

#include <linux/errno.h>
#include <linux/math64.h>
#include <linux/types.h>

enum lya_gate_block { LYA_GATE_CRG, LYA_GATE_SC, LYA_GATE_PC };

struct lya_gate_io {
	void *context;
	u32 (*read)(void *context, enum lya_gate_block block, unsigned int offset);
	void (*write)(void *context, enum lya_gate_block block, unsigned int offset, u32 value);
	void (*delay)(void *context);
};

struct lya_gate_desc {
	enum lya_gate_block block;
	u16 set, clear, latch, status;
	u32 mask;
	bool hiword;
	bool shared;
	u32 shared_status_mask;
};

struct lya_gate_state {
	bool held;
	bool changed;
	bool faulted;
};

#define LYA_GATE_DESC_IPF 7
#define LYA_GATE_DESC_PSAM 8
#define LYA_GATE_DESC_SOCP 9

/* USB leaves, autodiv bypass votes and modem engines. */
static const struct lya_gate_desc lya_gate_descs[] = {
	{ LYA_GATE_CRG, 0x000, 0x004, 0x008, 0x00c, 1U << 25, false, false, 0 },
	{ LYA_GATE_PC,  0x010, 0x010, 0x010, 0x010, 1U << 1, true, false, 0 },
	{ LYA_GATE_CRG, 0x040, 0x044, 0x048, 0x04c, 1U << 1, false, false, 0 },
	{ LYA_GATE_CRG, 0x040, 0x044, 0x048, 0x04c, 1U << 0, false, false, 0 },
	{ LYA_GATE_SC,  0x1b0, 0x1b4, 0x1b8, 0x1bc, 1U << 18, false, false, 0 },
	{ LYA_GATE_CRG, 0x404, 0x404, 0x404, 0x404, 1U << 5, true, true, 0 },
	{ LYA_GATE_CRG, 0x404, 0x404, 0x404, 0x404, 1U << 1, true, true, 0 },
	[LYA_GATE_DESC_IPF] =
	{ LYA_GATE_CRG, 0x000, 0x004, 0x008, 0x00c, 1U << 7, false, true, 0 },
	[LYA_GATE_DESC_PSAM] =
	{ LYA_GATE_CRG, 0x000, 0x004, 0x008, 0x00c, 1U << 8, false, true, 0 },
	/* PERCLKEN1 tracks the AP vote. PERSTAT1 reports the common SOCP clock. */
	[LYA_GATE_DESC_SOCP] =
	{ LYA_GATE_CRG, 0x010, 0x014, 0x018, 0x01c, 1U << 28, false, true, 1U << 26 },
};

static inline bool lya_gate_matches(const struct lya_gate_io *io,
				    const struct lya_gate_desc *d, bool enabled)
{
	u32 latch = io->read(io->context, d->block, d->latch);
	u32 status = io->read(io->context, d->block, d->status);

	/* Another voter may keep the shared SOCP clock running after AP release. */
	if (d->shared_status_mask)
		return !!(latch & d->mask) == enabled &&
		       (!enabled || (status & d->shared_status_mask));

	return !!(latch & d->mask) == enabled && !!(status & d->mask) == enabled;
}

static inline void lya_gate_write(const struct lya_gate_io *io,
				  const struct lya_gate_desc *d, bool enabled)
{
	u32 value = d->mask;

	if (d->hiword)
		value = (d->mask << 16) | (enabled ? d->mask : 0);
	io->write(io->context, d->block, enabled ? d->set : d->clear, value);
}

static inline int lya_gate_wait(const struct lya_gate_io *io,
				const struct lya_gate_desc *d, bool enabled)
{
	unsigned int i;

	for (i = 0; i < 100; i++) {
		if (lya_gate_matches(io, d, enabled))
			return 0;
		io->delay(io->context); /* Adapter delays one microsecond. */
	}
	return -ETIMEDOUT;
}

static inline int lya_gate_on(const struct lya_gate_io *io,
			      const struct lya_gate_desc *d, struct lya_gate_state *s)
{
	int ret;

	if (s->faulted)
		return -EIO;
	if (s->held) {
		if (lya_gate_matches(io, d, true))
			return 0;
		s->faulted = true;
		return -EIO;
	}
	if (lya_gate_matches(io, d, true)) {
		if (!d->shared)
			return -EBUSY; /* Unknown inherited leaf owner. */
		s->held = true;
		s->changed = false;
		return 0;
	}
	if (!lya_gate_matches(io, d, false))
		return -EIO;
	s->held = true;
	s->changed = true;
	lya_gate_write(io, d, true);
	ret = lya_gate_wait(io, d, true);
	if (!ret)
		return 0;
	/* An unconfirmed enable may have taken effect; restore only this bit. */
	lya_gate_write(io, d, false);
	if (lya_gate_wait(io, d, false)) {
		s->faulted = true;
	} else {
		s->held = false;
		s->changed = false;
	}
	return ret;
}

static inline int lya_gate_off(const struct lya_gate_io *io,
			       const struct lya_gate_desc *d, struct lya_gate_state *s)
{
	int ret;

	if (s->faulted)
		return -EIO;
	if (!s->held)
		return 0;
	if (!s->changed) {
		if (!lya_gate_matches(io, d, true)) {
			s->faulted = true;
			return -EIO;
		}
		s->held = false; /* Preserve inherited shared bypass vote. */
		return 0;
	}
	lya_gate_write(io, d, false);
	ret = lya_gate_wait(io, d, false);
	if (ret) {
		/* Keep parent/voltage references and try to restore a known on state. */
		lya_gate_write(io, d, true);
		if (lya_gate_wait(io, d, true))
			s->faulted = true;
		return ret;
	}
	s->held = false;
	s->changed = false;
	return 0;
}

struct lya_gate_dependencies {
	void *context;
	int (*parent_get)(void *context);
	void (*parent_put)(void *context);
	int (*voltage_get)(void *context);
	int (*voltage_put)(void *context);
};

struct lya_gate_lease {
	struct lya_gate_state gate;
	bool pin_held;
	bool voltage_held;
	bool poisoned;
};

/* The extra parent pin survives CCF's unconditional parent unwind on error. */
static inline int lya_gate_prepare(const struct lya_gate_io *io,
				   const struct lya_gate_desc *d,
				   const struct lya_gate_dependencies *dep,
				   struct lya_gate_lease *lease, bool needs_voltage)
{
	int ret;

	if (lease->poisoned)
		return -EIO;
	if (needs_voltage && !lease->voltage_held) {
		ret = dep->voltage_get(dep->context);
		if (ret)
			return ret;
		lease->voltage_held = true;
	}
	if (!lease->pin_held) {
		ret = dep->parent_get(dep->context);
		if (ret)
			goto release_voltage;
		lease->pin_held = true;
	}
	ret = lya_gate_on(io, d, &lease->gate);
	if (!ret || lease->gate.held || lease->gate.faulted)
		return ret;
	dep->parent_put(dep->context);
	lease->pin_held = false;
release_voltage:
	if (lease->voltage_held) {
		if (dep->voltage_put(dep->context))
			lease->poisoned = true;
		else
			lease->voltage_held = false;
	}
	return ret;
}

static inline int lya_gate_unprepare(const struct lya_gate_io *io,
				     const struct lya_gate_desc *d,
				     const struct lya_gate_dependencies *dep,
				     struct lya_gate_lease *lease)
{
	int ret = lya_gate_off(io, d, &lease->gate);

	if (ret)
		return ret;
	if (lease->voltage_held) {
		ret = dep->voltage_put(dep->context);
		if (ret) {
			lease->poisoned = true;
			return ret;
		}
		lease->voltage_held = false;
	}
	if (lease->pin_held) {
		dep->parent_put(dep->context);
		lease->pin_held = false;
	}
	return 0;
}

/* Read-only Kirin980 SCPPLLCTRL0/1 fields; direct divider values, 24-bit frac. */
static inline u64 lya_gates_pll_rate(u32 ctrl0, u32 ctrl1, u32 status, u64 oscillator)
{
	u32 ref = (ctrl0 >> 2) & 63;
	u32 fb = (ctrl0 >> 8) & 4095;
	u32 post1 = (ctrl0 >> 20) & 7;
	u32 post2 = (ctrl0 >> 23) & 7;
	u64 multiplier, denominator;

	if (oscillator != 38400000 || !ref || !fb || !post1 || !post2 ||
	    (ctrl0 & 3) != 1 || !(ctrl1 & (1U << 26)) || (status & 15) != 7)
		return 0;
	multiplier = (u64)fb << 24;
	if (!(ctrl1 & (1U << 24)))
		multiplier += ctrl1 & 0xffffff;
	denominator = (u64)ref * post1 * post2 << 24;
	return div64_u64(oscillator * multiplier, denominator);
}

#endif
