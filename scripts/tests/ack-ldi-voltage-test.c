/* SPDX-License-Identifier: GPL-2.0-only */
/* Exercise the production voltage transaction with the existing fault fixture. */
#define main original_usb_main
#include "lya-usb-voltage-test.c"
#undef main

int main(void)
{
	unsigned int cases_tested = 0;
	for (unsigned int old = 0; old < 4; old++)
		for (unsigned int level = 0; level < 4; level++) {
			struct mock m;
			struct lya_uv_io io = setup(&m);
			struct lya_ldi_uv_state state = { 0 };
			m.vote = (m.vote & ~LYA_LDI_UV_MASK) | (old << 24);
			m.status = level << 28;
			u32 before = m.vote;
			assert(lya_ldi_uv_start(&io, &state) == 0);
			assert(state.dirty && state.saved == (old << 24));
			assert((m.vote & LYA_LDI_UV_MASK) == ((old ? old : 1U) << 24));
			assert((m.vote & ~LYA_LDI_UV_MASK) == (before & ~LYA_LDI_UV_MASK));
			assert(m.sends == (level == 0));
			assert(lya_ldi_uv_start(&io, &state) == -EBUSY);
			assert(lya_ldi_uv_stop(&io, &state) == 0);
			assert(m.vote == before && !state.dirty && !m.locked);
			cases_tested++;
		}
	for (unsigned int failure = 0; failure < 5; failure++) {
		struct mock m;
		struct lya_uv_io io = setup(&m);
		struct lya_ldi_uv_state state = { 0 };
		m.vote &= ~LYA_LDI_UV_MASK;
		u32 before = m.vote;
		if (failure == 0) m.fail_lock = 1;
		if (failure == 1) m.ignore_pm_write = 1;
		if (failure == 2) m.deny_claim = true;
		if (failure == 3) m.never_ack = true;
		if (failure == 4) m.no_voltage = true;
		assert(lya_ldi_uv_start(&io, &state) < 0);
		assert(m.vote == before && !state.dirty && !m.locked);
		cases_tested++;
	}
	{
		struct mock m;
		struct lya_uv_io io = setup(&m);
		struct lya_ldi_uv_state state = { 0 };
		m.vote &= ~LYA_LDI_UV_MASK;
		m.status = 1U << 28;
		assert(lya_ldi_uv_start(&io, &state) == 0);
		m.vote = (m.vote & ~LYA_LDI_UV_MASK) | (2U << 24);
		unsigned int writes = m.writes;
		assert(lya_ldi_uv_stop(&io, &state) == -EAGAIN);
		assert(state.dirty && writes == m.writes && !m.locked);
		cases_tested++;
	}
	/* Independent clients may acquire and release in different orders. */
	{
		struct mock m;
		struct lya_uv_io io = setup(&m);
		struct lya_uv_state usb = { 0 }, cfc = { 0 };
		struct lya_ldi_uv_state ldi = { 0 };
		u32 before = m.vote;
		m.status = 3U << 28;
		assert(lya_uv_start(&io, &usb) == 0);
		assert(lya_ldi_uv_start(&io, &ldi) == 0);
		assert(lya_cfc_uv_start(&io, &cfc) == 0);
		assert(lya_uv_stop(&io, &usb) == 0);
		assert((m.vote & LYA_LDI_UV_MASK) >= LYA_LDI_UV_LEVEL1);
		assert((m.vote & LYA_CFC_UV_MASK) == LYA_CFC_UV_MASK);
		assert(lya_ldi_uv_stop(&io, &ldi) == 0);
		assert((m.vote & LYA_CFC_UV_MASK) == LYA_CFC_UV_MASK);
		assert(lya_cfc_uv_stop(&io, &cfc) == 0);
		assert(m.vote == before && !m.locked);
		cases_tested++;
	}
	printf("LDI_VOLTAGE_HOST_PASS cases=%u\n", cases_tested);
	return 0;
}
