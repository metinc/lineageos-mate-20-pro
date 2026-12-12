/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_BATTERY_LOAD_H
#define LYA_BATTERY_LOAD_H
#include <linux/math64.h>
#include "lya-battery-lookup.h"

/* LYA low_temp_opt_enable=0 model, adapted from the pinned Huawei
 * get_rbatt/calc_uuc/calculate_unusable_charge_uah paths. Widen the crossing
 * interpolation to s64; a model threshold is not a terminal-voltage sample.
 */
struct lya_battery_load_model {
	const struct lya_battery_ocv_lut *ocv;
	const struct lya_battery_sf_lut *resistance;
	int default_rbatt_milliohm, delta_rbatt_milliohm, zero_voltage_mv;
};

struct lya_battery_load_state {
	int current_ma[10];
	int count, index, previous_pc;
};

struct lya_battery_load_result {
	int raw_pc, filtered_pc, average_current_ma, unusable_uah;
};

struct lya_battery_capacity_result {
	int percent, full_uah;
};

/* Actual LYA DT: compensation enabled, thresholds6000/4000/2000mA and
 * offsets50/30/10deciC. Newer Huawei applies it at raw NTC >=20C, without
 * fitted-temperature substitution. Preserve its deciC/mA quantization.
 */
static inline int lya_battery_temperature_decic(int ntc_millic, int current_out_ua,
		int *temperature)
{
	int out, ma;

	if (!temperature)
		return -EINVAL;
	if (ntc_millic < -40000 || ntc_millic > 125000 ||
	    current_out_ua < -30000000 || current_out_ua > 30000000)
		return -ERANGE;
	out = ntc_millic / 100;
	ma = current_out_ua / 1000;
	if (ma < 0)
		ma = -ma;
	if (out >= 200) {
		if (ma >= 6000)
			out -= 50;
		else if (ma >= 4000)
			out -= 30;
		else if (ma >= 2000)
			out -= 10;
	}
	*temperature = out;
	return 0;
}

static inline int lya_battery_load_model_valid(const struct lya_battery_load_model *m)
{
	const struct lya_battery_sf_lut *r;
	int i, j;

	if (!m || !lya_battery_ocv_lut_valid(m->ocv) || !m->resistance ||
	    m->default_rbatt_milliohm < 1 || m->default_rbatt_milliohm > 1000 ||
	    m->delta_rbatt_milliohm < 0 || m->delta_rbatt_milliohm > 1000 ||
	    m->zero_voltage_mv < 2800 || m->zero_voltage_mv > 4000)
		return 0;
	r = m->resistance;
	if (r->rows < 2 || r->rows > 29 || r->cols < 2 || r->cols > 6)
		return 0;
	for (j = 0; j < r->cols; j++) {
		if (r->row_entries[j] < -40 || r->row_entries[j] > 125 ||
		    (j && r->row_entries[j] <= r->row_entries[j - 1]))
			return 0;
		for (i = 0; i < r->rows; i++)
			if (r->sf[i][j] < 1 || r->sf[i][j] > 100000)
				return 0;
	}
	for (i = 0; i < r->rows; i++)
		if (r->percent[i] < 0 || r->percent[i] > 100 ||
		    (i && r->percent[i] >= r->percent[i - 1]))
			return 0;
	return 1;
}

static inline int lya_battery_load_rbatt(const struct lya_battery_load_model *m,
		int temperature_decic, int percent)
{
	int scale, rbatt;

	scale = lya_lookup_interpolate_scalingfactor(m->resistance,
						   temperature_decic / 10, percent);
	rbatt = m->default_rbatt_milliohm * scale / 100;
	if (percent >= 10 && percent <= 20)
		rbatt += (20 - percent) * m->delta_rbatt_milliohm / 10;
	else if (percent >= 0 && percent < 10)
		rbatt += m->delta_rbatt_milliohm;
	return rbatt;
}

static inline int lya_battery_load_pc(const struct lya_battery_load_model *m,
		int temperature_decic, int current_ma, int resistance_ratio, int *pc)
{
	s64 resistance = 0, delta = 0, previous_resistance = 0, previous_delta = 0;
	s64 threshold, crossing;
	int zero_mv, degrees, percent, uv, result, ret;

	if (!pc || !lya_battery_load_model_valid(m))
		return -EINVAL;
	if (temperature_decic < -400 || temperature_decic > 1250 ||
	    current_ma < 0 || current_ma > 30000 ||
	    resistance_ratio < 1 || resistance_ratio > 1000)
		return -ERANGE;
	degrees = temperature_decic / 10;
	zero_mv = m->zero_voltage_mv;
	if (degrees <= -10)
		zero_mv = 2800;
	else if (degrees < 5)
		zero_mv += (5 - degrees) * (2800 - zero_mv) / 15;
	for (percent = 0; percent <= 100; percent++) {
		uv = lya_lookup_interpolate_ocv(m->ocv, degrees, percent * 10) * 1000;
		resistance = (s64)lya_battery_load_rbatt(m, temperature_decic, percent) *
			resistance_ratio / 100;
		delta = uv - (resistance * current_ma + zero_mv * 1000LL);
		if (delta > 0)
			break;
		previous_delta = delta;
		previous_resistance = resistance;
	}
	/* Huawei linear_interpolate(r0, delta0, r1, delta1, 0), widened. */
	if (resistance == previous_resistance || !delta)
		crossing = resistance;
	else if (delta == previous_delta || !previous_delta)
		crossing = previous_resistance;
	else
		crossing = resistance + div64_s64((previous_resistance - resistance) * -delta,
						previous_delta - delta);
	threshold = crossing * current_ma + zero_mv * 1000LL;
	/* The load-model cutoff can exceed physical cell voltage at extreme load.
	 * Saturate outside all validated curves before extrapolation overflows.
	 */
	if (threshold >= 5000000)
		result = 1000;
	else if (threshold <= 2500000)
		result = 0;
	else {
		ret = lya_battery_ocv_permille(m->ocv, temperature_decic, threshold, &result);
		if (ret)
			return ret;
	}
	*pc = result;
	return 0;
}

