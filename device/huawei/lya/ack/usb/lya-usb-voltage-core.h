/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef _LYA_USB_VOLTAGE_CORE_H
#define _LYA_USB_VOLTAGE_CORE_H

#include <linux/errno.h>
#include <linux/types.h>

/* Exact selected LYA USB poll ID28 and HiIPCV230 mailbox13 contract. */
#define LYA_UV_STATUS 0x350
#define LYA_UV_VOTE 0x354
#define LYA_UV_MASK 0xc000U
#define LYA_UV_LEVEL3 0xc000U
#define LYA_CFC_UV_MASK 0xc00000U
#define LYA_LDI_UV_MASK 0x03000000U
#define LYA_LDI_UV_LEVEL1 0x01000000U
#define LYA_PERI_TEMPERATURE_INHIBIT 0x0c000000U
#define LYA_UV_IPC_LOCK 0xa00
#define LYA_UV_IPC_KEY 0x1acce551U
#define LYA_UV_MBOX (13U * 0x40)
#define LYA_UV_SRC (LYA_UV_MBOX + 0x00)
#define LYA_UV_DST (LYA_UV_MBOX + 0x04)
#define LYA_UV_MODE (LYA_UV_MBOX + 0x10)
#define LYA_UV_IMASK (LYA_UV_MBOX + 0x14)
#define LYA_UV_ICLR (LYA_UV_MBOX + 0x18)
#define LYA_UV_SEND (LYA_UV_MBOX + 0x1c)
#define LYA_UV_DATA (LYA_UV_MBOX + 0x20)
#define LYA_UV_IDLE 0x10U
#define LYA_UV_ACK 0x80U
#define LYA_UV_AP 1U
#define LYA_UV_LPM3 8U
#define LYA_UV_ACK_POLLS 3000U
#define LYA_UV_LEVEL_POLLS 400U

enum lya_uv_block { LYA_UV_PMCTRL, LYA_UV_IPC };

struct lya_uv_io {
	void *context;
	u32 (*read)(void *context, enum lya_uv_block block, unsigned int offset);
	void (*write)(void *context, enum lya_uv_block block, unsigned int offset, u32 value);
	int (*lock)(void *context);
	void (*unlock)(void *context);
	void (*delay)(void *context, unsigned int min_us, unsigned int max_us);
};

struct lya_uv_state {
	u32 saved;
	u32 owner_mask;
	bool dirty;
	int rollback_error;
};

/* No force-release of a pending transaction or another source's channel. */
static inline int lya_uv_ipc_ready(const struct lya_uv_io *io, bool sent)
{
	unsigned int i;
	u32 mode;

	for (i = 0; i < LYA_UV_ACK_POLLS; i++) {
		mode = io->read(io->context, LYA_UV_IPC, LYA_UV_MODE);
		if (mode & LYA_UV_IDLE)
			return sent ? -EIO : 0;
		if (io->read(io->context, LYA_UV_IPC, LYA_UV_SRC) != LYA_UV_AP)
			return -EBUSY;
		if (mode & LYA_UV_ACK) {
			/* Vendor refresh: mask all IRQs, write source to release. */
			io->write(io->context, LYA_UV_IPC, LYA_UV_IMASK, ~0U);
			io->write(io->context, LYA_UV_IPC, LYA_UV_SRC, LYA_UV_AP);
			return (io->read(io->context, LYA_UV_IPC, LYA_UV_MODE) & LYA_UV_IDLE) ?
				0 : -EIO;
		}
		io->delay(io->context, 100, 150);
	}
	return -ETIMEDOUT;
}

