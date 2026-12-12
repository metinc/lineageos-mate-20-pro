/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_VIVOBUS_DVFS_CORE_H
#define LYA_VIVOBUS_DVFS_CORE_H
#include "lya-usb-voltage-core.h"
/* Installed clk_vivobus uses the shared DVFS command12. Unlike AVS command13,
 * both Huawei clock drivers require a MANUAL_ACK synchronous transaction.
 * The sole IPC owner serializes this with AVS; no hardware spinlock is held
 * while waiting. This lifetime pin never sends the shared disable command.
 */
struct lya_vivobus_dvfs_state { bool pinned, faulted, sent; };
static inline int lya_vivobus_dvfs_pin_core(const struct lya_uv_io *io,
					 struct lya_vivobus_dvfs_state *s)
{
	unsigned int i;
	int ret;
	u32 mode;
	if (!io || !s || !io->read || !io->write || !io->delay) return -EINVAL;
	if (s->faulted) return -EIO;
	if (s->pinned) return 0;
	for (i = 0; i < 3; i++) {
		io->write(io->context, LYA_UV_IPC, LYA_UV_IPC_LOCK, LYA_UV_IPC_KEY);
		if (!io->read(io->context, LYA_UV_IPC, LYA_UV_IPC_LOCK)) break;
		io->delay(io->context, 10, 10);
	}
	if (i == 3) return -ETIMEDOUT;
	ret = lya_uv_ipc_ready(io, false);
	if (ret) return ret;
	for (i = 0; i < 10; i++) {
		if (io->read(io->context, LYA_UV_IPC, LYA_UV_MODE) & LYA_UV_IDLE) {
			io->write(io->context, LYA_UV_IPC, LYA_UV_SRC, LYA_UV_AP);
			if (io->read(io->context, LYA_UV_IPC, LYA_UV_SRC) == LYA_UV_AP) break;
		}
		io->delay(io->context, 10, 10);
	}
	if (i == 10) return -EBUSY;
	/* Poll ACK state with the AP interrupt masked: this owner has no IRQ
	 * handler. Destination notification remains enabled. Manual ACK is a
	 * firmware response, not the hardware's automatic receipt ACK.
	 */
	io->write(io->context, LYA_UV_IPC, LYA_UV_IMASK, ~0U);
	io->write(io->context, LYA_UV_IPC, LYA_UV_IMASK, ~LYA_UV_LPM3);
	io->write(io->context, LYA_UV_IPC, LYA_UV_DST, LYA_UV_LPM3);
	io->write(io->context, LYA_UV_IPC, LYA_UV_MODE, 0);
	io->write(io->context, LYA_UV_IPC, LYA_UV_DATA, 0x000d0002);
	io->write(io->context, LYA_UV_IPC, LYA_UV_DATA + 4, 12);
	s->sent = true;
	io->write(io->context, LYA_UV_IPC, LYA_UV_SEND, LYA_UV_AP);
	for (i = 0; i < LYA_UV_ACK_POLLS; i++) {
		mode = io->read(io->context, LYA_UV_IPC, LYA_UV_MODE);
		if (io->read(io->context, LYA_UV_IPC, LYA_UV_SRC) != LYA_UV_AP ||
		    (mode & LYA_UV_IDLE)) break;
		if (mode & LYA_UV_ACK) {
			io->write(io->context, LYA_UV_IPC, LYA_UV_IMASK, ~0U);
			io->write(io->context, LYA_UV_IPC, LYA_UV_ICLR, LYA_UV_AP);
			io->write(io->context, LYA_UV_IPC, LYA_UV_SRC, LYA_UV_AP);
			if (io->read(io->context, LYA_UV_IPC, LYA_UV_MODE) & LYA_UV_IDLE) {
				s->pinned = true;
				return 0;
			}
			break;
		}
		io->delay(io->context, 100, 150);
	}
	/* Never retransmit or send disable after uncertain delivery. */
	s->faulted = true;
	return i == LYA_UV_ACK_POLLS ? -ETIMEDOUT : -EIO;
}
#endif
