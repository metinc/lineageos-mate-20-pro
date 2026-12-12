/* SPDX-License-Identifier: GPL-2.0-only */
/* Reuse the real USB fault fixture; exercise independent ownership states. */
#define main original_usb_main
#include "lya-usb-voltage-test.c"
#undef main

int main(void)
{
	unsigned int interleavings = 0, failures = 0;
	for (unsigned int usb = 0; usb < 4; ++usb)
		for (unsigned int cfc = 0; cfc < 4; ++cfc)
			for (unsigned int reverse = 0; reverse < 2; ++reverse)
			for (unsigned int acquire_reverse = 0; acquire_reverse < 2; ++acquire_reverse) {
				struct mock m;
				struct lya_uv_io io = setup(&m);
				struct lya_uv_state u = { 0 }, c = { 0 };
				m.vote = (0xa55a1234 & ~(LYA_UV_MASK | LYA_CFC_UV_MASK)) |
					(usb << 14) | (cfc << 22);
				m.status = 3U << 28;
				u32 initial = m.vote;
				if (acquire_reverse) {
					assert(lya_cfc_uv_start(&io, &c) == 0);
					assert(lya_uv_start(&io, &u) == 0);
				} else {
					assert(lya_uv_start(&io, &u) == 0);
					assert(lya_cfc_uv_start(&io, &c) == 0);
				}
				assert((m.vote & (LYA_UV_MASK | LYA_CFC_UV_MASK)) == (LYA_UV_MASK | LYA_CFC_UV_MASK));
				assert((m.vote & ~(LYA_UV_MASK | LYA_CFC_UV_MASK)) == (initial & ~(LYA_UV_MASK | LYA_CFC_UV_MASK)));
				unsigned int writes = m.writes;
				assert(lya_uv_stop(&io, &c) == -EINVAL);
				assert(lya_cfc_uv_stop(&io, &u) == -EINVAL);
				assert(m.writes == writes);
				if (reverse) {
					assert(lya_uv_stop(&io, &u) == 0);
					assert((m.vote & LYA_CFC_UV_MASK) == LYA_CFC_UV_MASK);
					assert(lya_cfc_uv_stop(&io, &c) == 0);
				} else {
					assert(lya_cfc_uv_stop(&io, &c) == 0);
					assert((m.vote & LYA_UV_MASK) == LYA_UV_MASK);
					assert(lya_uv_stop(&io, &u) == 0);
				}
				assert(m.vote == initial && !u.dirty && !c.dirty && !m.locked);
				++interleavings;
			}
	/* Successful cold request must use the original mailbox and preserve USB. */
	{
		struct mock m;
		struct lya_uv_io io = setup(&m);
		struct lya_uv_state c = { 0 };
		u32 before = m.vote;
		assert(lya_cfc_uv_start(&io, &c) == 0 && m.sends == 1);
		assert((m.vote & ~LYA_CFC_UV_MASK) == (before & ~LYA_CFC_UV_MASK));
		assert(lya_cfc_uv_stop(&io, &c) == 0 && m.vote == before);
	}
	for (unsigned int flag = 1; flag < 4; ++flag) {
		struct mock m;
		struct lya_uv_io io = setup(&m);
		struct lya_uv_state c = { 0 };
		m.status = (3U << 28) | (flag << 26);
		u32 before = m.vote;
		assert(lya_cfc_uv_start(&io, &c) == -EPERM);
		assert(m.vote == before && !c.dirty && !m.writes && !m.locked);
		++failures;
	}
	for (unsigned int failure = 0; failure < 5; ++failure) {
		struct mock m;
		struct lya_uv_io io = setup(&m);
		struct lya_uv_state c = { 0 };
		u32 before = m.vote;
		if (failure == 0) m.fail_lock = 1;
		if (failure == 1) m.ignore_pm_write = 1;
		if (failure == 2) m.deny_claim = true;
		if (failure == 3) m.never_ack = true;
		if (failure == 4) m.no_voltage = true;
		assert(lya_cfc_uv_start(&io, &c) < 0);
		assert(m.vote == before && !c.dirty && !m.locked);
		++failures;
	}
	printf("CFC_VOLTAGE_PASS interleavings=%u fault_cases=%u\n",interleavings,failures);
	return 0;
}
