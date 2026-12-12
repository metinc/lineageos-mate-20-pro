/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <stdio.h>
#include "lya-gpu-power-core.h"

struct mock {
	u32 regs[16], mode, command;
	unsigned int sends, source, clears;
	bool timeout, bad_reply, locked;
};
static u32 rd(void *p, enum lya_uv_block block, unsigned int off)
{
	struct mock *m = p;
	assert(block == LYA_UV_IPC);
	if (off == LYA_UV_IPC_LOCK) return m->locked;
	assert(off >= LYA_GPU_MB && off < LYA_GPU_MB + 0x40);
	off -= LYA_GPU_MB;
	if (off == 0) return m->source;
	if (off == 0x10) return m->mode;
	return m->regs[off / 4];
}
static void wr(void *p, enum lya_uv_block block, unsigned int off, u32 v)
{
	struct mock *m = p;
	assert(block == LYA_UV_IPC);
	if (off == LYA_UV_IPC_LOCK) { assert(v == LYA_UV_IPC_KEY); return; }
	assert(off >= LYA_GPU_MB && off < LYA_GPU_MB + 0x40);
	off -= LYA_GPU_MB;
	if (off == 0) {
		assert(v == LYA_GPU_SRC);
		if (m->mode == LYA_UV_ACK) { m->mode = LYA_UV_IDLE; m->source = 0; }
		else m->source = v;
	} else if (off == 0x10) {
		assert(v == 0); /* manual acknowledgement */
	} else if (off == 0x1c) {
		assert(v == LYA_GPU_SRC && m->source == LYA_GPU_SRC);
		assert(m->regs[1] == LYA_GPU_DST);
		assert(m->regs[5] == ~(LYA_GPU_SRC | LYA_GPU_DST));
		m->sends++;
		m->command = m->regs[8];
		if (!m->timeout) {
			m->mode = LYA_UV_ACK;
			m->regs[8] = m->bad_reply ? 42 : m->command;
			m->regs[9] = 0;
		} else m->mode = 0x20;
	} else if (off == 0x18) {
		assert(v == LYA_GPU_SRC);
		m->clears++;
	} else m->regs[off / 4] = v;
}
static void delay(void *p, unsigned int min, unsigned int max)
{ (void)p; (void)min; (void)max; }
int main(void)
{
	struct mock m = { .mode = LYA_UV_IDLE };
	struct lya_uv_io io = { .context = &m, .read = rd, .write = wr, .delay = delay };
	struct lya_gpu_power_state state = {0};
	assert(!lya_gpu_power_request(&io, &state, true));
	assert(m.command == LYA_GPU_ENABLE && m.clears == 1 && !state.uncertain);
	assert(!lya_gpu_power_request(&io, &state, false));
	assert(m.command == LYA_GPU_DISABLE && m.clears == 2);
	m.bad_reply = true;
	assert(lya_gpu_power_request(&io, &state, true) == -EPROTO);
	assert(!state.uncertain && m.clears == 3);
	m.bad_reply = false; m.timeout = true;
	assert(lya_gpu_power_request(&io, &state, true) == -ETIMEDOUT);
	assert(state.uncertain && m.sends == 4);
	assert(lya_gpu_power_request(&io, &state, false) == -EIO && m.sends == 4);
	puts("mailbox 14 manual ACK, reply, timeout and retry checks passed");
	return 0;
}
