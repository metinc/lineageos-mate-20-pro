/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_HI6523_CONTROL_H
#define LYA_HI6523_CONTROL_H
#ifdef __KERNEL__
#include <linux/errno.h>
#include <linux/types.h>
#else
#include <errno.h>
#include <stdint.h>
typedef uint8_t u8;
#endif

struct lya_hi6523_control_io {
	void *context;
	int (*read)(void *context, u8 reg, u8 *value);
	int (*write)(void *context, u8 reg, u8 value);
};

static inline int lya_hi6523_control_bits(const struct lya_hi6523_control_io *io,
		u8 reg, u8 mask, u8 value)
{
	u8 old, check;
	int ret = io->read(io->context, reg, &old);

	if (ret)
		return ret;
	if ((old & mask) == value)
		return 0;
	ret = io->write(io->context, reg, (old & ~mask) | value);
	if (ret)
		return ret;
	ret = io->read(io->context, reg, &check);
	return ret ? ret : (check & mask) == value ? 0 : -EIO;
}

static inline int lya_hi6523_control_valid(int current_ma, int input_ma, int voltage_mv)
{
	return (current_ma == 0 || current_ma == 100 || current_ma == 400) &&
	       (input_ma == 0 || input_ma == 100 || input_ma == 470 || input_ma == 900) &&
	       current_ma <= input_ma && (voltage_mv == 4200 || voltage_mv == 4400) &&
	       (input_ma != 900 || (current_ma == 400 && voltage_mv == 4400));
}

static inline int lya_hi6523_fcp_control_valid(int current_ma, int input_ma)
{
	return (input_ma == 470 && current_ma == 400) ||
	       (input_ma == 900 && current_ma == 1000) ||
	       (input_ma == 1200 && current_ma == 2000) ||
	       (input_ma == 1600 && current_ma == 3000);
}

static inline int lya_hi6523_charge_ma(u8 code)
{
	if (code <= 9)
		return 100 + 100 * code;
	if (code <= 14)
		return 1000 + 200 * (code - 9);
	if (code <= 24)
		return 2000 + 100 * (code - 14);
	if (code <= 30)
		return 3000 + 200 * (code - 24);
	return 4500;
}

/* Caller serializes the existing I2C owner and verifies chip identity.
 * No OTG, BATFET, IRQ, reset, vendor tuning or adapter protocol writes.
 * The fixed settings follow both Huawei schargerV300 implementations:
 * input=100/470/900mA, charge=100/400mA, CV=4200/4400mV, termination=400mA (chip erratum),
 * conditional termination, hardware watchdog=20s. Keep unrelated fields intact.
 */
static inline int lya_hi6523_control_apply_mode(const struct lya_hi6523_control_io *io,
		int current_ma, int input_ma, int voltage_mv, int terminate, int fcp, int *stop_error)
{
	u8 input_code = input_ma == 1600 ? 10 : input_ma == 1200 ? 6 :
			input_ma == 900 ? 3 : input_ma == 470 ? 2 : 0;
	u8 current_code = current_ma == 3000 ? 24 : current_ma == 2000 ? 14 :
			  current_ma == 1000 ? 9 : current_ma == 400 ? 3 : 0;
	const u8 fields[][3] = {
		{ 0x60, 0x7c, input_code << 2 },
		{ 0x91, 0x1f, current_code },
		{ 0x92, 0x7f, voltage_mv == 4400 ? 0x65 : 0x45 },
		{ 0x94, 0x04, current_ma && terminate ? 0x04 : 0 },
		{ 0xe9, 0x03, current_ma ? 0x02 : 0 },
		/* Hi6523 HIZ isolates the input below its minimum 100 mA setting. */
		{ 0xa3, 0x01, input_ma ? 0 : 0x01 },
	};
	u8 value, revision_hi, revision_lo;
	unsigned int i;
	int ret, configure = 0;

	*stop_error = 0;
	if (fcp ? (voltage_mv != 4400 || terminate || !lya_hi6523_fcp_control_valid(current_ma, input_ma)) :
		  !lya_hi6523_control_valid(current_ma, input_ma, voltage_mv))
		return -EINVAL;
	/* Only the measured installed V200 is qualified for the battery's 4.40V.
	 * V300/V310 have Huawei's 4.25V erratum; unknown revisions fail closed.
	 * Recheck both bytes before every high-ceiling transaction.
	 */
	if (voltage_mv == 4400) {
		ret = io->read(io->context, 0x04, &revision_hi);
		if (ret)
			goto stop;
		ret = io->read(io->context, 0x05, &revision_lo);
		if (ret)
			goto stop;
		if (revision_hi != 2 || revision_lo != 0) {
			ret = -ENODEV;
			goto stop;
		}
	}
	for (i = 0; i < sizeof(fields) / sizeof(fields[0]); i++) {
		ret = io->read(io->context, fields[i][0], &value);
		if (ret)
			goto stop;
		configure |= (value & fields[i][1]) != fields[i][2];
	}
	if (configure) {
		ret = lya_hi6523_control_bits(io, 0x90, 0x20, 0);
		if (ret)
			goto stop;
		for (i = 0; i < sizeof(fields) / sizeof(fields[0]); i++) {
			ret = lya_hi6523_control_bits(io, fields[i][0], fields[i][1], fields[i][2]);
			if (ret)
				goto stop;
		}
	}
	if (!current_ma) {
		ret = lya_hi6523_control_bits(io, 0x90, 0x20, 0);
		if (!ret)
			return 0;
		goto stop;
	}
	/* Watchdog reset follows Huawei's masked write, without a readback test. */
	ret = io->read(io->context, 0xe8, &value);
	if (ret)
		goto stop;
	ret = io->write(io->context, 0xe8, value | 1);
	if (ret)
		goto stop;
	ret = lya_hi6523_control_bits(io, 0x90, 0x20, 0x20);
	if (!ret)
		return 0;
stop:
	*stop_error = lya_hi6523_control_bits(io, 0x90, 0x20, 0);
	/* A withdrawn source allowance must also constrain system input draw. */
	{
		int error = input_ma && !fcp ?
			lya_hi6523_control_bits(io, 0x60, 0x7c, input_ma >= 470 ? 0x08 : 0) :
			lya_hi6523_control_bits(io, 0xa3, 0x01, 0x01);

		if (!*stop_error)
			*stop_error = error;
	}
	return ret;
}

static inline int lya_hi6523_control_apply(const struct lya_hi6523_control_io *io,
		int current_ma, int input_ma, int voltage_mv, int terminate, int *stop_error)
{
	return lya_hi6523_control_apply_mode(io, current_ma, input_ma, voltage_mv, terminate, 0,
					   stop_error);
}
#endif
