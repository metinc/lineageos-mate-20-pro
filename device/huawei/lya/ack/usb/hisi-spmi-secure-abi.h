/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef _HISI_LYA_SPMI_SECURE_ABI_H
#define _HISI_LYA_SPMI_SECURE_ABI_H

#include <linux/errno.h>
#include <linux/spmi.h>
#include <linux/types.h>

/* Huawei 4.9 drivers/spmi_hisi/hisi-spmi-core.c, not the PSCI conduit. */
#define LYA_SPMI_SMC_READ		0xc500eee0U
#define LYA_SPMI_SMC_WRITE	0xc500eee1U

typedef u64 (*lya_spmi_smc_fn)(void *context, u32 function, u8 sid,
			      u16 address, u8 value);

/* No register-zero or non-data commands: their firmware ABI is unverified. */
static inline int lya_spmi_validate(bool write, u8 opcode, u8 sid,
				    u16 address, size_t len)
{
	unsigned int last, max_len;

	if (sid >= SPMI_MAX_SLAVE_ID || !len)
		return -EINVAL;

	if (opcode == (write ? SPMI_CMD_WRITE : SPMI_CMD_READ)) {
		last = 0x1f;
		max_len = 1;
	} else if (opcode == (write ? SPMI_CMD_EXT_WRITE : SPMI_CMD_EXT_READ)) {
		last = 0xff;
		max_len = 16;
	} else if (opcode == (write ? SPMI_CMD_EXT_WRITEL : SPMI_CMD_EXT_READL)) {
		last = 0xffff;
		max_len = 8;
	} else {
		return -EOPNOTSUPP;
	}

	/* Bound len before addition; reject address-space crossing or wrapping. */
	if (len > max_len || address > last || len - 1 > last - address)
		return -EINVAL;
	return 0;
}

/*
 * The vendor wrapper returns (int)x0. Preserve its signed low-32-bit error
 * convention, including zero-extended negative firmware returns. A read's
 * nonnegative value is its byte, not a status followed by data in x1.
 */
static inline int lya_spmi_decode_result(u64 result, bool write)
{
	s32 value = (s32)(u32)result;

	if (value < 0)
		return value;
	if (write)
		return value ? -EIO : 0;
	return value <= 0xff ? value : -EIO;
}

/*
 * Shared by the real controller and mocked ABI tests. Caller serializes the
 * entire transfer. Errors stop immediately; earlier bytes may have completed.
 * Read-only is enforced here before any firmware call, not just at consumers.
 */
static inline int lya_spmi_transfer(lya_spmi_smc_fn call, void *context,
				   bool allow_writes, bool write, u8 opcode,
				   u8 sid, u16 address, u8 *rx,
				   const u8 *tx, size_t len)
{
	size_t i;
	int ret;

	if (!call || (write ? !tx || rx : !rx || tx))
		return -EINVAL;
	if (write && !allow_writes)
		return -EPERM;
	ret = lya_spmi_validate(write, opcode, sid, address, len);
	if (ret)
		return ret;

	for (i = 0; i < len; i++) {
		u64 result = call(context,
				  write ? LYA_SPMI_SMC_WRITE : LYA_SPMI_SMC_READ,
				  sid, address + i, write ? tx[i] : 0);

		ret = lya_spmi_decode_result(result, write);
		if (ret < 0)
			return ret;
		if (!write)
			rx[i] = ret;
	}
	return 0;
}

#endif
