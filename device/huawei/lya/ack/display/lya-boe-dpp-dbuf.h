/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_BOE_DPP_DBUF_H
#define LYA_BOE_DPP_DBUF_H
#include "lya-boe-scanout.h"
/* V501 init_dpp/init_dbuf, installed 1440x3120 BOE, primary non-FPGA path.
 * Callbacks address the DSS base, not the LDI/DSC subwindow. The caller holds
 * commit/IRQ serialization and all clock/power references throughout. resources_ready()
 * must confirm those references and completed DMA drain before any MMIO.
 * This helper does not own clocks, reset hardware, clear gates or release BOs.
 */
struct lya_pipeline_io {
	void *ctx;
	unsigned int (*read)(void *, unsigned int);
	void (*write)(void *, unsigned int, unsigned int);
	int (*resources_ready)(void *);
};
struct lya_pipeline_state { unsigned int staged, faulted; };
struct lya_pipeline_field { unsigned int offset, value; };
static const struct lya_pipeline_field lya_boe_dpp_dbuf_fields[] = {
	{0x7000c, LYA_SCAN_SIZE}, {0x70010, (3119 << 16) | 1439},
	{0x6d000, LYA_SCAN_WIDTH * LYA_SCAN_HEIGHT}, {0x6d004, LYA_SCAN_LAST_X}, {0x6d008, 1},
	{0x6d018, 0x217f1c78}, {0x6d01c, 0}, {0x6d020, 0x217f227f},
	{0x6d024, 0}, {0x6d048, 0x1f0c1140}, {0x6d064, 0x0fcc07e6},
	{0x6d068, 0x1140}, {0x6d06c, 1}, {0x6d04c, 1},
	{0x6d0a8, 0xf00}, {0x6d0b4, 0xe},
};

static inline int lya_pipeline_guard(const struct lya_pipeline_io *io)
{
	if (!io || !io->read || !io->write || !io->resources_ready) return -EINVAL;
	return io->resources_ready(io->ctx);
}
static inline int lya_pipeline_view(const struct lya_pipeline_io *io,
				    unsigned int offset, unsigned int value)
{
	io->write(io->ctx, offset, (io->read(io->ctx, offset) & ~1U) | value);
	return (io->read(io->ctx, offset) & 1) == value ? 0 : -EIO;
}

static inline int lya_boe_dpp_dbuf_initialize(const struct lya_pipeline_io *io,
					    struct lya_pipeline_state *state)
{
	unsigned int i;
	int ret, dpp, dbuf;

	if (!state) return -EINVAL;
	if (state->faulted) return -EIO;
	if (state->staged) return -EBUSY;
	ret = lya_pipeline_guard(io);
	if (ret) return ret;
	if ((io->read(io->ctx, 0x7d024) & 1) ||
	    (io->read(io->ctx, 0x70000) & 1) ||
	    (io->read(io->ctx, 0x6d050) & 1)) return -EBUSY;
	/* An uncertain transaction keeps dependencies pinned until recovery. */
	state->staged = 1;
	ret = lya_pipeline_view(io, 0x70000, 1);
	if (!ret) ret = lya_pipeline_view(io, 0x6d050, 1);
	for (i = 0; !ret && i < sizeof(lya_boe_dpp_dbuf_fields) / sizeof(lya_boe_dpp_dbuf_fields[0]); i++) {
		const struct lya_pipeline_field *f = &lya_boe_dpp_dbuf_fields[i];
		io->write(io->ctx, f->offset, f->value);
		if (io->read(io->ctx, f->offset) != f->value) ret = -EIO;
	}
	/* Resource ownership is stable under the caller's serialization. Even
	 * readback failures restore active reads before returning a fault. */
	dpp = lya_pipeline_view(io, 0x70000, 0);
	dbuf = lya_pipeline_view(io, 0x6d050, 0);
	if (dpp || dbuf) ret = -EIO;
	if (ret) state->faulted = 1;
	return ret;
}

/* Call only after an ordered completed frame and DMA drain. Programming-bank
 * readbacks are not evidence of active hardware state or buffer retirement. */
static inline int lya_boe_dpp_dbuf_check_active(const struct lya_pipeline_io *io,
		struct lya_pipeline_state *state, unsigned int *bad_offset)
{
	unsigned int i;
	int ret;

	if (!state) return -EINVAL;
	if (state->faulted) return -EIO;
	if (!state->staged) return -EINVAL;
	ret = lya_pipeline_guard(io);
	if (ret) return ret;
	if ((io->read(io->ctx, 0x70000) & 1) || (io->read(io->ctx, 0x6d050) & 1)) {
		state->faulted = 1;
		return -EIO;
	}
	for (i = 0; i < sizeof(lya_boe_dpp_dbuf_fields) / sizeof(lya_boe_dpp_dbuf_fields[0]); i++) {
		const struct lya_pipeline_field *f = &lya_boe_dpp_dbuf_fields[i];
		if (io->read(io->ctx, f->offset) != f->value) {
			if (bad_offset) *bad_offset = f->offset;
			state->faulted = 1;
			return -EIO;
		}
	}
	state->staged = 0;
	return 0;
}
#endif
