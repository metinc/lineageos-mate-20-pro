/* SPDX-License-Identifier: GPL-2.0-only */
/* Host test of the production transfer helper; no firmware or device access. */
#include <assert.h>
#include <limits.h>
#include <stdio.h>
#include <string.h>
#include "hisi-spmi-secure-abi.h"

struct mock {
	u64 responses[16];
	u32 function[16];
	u8 sid[16], value[16];
	u16 address[16];
	unsigned int calls;
};

static unsigned int checks;
#define CHECK(expr) do { checks++; assert(expr); } while (0)

static u64 mock_call(void *context, u32 function, u8 sid, u16 address, u8 value)
{
	struct mock *m = context;
	unsigned int i = m->calls++;

	assert(i < 16);
	m->function[i] = function;
	m->sid[i] = sid;
	m->address[i] = address;
	m->value[i] = value;
	return m->responses[i];
}

static void check_byte_returns(void)
{
	struct mock m;
	u8 bytes[3];
	unsigned int i;
	int ret;
	const u64 errors[] = { 0xffffffffULL, 0xffffffffffffffffULL,
			       0xfffffffbULL, 0xfffffffffffffffbULL };

	for (i = 0; i <= 255; i++) {
		memset(&m, 0, sizeof(m));
		memset(bytes, 0xa5, sizeof(bytes));
		m.responses[0] = i;
		ret = lya_spmi_transfer(mock_call, &m, false, false,
			SPMI_CMD_EXT_READL, 9, 0x6d, bytes + 1, NULL, 1);
		CHECK(!ret && m.calls == 1 && bytes[1] == i);
		CHECK(bytes[0] == 0xa5 && bytes[2] == 0xa5);
		CHECK(m.function[0] == 0xc500eee0U && m.sid[0] == 9 &&
		      m.address[0] == 0x6d && m.value[0] == 0);
	}
	for (i = 0; i < sizeof(errors) / sizeof(errors[0]); i++) {
		memset(&m, 0, sizeof(m));
		m.responses[0] = errors[i];
		bytes[0] = 0xa5;
		ret = lya_spmi_transfer(mock_call, &m, false, false,
			SPMI_CMD_EXT_READ, 9, 0x2a, bytes, NULL, 1);
		CHECK(ret == (i < 2 ? -1 : -5));
		CHECK(bytes[0] == 0xa5 && m.calls == 1);
	}
	memset(&m, 0, sizeof(m));
	m.responses[0] = 0x100;
	CHECK(lya_spmi_transfer(mock_call, &m, false, false, SPMI_CMD_EXT_READ,
		9, 0x2a, bytes, NULL, 1) == -EIO);
	CHECK(bytes[0] == 0xa5);
	/* Match the vendor's explicit signed-int return width, not signed x0. */
	CHECK(lya_spmi_decode_result(0xdeadbeef00000080ULL, false) == 128);
	CHECK(lya_spmi_decode_result(0xffffffff00000000ULL, true) == 0);
	CHECK(lya_spmi_decode_result(1, true) == -EIO);
}

static void check_transfers(void)
{
	struct mock m = { 0 };
	u8 bytes[18], tx[16];
	unsigned int i;

	memset(bytes, 0xa5, sizeof(bytes));
	for (i = 0; i < 16; i++) {
		m.responses[i] = 0x80 + i;
		tx[i] = 0xf0 + i;
	}
	CHECK(!lya_spmi_transfer(mock_call, &m, false, false, SPMI_CMD_EXT_READ,
		15, 0xf0, bytes + 1, NULL, 16));
	CHECK(m.calls == 16 && bytes[0] == 0xa5 && bytes[17] == 0xa5);
	for (i = 0; i < 16; i++)
		CHECK(m.address[i] == 0xf0 + i && bytes[i + 1] == 0x80 + i &&
		      m.sid[i] == 15 && m.function[i] == LYA_SPMI_SMC_READ);
	memset(&m, 0, sizeof(m));
	CHECK(!lya_spmi_transfer(mock_call, &m, true, true, SPMI_CMD_EXT_WRITEL,
		9, 0xfff8, NULL, tx, 8));
	CHECK(m.calls == 8);
	for (i = 0; i < 8; i++)
		CHECK(m.address[i] == 0xfff8 + i && m.value[i] == tx[i] &&
		      m.function[i] == 0xc500eee1U);
	/* A failed middle byte must not be hidden by a later successful byte. */
	memset(&m, 0, sizeof(m));
	m.responses[1] = 0xfffffffbULL;
	CHECK(lya_spmi_transfer(mock_call, &m, true, true, SPMI_CMD_EXT_WRITEL,
		9, 0x6d, NULL, tx, 8) == -5);
	CHECK(m.calls == 2);
	memset(&m, 0, sizeof(m));
	m.responses[1] = 1;
	CHECK(lya_spmi_transfer(mock_call, &m, true, true, SPMI_CMD_EXT_WRITEL,
		9, 0x6d, NULL, tx, 8) == -EIO);
	CHECK(m.calls == 2);
	memset(&m, 0, sizeof(m));
	memset(bytes, 0xa5, sizeof(bytes));
	m.responses[0] = 0x23;
	m.responses[1] = 0xffffffffULL;
	CHECK(lya_spmi_transfer(mock_call, &m, false, false, SPMI_CMD_EXT_READL,
		9, 0x6d, bytes, NULL, 8) == -1);
	CHECK(m.calls == 2 && bytes[0] == 0x23 && bytes[1] == 0xa5 && bytes[2] == 0xa5);
}

