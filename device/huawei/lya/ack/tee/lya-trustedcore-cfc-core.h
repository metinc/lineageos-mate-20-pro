/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_TRUSTEDCORE_CFC_CORE_H
#define LYA_TRUSTEDCORE_CFC_CORE_H

#include <linux/errno.h>
#include <linux/types.h>

#define LYA_TC_CFC_TEXT_FN __attribute__((section(".cfc.text")))

/* Only the four Linux-managed components in the measured CPU0 path.
 * The TEE-owned TMC at ec036000 deliberately has no enum value or IO handle.
 */
enum lya_tc_cfc_block { LYA_TC_ETM, LYA_TC_CLUSTER_FUNNEL,
	LYA_TC_CLUSTER_ETF, LYA_TC_TOP_FUNNEL, LYA_TC_CFC_BLOCKS };

struct lya_tc_cfc_io {
	void *context;
	u32 (*read32)(void *, enum lya_tc_cfc_block, unsigned int);
	void (*write32)(void *, enum lya_tc_cfc_block, unsigned int, u32);
	void (*write64)(void *, enum lya_tc_cfc_block, unsigned int, u64);
	void (*sync_data)(void *);
	void (*sync_instruction)(void *);
	/* Must not sleep: called with the trace guard holding IRQs/preemption. */
	void (*relax)(void *);
	unsigned int poll_limit;
};

struct lya_tc_cfc_state {
	bool active;
	bool faulted;
};

static inline LYA_TC_CFC_TEXT_FN bool lya_tc_cfc_valid(const struct lya_tc_cfc_io *io)
{
	return io && io->read32 && io->write32 && io->write64 && io->sync_data &&
		io->sync_instruction && io->relax && io->poll_limit;
}

static inline LYA_TC_CFC_TEXT_FN void lya_tc_cfc_unlock(const struct lya_tc_cfc_io *io,
				    enum lya_tc_cfc_block block)
{
	io->write32(io->context, block, 0xfb0, 0xc5acce55);
	io->sync_data(io->context);
}

static inline LYA_TC_CFC_TEXT_FN void lya_tc_cfc_lock(const struct lya_tc_cfc_io *io,
				  enum lya_tc_cfc_block block)
{
	io->sync_data(io->context);
	io->write32(io->context, block, 0xfb0, 0);
}

static inline LYA_TC_CFC_TEXT_FN int lya_tc_cfc_wait(const struct lya_tc_cfc_io *io,
		enum lya_tc_cfc_block block, unsigned int reg, u32 mask, u32 value)
{
	unsigned int count;

	for (count = 0; count < io->poll_limit; ++count) {
		if ((io->read32(io->context, block, reg) & mask) == value)
			return 0;
		io->relax(io->context);
	}
	return -ETIMEDOUT;
}

static inline LYA_TC_CFC_TEXT_FN void lya_tc_cfc_funnel_start(const struct lya_tc_cfc_io *io,
					  enum lya_tc_cfc_block block)
{
	u32 value;

	lya_tc_cfc_unlock(io, block);
	value = io->read32(io->context, block, 0x000);
	/* The measured CPU0 path uses input port0 at both funnels. */
	value = (value & ~0xf00U) | 0x700U | 1U;
	io->write32(io->context, block, 0x000, value);
	lya_tc_cfc_lock(io, block);
}

static inline LYA_TC_CFC_TEXT_FN void lya_tc_cfc_etf_start(const struct lya_tc_cfc_io *io)
{
	lya_tc_cfc_unlock(io, LYA_TC_CLUSTER_ETF);
	io->write32(io->context, LYA_TC_CLUSTER_ETF, 0x028, 2);
	io->write32(io->context, LYA_TC_CLUSTER_ETF, 0x304, 3);
	io->write32(io->context, LYA_TC_CLUSTER_ETF, 0x034, 0);
	io->write32(io->context, LYA_TC_CLUSTER_ETF, 0x020, 1);
	lya_tc_cfc_lock(io, LYA_TC_CLUSTER_ETF);
}

static inline LYA_TC_CFC_TEXT_FN int lya_tc_cfc_etf_stop(const struct lya_tc_cfc_io *io)
{
	u32 value;
	int ret;

	lya_tc_cfc_unlock(io, LYA_TC_CLUSTER_ETF);
	value = io->read32(io->context, LYA_TC_CLUSTER_ETF, 0x304) | 0x1000;
	io->write32(io->context, LYA_TC_CLUSTER_ETF, 0x304, value);
	io->write32(io->context, LYA_TC_CLUSTER_ETF, 0x304, value | 0x40);
	ret = lya_tc_cfc_wait(io, LYA_TC_CLUSTER_ETF, 0x304, 0x40, 0);
	if (!ret)
		ret = lya_tc_cfc_wait(io, LYA_TC_CLUSTER_ETF, 0x00c, 4, 4);
	/* Match the reference only after successful flush. A failed FIFO must
	 * remain powered and the caller must stop using the trace transport.
	 */
	if (!ret)
		io->write32(io->context, LYA_TC_CLUSTER_ETF, 0x020, 0);
	lya_tc_cfc_lock(io, LYA_TC_CLUSTER_ETF);
	return ret;
}

