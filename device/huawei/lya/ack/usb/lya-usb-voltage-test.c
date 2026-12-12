/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <stdio.h>
#include <string.h>

#include "lya-usb-voltage-core.h"

static unsigned int checks;
static unsigned int cases;
#define CHECK(x) do { checks++; assert(x); } while (0)

struct mock {
	u32 vote, status, mode, src, mask, dst, data[2];
	unsigned int locks, unlocks, delays, writes, pm_writes, sends;
	unsigned int ack_reads, claim_attempts, release_attempts, unlock_attempts;
	unsigned int fail_lock, ignore_pm_write, raise_after_delay;
	u32 other_vote;
	bool locked, unlock_failure, deny_claim, never_ack, no_voltage;
	bool idle_after_send, release_stuck, alter_vote, alter_neighbors;
};

static u32 mock_read(void *context, enum lya_uv_block block, unsigned int offset)
{
	struct mock *m = context;

	if (block == LYA_UV_PMCTRL) {
		if (offset == LYA_UV_VOTE) {
			CHECK(m->locked);
			return m->vote;
		}
		CHECK(offset == LYA_UV_STATUS);
		return m->status;
	}
	CHECK(block == LYA_UV_IPC && !m->locked);
	switch (offset) {
	case LYA_UV_IPC_LOCK: return m->unlock_failure ? 1 : 0;
	case LYA_UV_SRC: return m->src;
	case LYA_UV_MODE:
		if ((m->mode & 0x40) && m->sends && !m->never_ack) {
			if (++m->ack_reads == 3) {
				m->mode = LYA_UV_ACK;
				if (!m->no_voltage)
					m->status = 3U << 28;
			}
		}
		return m->mode;
	default: CHECK(false); return 0;
	}
}

static void mock_write(void *context, enum lya_uv_block block,
		       unsigned int offset, u32 value)
{
	struct mock *m = context;

	m->writes++;
	if (block == LYA_UV_PMCTRL) {
		CHECK(m->locked && offset == LYA_UV_VOTE);
		if (++m->pm_writes != m->ignore_pm_write)
			m->vote = value;
		return;
	}
	CHECK(block == LYA_UV_IPC && !m->locked);
	switch (offset) {
	case LYA_UV_IPC_LOCK:
		CHECK(value == LYA_UV_IPC_KEY);
		m->unlock_attempts++;
		break;
	case LYA_UV_SRC:
		CHECK(value == LYA_UV_AP);
		if (m->mode & LYA_UV_IDLE) {
			m->claim_attempts++;
			if (!m->deny_claim) {
				m->src = value;
				m->mode = 0x20;
			}
		} else {
			CHECK(m->mode & LYA_UV_ACK); /* Never force pending source. */
			m->release_attempts++;
			if (!m->release_stuck)
				m->mode = LYA_UV_IDLE;
		}
		break;
	case LYA_UV_IMASK: m->mask = value; break;
	case LYA_UV_DST: m->dst = value; break;
	case LYA_UV_MODE:
		CHECK(m->mode == 0x20 && value == 1);
		m->mode |= value;
		break;
	case LYA_UV_DATA: m->data[0] = value; break;
	case LYA_UV_DATA + 4: m->data[1] = value; break;
	case LYA_UV_SEND:
		CHECK(value == LYA_UV_AP && m->src == LYA_UV_AP);
		CHECK(m->mask == ~LYA_UV_LPM3 && m->dst == LYA_UV_LPM3);
		CHECK(m->data[0] == 0xd0002 && m->data[1] == 13);
		m->sends++;
		m->mode = m->idle_after_send ? LYA_UV_IDLE : 0x40;
		break;
	default: CHECK(false);
	}
}

static int mock_lock(void *context)
{
	struct mock *m = context;

	CHECK(!m->locked);
	if (++m->locks == m->fail_lock)
		return -ETIMEDOUT;
	m->locked = true;
	return 0;
}

