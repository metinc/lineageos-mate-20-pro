/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_GPU_POWER_CORE_H
#define LYA_GPU_POWER_CORE_H

#include "lya-usb-voltage-core.h"

/* Kirin980 IPC mailbox 14: GIC_2 source bit 1, LPM3 destination bit 3.
 * Called only with the IPC owner's mutex held. A timed-out request is never
 * retried: its late acknowledgement has no sequence number.
 */
#define LYA_GPU_MB (14U * 0x40U)
#define LYA_GPU_SRC 2U
#define LYA_GPU_DST 8U
#define LYA_GPU_ENABLE 0x00030004U
#define LYA_GPU_DISABLE 0x00030104U
#define LYA_GPU_STATE_MASK 0xf0U

struct lya_gpu_power_state {
	bool uncertain;
	u32 mode, response, status;
};

static inline u32 lya_gpu_read(const struct lya_uv_io *io, u32 reg)
{
	return io->read(io->context, LYA_UV_IPC, LYA_GPU_MB + reg);
}

static inline void lya_gpu_write(const struct lya_uv_io *io, u32 reg, u32 val)
{
	io->write(io->context, LYA_UV_IPC, LYA_GPU_MB + reg, val);
}

static inline int lya_gpu_power_request(const struct lya_uv_io *io,
		struct lya_gpu_power_state *state, bool enable)
{
	u32 command = enable ? LYA_GPU_ENABLE : LYA_GPU_DISABLE;
	unsigned int i;
	int result;

	if (state->uncertain)
		return -EIO;
	if ((lya_gpu_read(io, 0x10) & LYA_GPU_STATE_MASK) != LYA_UV_IDLE)
		return -EBUSY;
	for (i = 0; i < 3; i++) {
		io->write(io->context, LYA_UV_IPC, LYA_UV_IPC_LOCK, LYA_UV_IPC_KEY);
		if (!io->read(io->context, LYA_UV_IPC, LYA_UV_IPC_LOCK))
			break;
		io->delay(io->context, 10, 10);
	}
	if (i == 3)
		return -ETIMEDOUT;
	if ((lya_gpu_read(io, 0x10) & LYA_GPU_STATE_MASK) != LYA_UV_IDLE)
		return -EBUSY;
	lya_gpu_write(io, 0x00, LYA_GPU_SRC);
	if (lya_gpu_read(io, 0x00) != LYA_GPU_SRC)
		return -EBUSY;
	lya_gpu_write(io, 0x14, ~0U);
	lya_gpu_write(io, 0x14, ~(LYA_GPU_SRC | LYA_GPU_DST));
	lya_gpu_write(io, 0x04, LYA_GPU_DST);
	lya_gpu_write(io, 0x10, 0); /* manual response, not automatic ACK */
	lya_gpu_write(io, 0x20, command);
	lya_gpu_write(io, 0x24, 0);
	state->uncertain = true;
	lya_gpu_write(io, 0x1c, LYA_GPU_SRC);
	for (i = 0; i < 300; i++) {
		state->mode = lya_gpu_read(io, 0x10);
		if ((state->mode & LYA_GPU_STATE_MASK) == LYA_UV_ACK)
			break;
		if ((state->mode & LYA_GPU_STATE_MASK) == LYA_UV_IDLE)
			return -EIO;
		io->delay(io->context, 1000, 1500);
	}
	if (i == 300)
		return -ETIMEDOUT;
	if (lya_gpu_read(io, 0x00) != LYA_GPU_SRC)
		return -EBUSY;
	state->response = lya_gpu_read(io, 0x20);
	state->status = lya_gpu_read(io, 0x24);
	result = state->response == command && !(state->status >> 24) ? 0 : -EPROTO;
	for (i = 0; i < 8; i++)
		lya_gpu_write(io, 0x20 + 4 * i, 0);
	lya_gpu_write(io, 0x18, LYA_GPU_SRC);
	lya_gpu_write(io, 0x14, ~0U);
	lya_gpu_write(io, 0x00, LYA_GPU_SRC);
	if ((lya_gpu_read(io, 0x10) & LYA_GPU_STATE_MASK) != LYA_UV_IDLE)
		return -EIO;
	state->uncertain = false;
	return result;
}
#endif
