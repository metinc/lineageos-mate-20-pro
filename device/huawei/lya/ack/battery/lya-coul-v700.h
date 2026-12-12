/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_COUL_V700_H
#define LYA_COUL_V700_H
#include <linux/errno.h>
#include <linux/math64.h>
#include <linux/types.h>

/* Hi6421V700 only. Gains are in millionths; offsets are uV and uA. */
struct lya_coul_calibration {
	s32 v_gain, v_offset, c_gain, c_offset;
	u32 sense_milliohm;
};

static inline int lya_coul_calibration_valid(const struct lya_coul_calibration *c)
{
	return c->v_gain >= 500000 && c->v_gain <= 2000000 &&
		c->c_gain >= 500000 && c->c_gain <= 2000000 &&
		c->v_offset >= -1000000 && c->v_offset <= 1000000 &&
		c->c_offset >= -1000000 && c->c_offset <= 1000000 &&
		c->sense_milliohm >= 1 && c->sense_milliohm <= 10;
}

static inline int lya_coul_v700_convert(u32 raw, const struct lya_coul_calibration *c,
				      bool is_current, int *value)
{
	s64 magnitude, converted;
	bool negative;

	if (raw > 0xffffff || !lya_coul_calibration_valid(c))
		return -EINVAL;
	/* Huawei's magnitude mask maps the most-negative code to zero. Reject
	 * that full-scale endpoint instead of publishing a false zero reading.
	 */
	if (raw == 0x800000)
		return -ERANGE;
	negative = !!(raw & 0x800000);
	magnitude = negative ? 0x1000000LL - raw : raw;
	if (is_current) {
		/* Match the V700 integer division order and offset/sign convention. */
		converted = div_s64(magnitude * 130000, c->sense_milliohm);
		converted = div_s64(converted * 1000, 8388608);
		converted = div_s64(converted * c->c_gain, 1000000) + c->c_offset;
	} else {
		converted = div_s64(magnitude * 13 * c->v_gain, 16777216) + c->v_offset;
	}
	*value = negative ? -converted : converted;
	return 0;
}

/* Preserve Huawei's division order: rounding raw deltas first loses charge. */
static inline int lya_coul_v700_charge(u64 raw,
		const struct lya_coul_calibration *c, int *uah)
{
	s64 converted;

	if (raw > 0xffffffffffULL || !lya_coul_calibration_valid(c))
		return -EINVAL;
	converted = div_s64(raw * 10763, c->sense_milliohm);
	converted = div_s64(converted, 10000000);
	converted = div_s64(converted * c->c_gain, 1000000);
	if (converted > 2147483647)
		return -ERANGE;
	*uah = converted;
	return 0;
}

static inline int lya_coul_v700_saved_ocv(u16 raw,
		const struct lya_coul_calibration *c, int *uv)
{
	s64 converted;

	if (!lya_coul_calibration_valid(c))
		return -EINVAL;
	/* Bit15 inhibits FCC learning; it is not a voltage sign bit. */
	converted = div_s64((s64)(raw & 0x7fff) * 13 * c->v_gain, 65536);
	converted += c->v_offset;
	if (converted < 2500000 || converted > 5000000)
		return -ERANGE;
	*uv = converted;
	return 0;
}

static inline int lya_coul_v700_net_charge(u64 in, u64 out, u32 in_seconds,
		u32 out_seconds, const struct lya_coul_calibration *c, int *uah)
{
	int in_uah, out_uah, ret;
	s64 net;

	ret = lya_coul_v700_charge(in, c, &in_uah);
	if (ret)
		return ret;
	ret = lya_coul_v700_charge(out, c, &out_uah);
	if (ret)
		return ret;
	net = (s64)out_uah + div_s64((s64)out_seconds * c->c_offset, 3600);
	net -= (s64)in_uah - div_s64((s64)in_seconds * c->c_offset, 3600);
	if (net < -2147483647LL - 1 || net > 2147483647)
		return -ERANGE;
	*uah = net;
	return 0;
}

#endif