static void mock_unlock(void *context)
{
	struct mock *m = context;

	CHECK(m->locked);
	m->locked = false;
	m->unlocks++;
}

static void mock_delay(void *context, unsigned int min_us, unsigned int max_us)
{
	struct mock *m = context;

	CHECK(!m->locked && min_us && min_us <= max_us && max_us <= 300);
	m->delays++;
	if (m->alter_neighbors)
		m->vote ^= 0x80000001U;
	if (m->alter_vote)
		m->vote = (m->vote & ~LYA_UV_MASK) | m->other_vote;
	if (m->raise_after_delay == m->delays)
		m->status = 3U << 28;
}

static struct lya_uv_io setup(struct mock *m)
{
	cases++;
	memset(m, 0, sizeof(*m));
	m->vote = 0x55aa0001;
	m->mode = LYA_UV_IDLE;
	return (struct lya_uv_io) {
		.context = m, .read = mock_read, .write = mock_write,
		.lock = mock_lock, .unlock = mock_unlock, .delay = mock_delay,
	};
}

static void successful_transactions(void)
{
	unsigned int initial, level;
	struct mock m;
	struct lya_uv_io io;
	struct lya_uv_state state;
	u32 before;

	for (initial = 0; initial < 4; initial++) {
		for (level = 0; level < 4; level++) {
			io = setup(&m);
			state = (struct lya_uv_state) { 0 };
			m.vote |= initial << 14;
			before = m.vote;
			m.status = level << 28;
			CHECK(lya_uv_start(&io, &state) == 0);
			CHECK(state.dirty && !state.rollback_error);
			CHECK(state.saved == initial << 14);
			CHECK((m.vote & LYA_UV_MASK) == LYA_UV_LEVEL3);
			CHECK((m.vote & ~LYA_UV_MASK) == (before & ~LYA_UV_MASK));
			CHECK(m.sends == (level < 3));
			CHECK(lya_uv_start(&io, &state) == -EBUSY);
			CHECK(lya_uv_stop(&io, &state) == 0);
			CHECK(m.vote == before && !state.dirty && !m.locked);
			CHECK(lya_uv_stop(&io, &state) == 0);
			CHECK(m.locks == m.unlocks);
		}
	}
	/* A completed inherited AP command is released before our fresh request. */
	io = setup(&m);
	state = (struct lya_uv_state) { 0 };
	m.mode = LYA_UV_ACK;
	m.src = LYA_UV_AP;
	CHECK(lya_uv_start(&io, &state) == 0);
	CHECK(m.release_attempts == 2 && m.claim_attempts == 1);
	CHECK(lya_uv_stop(&io, &state) == 0);
	/* Transport ACK alone is insufficient; independently wait for the level. */
	io = setup(&m);
	state = (struct lya_uv_state) { 0 };
	m.no_voltage = true;
	m.raise_after_delay = 9;
	CHECK(lya_uv_start(&io, &state) == 0 && m.delays == 9);
	CHECK(lya_uv_stop(&io, &state) == 0);
}