/* Serialized process context. Only the verified AVS request is transmitted. */
static inline int lya_uv_notify(const struct lya_uv_io *io)
{
	unsigned int i;
	int ret;

	for (i = 0; i < 3; i++) {
		io->write(io->context, LYA_UV_IPC, LYA_UV_IPC_LOCK, LYA_UV_IPC_KEY);
		if (!io->read(io->context, LYA_UV_IPC, LYA_UV_IPC_LOCK))
			break;
		io->delay(io->context, 10, 10);
	}
	if (i == 3)
		return -ETIMEDOUT;
	ret = lya_uv_ipc_ready(io, false);
	if (ret)
		return ret;
	for (i = 0; i < 10; i++) {
		if (io->read(io->context, LYA_UV_IPC, LYA_UV_MODE) & LYA_UV_IDLE) {
			io->write(io->context, LYA_UV_IPC, LYA_UV_SRC, LYA_UV_AP);
			if (io->read(io->context, LYA_UV_IPC, LYA_UV_SRC) == LYA_UV_AP)
				break;
		}
		io->delay(io->context, 10, 10);
	}
	if (i == 10)
		return -EBUSY;
	/* Auto ACK keeps the AP interrupt masked, matching vendor async sends. */
	io->write(io->context, LYA_UV_IPC, LYA_UV_IMASK, ~0U);
	io->write(io->context, LYA_UV_IPC, LYA_UV_IMASK, ~LYA_UV_LPM3);
	io->write(io->context, LYA_UV_IPC, LYA_UV_DST, LYA_UV_LPM3);
	io->write(io->context, LYA_UV_IPC, LYA_UV_MODE, 1);
	io->write(io->context, LYA_UV_IPC, LYA_UV_DATA, 0x000d0002);
	io->write(io->context, LYA_UV_IPC, LYA_UV_DATA + 4, 13);
	io->write(io->context, LYA_UV_IPC, LYA_UV_SEND, LYA_UV_AP);
	/* This ACK proves transport completion, not the requested voltage. */
	return lya_uv_ipc_ready(io, true);
}

/* Caller must have stopped USB leaf clocks before releasing a successful vote. */
static inline int lya_uv_field_stop(const struct lya_uv_io *io,
				    struct lya_uv_state *state, u32 mask)
{
	u32 value;
	int ret;

	if (!state->dirty)
		return 0;
	if ((mask != LYA_UV_MASK && mask != LYA_CFC_UV_MASK) ||
	    state->owner_mask != mask || (state->saved & ~mask))
		return -EINVAL;
	ret = io->lock(io->context);
	if (ret)
		return ret;
	value = io->read(io->context, LYA_UV_PMCTRL, LYA_UV_VOTE);
	if ((value & mask) == state->saved) {
		state->dirty = false;
		goto unlock;
	}
	if ((value & mask) != mask) {
		ret = -EAGAIN; /* Do not overwrite a changed owner's request. */
		goto unlock;
	}
	io->write(io->context, LYA_UV_PMCTRL, LYA_UV_VOTE,
		  (value & ~mask) | state->saved);
	value = io->read(io->context, LYA_UV_PMCTRL, LYA_UV_VOTE);
	if ((value & mask) != state->saved) {
		ret = -EIO;
		goto unlock;
	}
	state->dirty = false;
unlock:
	io->unlock(io->context);
	return ret;
}

static inline int lya_uv_field_start(const struct lya_uv_io *io,
		struct lya_uv_state *state, u32 mask, bool temperature_guard)
{
	u32 value;
	unsigned int i;
	int ret;

	if (mask != LYA_UV_MASK && mask != LYA_CFC_UV_MASK)
		return -EINVAL;
	if (state->dirty)
		return -EBUSY;
	state->rollback_error = 0;
	ret = io->lock(io->context);
	if (ret)
		return ret;
	if (temperature_guard &&
	    (io->read(io->context, LYA_UV_PMCTRL, LYA_UV_STATUS) & LYA_PERI_TEMPERATURE_INHIBIT)) {
		io->unlock(io->context);
		return -EPERM;
	}
	value = io->read(io->context, LYA_UV_PMCTRL, LYA_UV_VOTE);
	state->saved = value & mask;
	state->owner_mask = mask;
	state->dirty = true;
	io->write(io->context, LYA_UV_PMCTRL, LYA_UV_VOTE,
		  (value & ~mask) | mask);
	value = io->read(io->context, LYA_UV_PMCTRL, LYA_UV_VOTE);
	io->unlock(io->context);
	if ((value & mask) != mask) {
		ret = -EIO;
		goto restore;
	}
	value = io->read(io->context, LYA_UV_PMCTRL, LYA_UV_STATUS);
	if (((value >> 28) & 3) < 3) {
		ret = lya_uv_notify(io);
		if (ret)
			goto restore;
	}
	for (i = 0; i < LYA_UV_LEVEL_POLLS; i++) {
		value = io->read(io->context, LYA_UV_PMCTRL, LYA_UV_STATUS);
		if (temperature_guard && (value & LYA_PERI_TEMPERATURE_INHIBIT)) {
			ret = -EPERM;
			goto restore;
		}
		if (((value >> 28) & 3) == 3)
			return 0;
		io->delay(io->context, 150, 300);
	}
	ret = -ETIMEDOUT;
restore:
	state->rollback_error = lya_uv_field_stop(io, state, mask);
	return ret;
}

