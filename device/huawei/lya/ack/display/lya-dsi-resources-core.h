/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_DSI_RESOURCES_CORE_H
#define LYA_DSI_RESOURCES_CORE_H
/* Single DSI0 only. Register contract: installed EMUI9 DT + HarmonyOS4
 * CRGPERIPH header. Transition order: both Huawei v501 on/off paths.
 * transition_ready() proves exclusive DSI0 ownership, stopped/drained LDI, serialization
 * and held shared parent/voltage dependencies. clock_get/put operate the sole
 * CCF owner; adopt=1 explicitly claims the inherited leaf without gating it.
 * quiet() verifies packets disabled and PHY held reset while clocks are live.
 * On every fault, caller must retain parents/voltage and any uncertain leases.
 */
enum { LYA_DSI_REF, LYA_DSI_CFG, LYA_DSI_PCLK, LYA_DSI_CLOCK_COUNT };
struct lya_dsi_resource_io {
	void *ctx;
	unsigned int (*read_crg)(void *, unsigned int);
	void (*write_crg)(void *, unsigned int, unsigned int);
	int (*clock_get)(void *, unsigned int, int);
	int (*clock_put)(void *, unsigned int);
	int (*transition_ready)(void *);
	int (*quiet)(void *);
	void (*delay_us)(void *, unsigned int);
};
struct lya_dsi_resource_state {
	unsigned int held; /* includes a possibly acquired leaf after failure */
	unsigned int off, faulted;
};
struct lya_dsi_leaf { unsigned int latch, status, mask; };
static const struct lya_dsi_leaf lya_dsi_leaves[] = {
	{0x38, 0x3c, 1U << 29}, {0x38, 0x3c, 1U << 28},
	{0x58, 0x5c, 1U << 28},
};
static inline int lya_dsi_resource_guard(const struct lya_dsi_resource_io *io,
					struct lya_dsi_resource_state *state)
{
	if (!state || !io || !io->read_crg || !io->write_crg || !io->clock_get ||
	    !io->clock_put || !io->transition_ready || !io->quiet || !io->delay_us) return -EINVAL;
	if (state->faulted) return -EIO;
	return io->transition_ready(io->ctx);
}
static inline int lya_dsi_leaf_wait(const struct lya_dsi_resource_io *io,
				   unsigned int id, int on)
{
	const struct lya_dsi_leaf *f = &lya_dsi_leaves[id];
	unsigned int i;
	for (i = 0; i < 100; i++) {
		if (!!(io->read_crg(io->ctx, f->latch) & f->mask) == !!on &&
		    !!(io->read_crg(io->ctx, f->status) & f->mask) == !!on) return 0;
		io->delay_us(io->ctx, 1);
	}
	return -ETIMEDOUT;
}
static inline int lya_dsi_reset(const struct lya_dsi_resource_io *io, int asserted)
{
	unsigned int i;
	io->write_crg(io->ctx, asserted ? 0x84 : 0x88, 1U << 28);
	for (i = 0; i < 100; i++) {
		if (!!(io->read_crg(io->ctx, 0x8c) & (1U << 28)) == !!asserted) return 0;
		io->delay_us(io->ctx, 1);
	}
	return -ETIMEDOUT;
}

static inline int lya_dsi_resources_adopt(const struct lya_dsi_resource_io *io,
					 struct lya_dsi_resource_state *state)
{
	unsigned int i;
	int ret = lya_dsi_resource_guard(io, state);
	if (ret) return ret;
	if (state->held || state->off || (io->read_crg(io->ctx, 0x8c) & (1U << 28))) return -EBUSY;
	for (i = 0; i < LYA_DSI_CLOCK_COUNT; i++) {
		ret = lya_dsi_leaf_wait(io, i, 1);
		if (ret) return ret; /* still read-only */
	}
	ret = io->quiet(io->ctx);
	if (ret) return ret;
	for (i = 0; i < LYA_DSI_CLOCK_COUNT; i++) {
		state->held |= 1U << i;
		ret = io->clock_get(io->ctx, i, 1);
		if (!ret) ret = lya_dsi_leaf_wait(io, i, 1);
		if (ret) { state->faulted = 1; return ret; }
	}
	return 0;
}

static inline int lya_dsi_resources_off(const struct lya_dsi_resource_io *io,
				       struct lya_dsi_resource_state *state)
{
	unsigned int i;
	int ret = lya_dsi_resource_guard(io, state);
	if (ret) return ret;
	if (state->off || state->held != 7 || (io->read_crg(io->ctx, 0x8c) & (1U << 28))) return -EBUSY;
	for (i = 0; i < LYA_DSI_CLOCK_COUNT; i++) {
		ret = lya_dsi_leaf_wait(io, i, 1);
		if (ret) { state->faulted = 1; return ret; }
	}
	ret = io->quiet(io->ctx);
	if (ret) return ret;
	/* Huawei order is reference, configuration, then APB; only after PHY
	 * shutdown and drained DMA. Assert external reset after clock removal. */
	for (i = 0; i < LYA_DSI_CLOCK_COUNT; i++) {
		ret = io->clock_put(io->ctx, i);
		if (!ret) ret = lya_dsi_leaf_wait(io, i, 0);
		if (ret) { state->faulted = 1; return ret; }
		state->held &= ~(1U << i);
	}
	ret = lya_dsi_reset(io, 1);
	if (ret) { state->faulted = 1; return ret; }
	state->off = 1;
	return 0;
}

static inline int lya_dsi_resources_on(const struct lya_dsi_resource_io *io,
				      struct lya_dsi_resource_state *state)
{
	unsigned int i;
	int ret = lya_dsi_resource_guard(io, state);
	if (ret) return ret;
	if (!state->off || state->held || !(io->read_crg(io->ctx, 0x8c) & (1U << 28))) return -EBUSY;
	for (i = 0; i < LYA_DSI_CLOCK_COUNT; i++) {
		ret = lya_dsi_leaf_wait(io, i, 0);
		if (ret) { state->faulted = 1; return ret; }
	}
	/* Huawei deasserts the peripheral reset before enabling these leaves.
	 * Do not access DSI MMIO until APB is acquired and checked. */
	ret = lya_dsi_reset(io, 0);
	if (ret) { state->faulted = 1; return ret; }
	state->off = 0;
	for (i = 0; i < LYA_DSI_CLOCK_COUNT; i++) {
		state->held |= 1U << i;
		ret = io->clock_get(io->ctx, i, 0);
		if (!ret) ret = lya_dsi_leaf_wait(io, i, 1);
		if (ret) { state->faulted = 1; return ret; }
	}
	return 0;
}
#endif