static void failures(void)
{
	struct mock m;
	struct lya_uv_io io;
	struct lya_uv_state state;
	u32 before;
	unsigned int test;
	int expected;

	for (test = 0; test < 10; test++) {
		io = setup(&m);
		state = (struct lya_uv_state) { 0 };
		before = m.vote;
		expected = -ETIMEDOUT;
		switch (test) {
		case 0: m.fail_lock = 1; break;
		case 1: m.unlock_failure = true; break;
		case 2: m.deny_claim = true; expected = -EBUSY; break;
		case 3: m.mode = 0x40; m.src = 2; expected = -EBUSY; break;
		case 4: m.mode = 0x40; m.src = 1; break;
		case 5: m.never_ack = true; break;
		case 6: m.no_voltage = true; break;
		case 7: m.idle_after_send = true; expected = -EIO; break;
		case 8: m.release_stuck = true; expected = -EIO; break;
		case 9: m.ignore_pm_write = 1; expected = -EIO; break;
		}
		CHECK(lya_uv_start(&io, &state) == expected);
		CHECK(!state.dirty && !state.rollback_error);
		CHECK(m.vote == before && !m.locked);
		CHECK(m.delays <= LYA_UV_ACK_POLLS + LYA_UV_LEVEL_POLLS);
		if (test == 0)
			CHECK(!m.writes && !m.unlocks);
		if (test == 1)
			CHECK(m.unlock_attempts == 3 && !m.sends);
		if (test == 2)
			CHECK(m.claim_attempts == 10 && !m.sends);
		if (test == 3 || test == 4)
			CHECK(!m.sends && !m.release_attempts);
		if (test == 5)
			CHECK(m.sends == 1 && !m.release_attempts);
	}
	/* A rollback lock error stays visible and can be explicitly retried. */
	io = setup(&m);
	state = (struct lya_uv_state) { 0 };
	m.no_voltage = true;
	m.fail_lock = 2;
	CHECK(lya_uv_start(&io, &state) == -ETIMEDOUT);
	CHECK(state.dirty && state.rollback_error == -ETIMEDOUT);
	CHECK(lya_uv_start(&io, &state) == -EBUSY);
	CHECK(lya_uv_stop(&io, &state) == 0 && !state.dirty);
	/* Failed restore writes are not reported as restored. */
	io = setup(&m);
	state = (struct lya_uv_state) { 0 };
	m.no_voltage = true;
	m.ignore_pm_write = 2;
	CHECK(lya_uv_start(&io, &state) == -ETIMEDOUT);
	CHECK(state.dirty && state.rollback_error == -EIO);
	CHECK(lya_uv_stop(&io, &state) == 0 && !state.dirty);
	/* Preserve neighbors changed by other clients while waiting. */
	io = setup(&m);
	state = (struct lya_uv_state) { 0 };
	m.alter_neighbors = true;
	CHECK(lya_uv_start(&io, &state) == 0);
	before = m.vote & ~LYA_UV_MASK;
	CHECK(lya_uv_stop(&io, &state) == 0);
	CHECK((m.vote & ~LYA_UV_MASK) == before);
	/* Refuse to clobber a competing writer of the USB field itself. */
	io = setup(&m);
	state = (struct lya_uv_state) { 0 };
	m.alter_vote = true;
	m.other_vote = 1U << 14;
	m.no_voltage = true;
	CHECK(lya_uv_start(&io, &state) == -ETIMEDOUT);
	CHECK(state.dirty && state.rollback_error == -EAGAIN);
	CHECK((m.vote & LYA_UV_MASK) == m.other_vote);
}

static void lock_geometry(void)
{
	static const unsigned int offsets[] = {
		0x400, 0x40c, 0x418, 0x424, 0x800, 0x80c, 0x818, 0x824
	};
	unsigned int id, owner;
	u32 neighbors;

	for (id = 0; id < 64; id++) {
		CHECK(lya_uv_lock_offset(id) == offsets[id / 8]);
		CHECK(lya_uv_lock_command(id) == 3U << (id % 8 * 4));
		neighbors = ~(15U << (id % 8 * 4));
		for (owner = 0; owner < 16; owner++)
			CHECK(lya_uv_lock_owned(id, neighbors | owner << (id % 8 * 4)) == (owner == 3));
	}
	CHECK(lya_uv_lock_offset(9) == 0x40c && lya_uv_lock_command(9) == 0x30);
	CHECK(lya_uv_lock_offset(19) == 0x418 && lya_uv_lock_command(19) == 0x3000);
}

int main(void)
{
	successful_transactions();
	failures();
	lock_geometry();
	printf("{\"status\":\"passed\",\"assertions\":%u,\"transaction_cases\":%u,"
	       "\"lock_ids\":64,\"lock_owner_values\":16}\n", checks, cases);
	return 0;
}