static void check_rejected_requests(void)
{
	struct mock m = { 0 };
	u8 bytes[16] = { 0 };
	unsigned int i;
	struct invalid {
		bool write;
		u8 opcode, sid;
		u16 addr;
		size_t len;
		int error;
	} cases[] = {
		{ false, SPMI_CMD_READ, 16, 0, 1, -EINVAL },
		{ false, SPMI_CMD_READ, 255, 0, 1, -EINVAL },
		{ false, SPMI_CMD_READ, 9, 0x20, 1, -EINVAL },
		{ false, SPMI_CMD_READ, 9, 0, 2, -EINVAL },
		{ false, SPMI_CMD_EXT_READ, 9, 0, 0, -EINVAL },
		{ false, SPMI_CMD_EXT_READ, 9, 0, 17, -EINVAL },
		{ false, SPMI_CMD_EXT_READ, 9, 0xff, 2, -EINVAL },
		{ false, SPMI_CMD_EXT_READ, 9, 0x100, 1, -EINVAL },
		{ false, SPMI_CMD_EXT_READL, 9, 0, 9, -EINVAL },
		{ false, SPMI_CMD_EXT_READL, 9, 0xffff, 2, -EINVAL },
		{ false, SPMI_CMD_EXT_READL, 9, 0, (size_t)-1, -EINVAL },
		{ false, SPMI_CMD_WRITE, 9, 0, 1, -EOPNOTSUPP },
		{ true, SPMI_CMD_EXT_READ, 9, 0, 1, -EOPNOTSUPP },
		{ true, SPMI_CMD_ZERO_WRITE, 9, 0, 1, -EOPNOTSUPP },
		{ true, SPMI_CMD_RESET, 9, 0, 1, -EOPNOTSUPP },
	};
	for (i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
		struct invalid *v = &cases[i];

		CHECK(lya_spmi_transfer(mock_call, &m, true, v->write, v->opcode,
			v->sid, v->addr, v->write ? NULL : bytes,
			v->write ? bytes : NULL, v->len) == v->error);
		CHECK(m.calls == 0);
	}
	CHECK(lya_spmi_transfer(mock_call, &m, true, false, SPMI_CMD_READ,
		9, 0, NULL, NULL, 1) == -EINVAL);
	CHECK(lya_spmi_transfer(NULL, &m, true, false, SPMI_CMD_READ,
		9, 0, bytes, NULL, 1) == -EINVAL);
	CHECK(lya_spmi_transfer(mock_call, &m, true, false, SPMI_CMD_READ,
		9, 0, bytes, bytes, 1) == -EINVAL);
	/* Every write opcode is denied without calling firmware in observation. */
	for (i = 0; i <= 255; i++) {
		CHECK(lya_spmi_transfer(mock_call, &m, false, true, i,
			9, 0x2a, NULL, bytes, 1) == -EPERM);
		CHECK(m.calls == 0);
	}
}

int main(void)
{
	check_byte_returns();
	check_transfers();
	check_rejected_requests();
	printf("{\"status\":\"passed\",\"assertions\":%u}\n", checks);
	return 0;
}