/* Call once per gauge polling interval, not once per sysfs property read.
 * Current is positive OUT of the battery, matching the calibrated V700 reader.
 * A zero-initialized state starts with the vendor's unrestricted first UUC.
 * State and result are committed only after the complete calculation succeeds.
 */
static inline int lya_battery_load_update(const struct lya_battery_load_model *m,
		struct lya_battery_load_state *state, int temperature_decic,
		int average_current_out_ua, int nominal_fcc_uah, int resistance_ratio,
		int previous_soc_percent, struct lya_battery_load_result *result)
{
	struct lya_battery_load_state next;
	struct lya_battery_load_result out;
	int i, sum = 0, ma, step, difference, ret;

	if (!state || !result || state->count < 0 || state->count > 10 ||
	    state->index < 0 || state->index > 9 ||
	    (state->count < 10 && state->index != state->count) ||
	    (state->count && (state->previous_pc < 0 || state->previous_pc > 1000)))
		return -EINVAL;
	if (nominal_fcc_uah < 100000 || nominal_fcc_uah > 10000000 ||
	    average_current_out_ua < -30000000 || average_current_out_ua > 30000000 ||
	    previous_soc_percent < 0 || previous_soc_percent > 100)
		return -ERANGE;
	next = *state;
	ma = average_current_out_ua / 1000;
	next.current_ma[next.index] = ma < 0 ? 250 : ma;
	next.index = (next.index + 1) % 10;
	if (next.count < 10)
		next.count++;
	for (i = 0; i < next.count; i++) {
		if (next.current_ma[i] < 0 || next.current_ma[i] > 30000)
			return -EINVAL;
		sum += next.current_ma[i];
	}
	out.average_current_ma = (sum + next.count / 2) / next.count;
	ret = lya_battery_load_pc(m, temperature_decic, out.average_current_ma,
				resistance_ratio, &out.raw_pc);
	if (ret)
		return ret;
	difference = next.previous_pc - out.raw_pc;
	if (difference < 0)
		difference = -difference;
	if (!state->count || difference <= 50)
		next.previous_pc = out.raw_pc;
	else {
		step = previous_soc_percent > 30 && temperature_decic / 10 < -10 ? 10 : 20;
		if (out.raw_pc > next.previous_pc)
			next.previous_pc += step;
		else
			next.previous_pc -= 20;
	}
	out.filtered_pc = next.previous_pc;
	out.unusable_uah = out.filtered_pc * (nominal_fcc_uah / 1000) + nominal_fcc_uah / 100;
	*state = next;
	*result = out;
	return 0;
}

/* Huawei adjust_fcc_uah + usable-charge fraction for current_full_enable=0.
 * The load reserve is computed from nominal FCC before applying the learned
 * full-charge limit, matching calculate_state_of_charge. This is the numeric
 * SOC before the caller's time/event smoothing, not a charger-control policy.
 */
static inline int lya_battery_capacity(const struct lya_battery_charge_estimate *charge,
		int unusable_uah, int learned_full_uah, int termination_percent,
		int delta_rc_uah, struct lya_battery_capacity_result *result)
{
	struct lya_battery_capacity_result out;
	s64 usable, denominator, divisor, rounded;
	bool use_termination = true;

	if (!charge || !result)
		return -EINVAL;
	if (charge->nominal_fcc_uah < 100000 || charge->nominal_fcc_uah > 10000000 ||
	    unusable_uah < 0 || unusable_uah > charge->nominal_fcc_uah + charge->nominal_fcc_uah / 100 ||
	    learned_full_uah < 0 || learned_full_uah > 20000000 ||
	    (learned_full_uah && learned_full_uah < 100000) ||
	    termination_percent < 50 || termination_percent > 100 ||
	    delta_rc_uah < -10000000 || delta_rc_uah > 10000000)
		return -ERANGE;
	out.full_uah = charge->nominal_fcc_uah;
	if (learned_full_uah && learned_full_uah <
	    (s64)charge->nominal_fcc_uah * termination_percent / 100)
		use_termination = false;
	if (learned_full_uah && learned_full_uah < out.full_uah)
		out.full_uah = learned_full_uah;
	denominator = out.full_uah - unusable_uah;
	if (denominator <= 0) {
		out.percent = 0;
	} else {
		divisor = termination_percent == 100 || !use_termination ?
			denominator / 100 : denominator * termination_percent / 100 / 100;
		if (!divisor)
			return -ERANGE;
		usable = (s64)charge->remaining_uah - unusable_uah + delta_rc_uah;
		rounded = div64_s64(usable >= 0 ? usable + divisor / 2 : usable - divisor / 2, divisor);
		out.percent = rounded < 0 ? 0 : rounded > 100 ? 100 : rounded;
	}
	*result = out;
	return 0;
}

#endif