static inline LYA_TC_CFC_TEXT_FN int lya_tc_cfc_etm_stop(const struct lya_tc_cfc_io *io)
{
	u32 control;
	int ret;

	lya_tc_cfc_unlock(io, LYA_TC_ETM);
	io->write32(io->context, LYA_TC_ETM, 0x300, 0);
	io->sync_instruction(io->context);
	control = io->read32(io->context, LYA_TC_ETM, 0x004) & ~1U;
	io->sync_data(io->context);
	io->sync_instruction(io->context);
	io->write32(io->context, LYA_TC_ETM, 0x004, control);
	ret = lya_tc_cfc_wait(io, LYA_TC_ETM, 0x00c, 1, 1);
	lya_tc_cfc_lock(io, LYA_TC_ETM);
	return ret;
}

static inline LYA_TC_CFC_TEXT_FN int lya_tc_cfc_etm_start(const struct lya_tc_cfc_io *io,
					 u64 begin, u64 end)
{
	u32 status;
	int ret = 0;

	lya_tc_cfc_unlock(io, LYA_TC_ETM);
	io->write32(io->context, LYA_TC_ETM, 0x300, 0);
	io->sync_instruction(io->context);
	status = io->read32(io->context, LYA_TC_ETM, 0x00c);
	if (!(status & 1)) {
		io->write32(io->context, LYA_TC_ETM, 0x004, 0);
		ret = lya_tc_cfc_wait(io, LYA_TC_ETM, 0x00c, 1, 1);
		if (ret)
			goto out;
		status = io->read32(io->context, LYA_TC_ETM, 0x00c);
	}
	if (!(status & 1)) {
		ret = -ETIMEDOUT;
		goto out;
	}
	io->write32(io->context, LYA_TC_ETM, 0x010, 0x49);
	io->write32(io->context, LYA_TC_ETM, 0x020, 0);
	io->write32(io->context, LYA_TC_ETM, 0x024, 0);
	io->write32(io->context, LYA_TC_ETM, 0x02c, 0);
	io->write32(io->context, LYA_TC_ETM, 0x034, 0);
	io->write32(io->context, LYA_TC_ETM, 0x040, 1); /* CPU0 trace ID */
	io->write32(io->context, LYA_TC_ETM, 0x030, 0);
	io->write32(io->context, LYA_TC_ETM, 0x080, 0x5b0201);
	io->write64(io->context, LYA_TC_ETM, 0x400, begin);
	io->write64(io->context, LYA_TC_ETM, 0x480, 0);
	io->write64(io->context, LYA_TC_ETM, 0x408, end - 1);
	io->write64(io->context, LYA_TC_ETM, 0x488, 0);
	io->write32(io->context, LYA_TC_ETM, 0x03c, 0x101);
	io->write32(io->context, LYA_TC_ETM, 0x084, 1);
	io->write32(io->context, LYA_TC_ETM, 0x088, 0);
	io->write32(io->context, LYA_TC_ETM, 0x004, 1);
	ret = lya_tc_cfc_wait(io, LYA_TC_ETM, 0x00c, 1, 0);
out:
	lya_tc_cfc_lock(io, LYA_TC_ETM);
	return ret;
}

/* Caller holds prepared clocks, CPU0 affinity and the IRQ/preemption guard.
 * The start/end functions never touch the firmware-owned terminal TMC.
 */
static inline LYA_TC_CFC_TEXT_FN int lya_tc_cfc_start(const struct lya_tc_cfc_io *io,
		struct lya_tc_cfc_state *state, u64 begin, u64 end)
{
	int ret;

	if (!state || !lya_tc_cfc_valid(io) || !begin || end <= begin ||
	    ((begin | end) & 3))
		return -EINVAL;
	if (state->faulted)
		return -EIO;
	if (state->active)
		return -EBUSY;
	lya_tc_cfc_funnel_start(io, LYA_TC_TOP_FUNNEL);
	lya_tc_cfc_etf_start(io);
	lya_tc_cfc_funnel_start(io, LYA_TC_CLUSTER_FUNNEL);
	ret = lya_tc_cfc_etm_start(io, begin, end);
	if (ret) {
		/* An unproven ETM stop must not be followed by a downstream flush. */
		if (!lya_tc_cfc_etm_stop(io))
			lya_tc_cfc_etf_stop(io);
		state->faulted = true;
		return ret;
	}
	state->active = true;
	return 0;
}

static inline LYA_TC_CFC_TEXT_FN int lya_tc_cfc_stop(const struct lya_tc_cfc_io *io,
				struct lya_tc_cfc_state *state)
{
	int ret;

	if (!state || !lya_tc_cfc_valid(io))
		return -EINVAL;
	if (state->faulted)
		return -EIO;
	if (!state->active)
		return -EINVAL;
	ret = lya_tc_cfc_etm_stop(io);
	if (!ret)
		ret = lya_tc_cfc_etf_stop(io);
	state->active = false;
	if (ret)
		state->faulted = true;
	return ret;
}

#endif
