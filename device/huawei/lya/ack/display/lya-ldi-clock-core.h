/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_LDI_CLOCK_CORE_H
#define LYA_LDI_CLOCK_CORE_H

#include <linux/errno.h>
#include <linux/types.h>

/* Experimental, unpublished transaction. Caller serializes all users of the
 * mux register, holds a validated PPLL2 reference and LDI voltage vote, stops
 * LDI and excludes its IRQ before entry. A status snapshot is not ownership.
 * The caller must retain dependencies whenever dirty is set, including errors.
 */
#define LYA_LDI_MUX_MASK 0x3c0U
#define LYA_LDI_DIV_MASK 0x03fU
#define LYA_LDI_PLL0_MUX 0x080U
#define LYA_LDI_PLL2_MUX 0x100U
#define LYA_LDI_DIV6 0x005U
#define LYA_LDI_MUX_WRITE_MASK (LYA_LDI_MUX_MASK << 16)

struct lya_ldi_clock_io {
	void *context;
	u32 (*read_mux)(void *context);
	void (*write_mux)(void *context, u32 value);
	bool (*ldi_stopped)(void *context);
	bool (*irq_gated)(void *context);
	bool (*voltage_held)(void *context);
	bool (*ppll0_ready)(void *context);
	bool (*ppll2_pinned_ready)(void *context);
};

struct lya_ldi_clock_state {
	bool dirty;
};

static inline bool lya_ldi_clock_ready(const struct lya_ldi_clock_io *io)
{
	return io && io->read_mux && io->write_mux && io->ldi_stopped &&
		io->irq_gated && io->voltage_held && io->ppll0_ready &&
		io->ppll2_pinned_ready;
}

static inline bool lya_ldi_clock_guard(const struct lya_ldi_clock_io *io)
{
	return io->ldi_stopped(io->context) && io->irq_gated(io->context) &&
		io->voltage_held(io->context) && io->ppll0_ready(io->context) &&
		io->ppll2_pinned_ready(io->context);
}

/* No dependency release occurs here. Uncertain writes leave dirty=true. */
static inline int lya_ldi_clock_select(const struct lya_ldi_clock_io *io,
		struct lya_ldi_clock_state *state)
{
	u32 before, after;

	if (!state || !lya_ldi_clock_ready(io))
		return -EINVAL;
	if (state->dirty)
		return -EBUSY;
	if (!lya_ldi_clock_guard(io))
		return -EAGAIN;
	before = io->read_mux(io->context);
	if ((before & (LYA_LDI_MUX_MASK | LYA_LDI_DIV_MASK)) !=
	    (LYA_LDI_PLL0_MUX | LYA_LDI_DIV6))
		return -EINVAL;
	/* Check dependencies again immediately before the only register write. */
	if (!lya_ldi_clock_guard(io) || io->read_mux(io->context) != before)
		return -EAGAIN;
	state->dirty = true;
	io->write_mux(io->context, LYA_LDI_MUX_WRITE_MASK | LYA_LDI_PLL2_MUX);
	after = io->read_mux(io->context);
	if ((after & (LYA_LDI_MUX_MASK | LYA_LDI_DIV_MASK)) !=
	    (LYA_LDI_PLL2_MUX | LYA_LDI_DIV6) ||
	    (after & ~(LYA_LDI_MUX_MASK | 0xffff0000U)) !=
	    (before & ~(LYA_LDI_MUX_MASK | 0xffff0000U)))
		return -EIO;
	return lya_ldi_clock_guard(io) ? 0 : -EIO;
}

/* Only restore the expected source with the same programming window held. */
static inline int lya_ldi_clock_restore(const struct lya_ldi_clock_io *io,
		struct lya_ldi_clock_state *state)
{
	u32 before, after;

	if (!state || !lya_ldi_clock_ready(io))
		return -EINVAL;
	if (!state->dirty)
		return 0;
	if (!io->ldi_stopped(io->context) || !io->irq_gated(io->context) ||
	    !io->ppll0_ready(io->context) || !io->voltage_held(io->context))
		return -EAGAIN;
	before = io->read_mux(io->context);
	if ((before & LYA_LDI_DIV_MASK) != LYA_LDI_DIV6 ||
	    ((before & LYA_LDI_MUX_MASK) != LYA_LDI_PLL2_MUX &&
	     (before & LYA_LDI_MUX_MASK) != LYA_LDI_PLL0_MUX))
		return -EIO;
	if ((before & LYA_LDI_MUX_MASK) == LYA_LDI_PLL2_MUX)
		io->write_mux(io->context, LYA_LDI_MUX_WRITE_MASK | LYA_LDI_PLL0_MUX);
	after = io->read_mux(io->context);
	if ((after & (LYA_LDI_MUX_MASK | LYA_LDI_DIV_MASK)) !=
	    (LYA_LDI_PLL0_MUX | LYA_LDI_DIV6) ||
	    (after & ~(LYA_LDI_MUX_MASK | 0xffff0000U)) !=
	    (before & ~(LYA_LDI_MUX_MASK | 0xffff0000U)))
		return -EIO;
	state->dirty = false;
	return 0;
}
#endif