/* Fixed clients share a serialized owner/transport, never an ownership state. */
static inline int lya_uv_start(const struct lya_uv_io *io, struct lya_uv_state *state)
{
	return lya_uv_field_start(io, state, LYA_UV_MASK, false);
}

static inline int lya_uv_stop(const struct lya_uv_io *io, struct lya_uv_state *state)
{
	return lya_uv_field_stop(io, state, LYA_UV_MASK);
}

static inline int lya_cfc_uv_start(const struct lya_uv_io *io, struct lya_uv_state *state)
{
	return lya_uv_field_start(io, state, LYA_CFC_UV_MASK, true);
}

static inline int lya_cfc_uv_stop(const struct lya_uv_io *io, struct lya_uv_state *state)
{
	return lya_uv_field_stop(io, state, LYA_CFC_UV_MASK);
}

/* LDI0 poll ID33: 320 MHz needs level 1. Preserve a higher inherited vote.
 * This state is independent of USB and CFC and is serialized by their owner.
 */
struct lya_ldi_uv_state {
	u32 saved, requested;
	bool dirty;
	int rollback_error;
};

static inline int lya_ldi_uv_stop(const struct lya_uv_io *io,
		struct lya_ldi_uv_state *state)
{
	u32 value;
	int ret;

	if (!state->dirty)
		return 0;
	ret = io->lock(io->context);
	if (ret)
		return ret;
	value = io->read(io->context, LYA_UV_PMCTRL, LYA_UV_VOTE);
	if ((value & LYA_LDI_UV_MASK) == state->saved) {
		state->dirty = false;
	} else if ((value & LYA_LDI_UV_MASK) != state->requested) {
		ret = -EAGAIN;
	} else {
		io->write(io->context, LYA_UV_PMCTRL, LYA_UV_VOTE,
			  (value & ~LYA_LDI_UV_MASK) | state->saved);
		value = io->read(io->context, LYA_UV_PMCTRL, LYA_UV_VOTE);
		if ((value & LYA_LDI_UV_MASK) != state->saved)
			ret = -EIO;
		else
			state->dirty = false;
	}
	io->unlock(io->context);
	return ret;
}

static inline int lya_ldi_uv_start(const struct lya_uv_io *io,
		struct lya_ldi_uv_state *state)
{
	u32 value;
	unsigned int i;
	int ret;

	if (state->dirty)
		return -EBUSY;
	state->rollback_error = 0;
	ret = io->lock(io->context);
	if (ret)
		return ret;
	value = io->read(io->context, LYA_UV_PMCTRL, LYA_UV_VOTE);
	state->saved = value & LYA_LDI_UV_MASK;
	state->requested = state->saved > LYA_LDI_UV_LEVEL1 ?
		state->saved : LYA_LDI_UV_LEVEL1;
	state->dirty = true;
	if (state->saved != state->requested)
		io->write(io->context, LYA_UV_PMCTRL, LYA_UV_VOTE,
			  (value & ~LYA_LDI_UV_MASK) | state->requested);
	value = io->read(io->context, LYA_UV_PMCTRL, LYA_UV_VOTE);
	io->unlock(io->context);
	if ((value & LYA_LDI_UV_MASK) != state->requested) {
		ret = -EIO;
		goto restore;
	}
	if (((io->read(io->context, LYA_UV_PMCTRL, LYA_UV_STATUS) >> 28) & 3) < 1) {
		ret = lya_uv_notify(io);
		if (ret)
			goto restore;
	}
	for (i = 0; i < LYA_UV_LEVEL_POLLS; i++) {
		value = io->read(io->context, LYA_UV_PMCTRL, LYA_UV_STATUS);
		if (((value >> 28) & 3) >= 1)
			return 0;
		io->delay(io->context, 150, 300);
	}
	ret = -ETIMEDOUT;
restore:
	state->rollback_error = lya_ldi_uv_stop(io, state);
	return ret;
}

/* Measured fixed bank geometry; no invented lock-busting operation. */
static inline unsigned int lya_uv_lock_offset(unsigned int id)
{
	return (id < 32 ? 0x400 : 0x800) + ((id % 32) / 8) * 12;
}

static inline u32 lya_uv_lock_command(unsigned int id)
{
	return 3U << ((id % 8) * 4);
}

static inline bool lya_uv_lock_owned(unsigned int id, u32 status)
{
	return ((status >> ((id % 8) * 4)) & 15) == 3;
}

#endif
