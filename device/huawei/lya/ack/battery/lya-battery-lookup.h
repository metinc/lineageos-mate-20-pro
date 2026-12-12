/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * OCV interpolation adapted from Huawei coul_private_interface.c.
 * Copyright (c) Huawei Technologies Co., Ltd. 2020-2020. All rights reserved.
 * Import/provenance: scripts/import_lya_battery_lookup.py, pinned HarmonyOS4.
 * Adaptation: private names/types, removed logging, validated public wrapper.
 * No measurement, SOC smoothing, FCC learning or charging-control code.
 */
#ifndef LYA_BATTERY_LOOKUP_H
#define LYA_BATTERY_LOOKUP_H
#include <linux/errno.h>
#include <linux/minmax.h>
#include <linux/stddef.h>
#include <linux/types.h>

struct lya_battery_ocv_lut {
 int rows, cols;
 int temp[6];
 int percent[29];
 int ocv[29][6];
};

struct lya_battery_fcc_lut {
 int cols;
 int x[11], y[11];
};

struct lya_battery_sf_lut {
 int rows, cols;
 int row_entries[6], percent[29];
 int sf[29][6];
};

struct lya_battery_charge_estimate {
 int ocv_permille;
 int nominal_fcc_uah;
 int remaining_uah;
};

static inline int lya_lookup_is_between(int left, int right, int value)
{
	if ((left >= right) && (left >= value) && (value >= right))
		return 1;
	if ((left <= right) && (left <= value) && (value <= right))
		return 1;

	return 0;
}

static inline int lya_lookup_linear_interpolate(int y0, int x0, int y1, int x1, int x)
{
	if ((y0 == y1) || (x == x0))
		return y0;
	if ((x1 == x0) || (x == x1))
		return y1;

	return y0 + ((y1 - y0) * (x - x0) / (x1 - x0));
}

static inline int lya_lookup_interpolate_single_lut(const struct lya_battery_fcc_lut *lut, int x)
{
	int i, result;

	if (lut == NULL)
		return -1;

	if (x < lut->x[0])
		return lut->y[0];

	if (x > lut->x[lut->cols - 1])
		return lut->y[lut->cols - 1];

	for (i = 0; i < lut->cols; i++) {
		if (x <= lut->x[i])
			break;
	}

	if ((x == lut->x[i]) || (i == 0))
		result = lut->y[i];
	else
		result = lya_lookup_linear_interpolate(lut->y[i - 1], lut->x[i - 1],
					lut->y[i], lut->x[i], x);
	return result;
}

static inline void lya_lookup_get_pc_idx(const struct lya_battery_ocv_lut *lut, int pc,
	int *row1, int *row2)
{
	int i, rows;

	rows = lut->rows;
	if (pc > lut->percent[0] * 10) {
		*row1 = 0;
		*row2 = 0;
	}
	if (pc < lut->percent[rows - 1] * 10) {
		*row1 = rows - 1;
		*row2 = rows - 1;
	}
	for (i = 0; i < rows; i++) {
		if (pc == lut->percent[i] * 10) {
			*row1 = i;
			*row2 = i;
			break;
		}
		if (pc > lut->percent[i] * 10) {
			*row1 = i - 1;
			*row2 = i;
			break;
		}
	}
}

static inline int lya_lookup_interpolate_ocv(const struct lya_battery_ocv_lut *lut, int batt_temp_degc, int pc)
{
	int i, ocvrow1, ocvrow2, ocv;
	int row1 = 0;
	int row2 = 0;

	if (lut == NULL) {
		return -1;
	}
	if (pc > 1000)
		pc = 1000;
	else if (pc < 0)
		pc = 0;

	lya_lookup_get_pc_idx(lut, pc, &row1, &row2);

	batt_temp_degc = clamp_val(batt_temp_degc, lut->temp[0],
		lut->temp[lut->cols - 1]);
	for (i = 0; i < lut->cols; i++) {
		if (batt_temp_degc <= lut->temp[i])
			break;
	}
	if ((batt_temp_degc == lut->temp[i]) || (i == 0)) {
		ocv = lya_lookup_linear_interpolate(lut->ocv[row1][i],
			lut->percent[row1] * 10, lut->ocv[row2][i],
			lut->percent[row2] * 10, pc);
		return ocv;
	}

	ocvrow1 = lya_lookup_linear_interpolate(lut->ocv[row1][i - 1], lut->temp[i - 1],
		lut->ocv[row1][i], lut->temp[i], batt_temp_degc);

	ocvrow2 = lya_lookup_linear_interpolate(lut->ocv[row2][i - 1], lut->temp[i - 1],
		lut->ocv[row2][i], lut->temp[i], batt_temp_degc);

	ocv = lya_lookup_linear_interpolate(ocvrow1, lut->percent[row1] * 10, ocvrow2,
		lut->percent[row2] * 10, pc);

	return ocv;
}

static inline int lya_lookup_calc_scalingfactor(const struct lya_battery_sf_lut *sf_lut, int row_entry,
	int pc, int row1, int row2)
{
	int i, scalefactorrow1, scalefactorrow2, scalefactor, cols;

	cols = sf_lut->cols;
	row_entry = clamp_val(row_entry, sf_lut->row_entries[0],
			      sf_lut->row_entries[cols - 1]);
	for (i = 0; i < cols; i++) {
		if (row_entry <= sf_lut->row_entries[i])
			break;
	}
	if ((row_entry == sf_lut->row_entries[i]) || (i == 0)) {
		scalefactor = lya_lookup_linear_interpolate(sf_lut->sf[row1][i],
			sf_lut->percent[row1], sf_lut->sf[row2][i],
			sf_lut->percent[row2], pc);
		return scalefactor;
	}

	scalefactorrow1 = lya_lookup_linear_interpolate(sf_lut->sf[row1][i - 1],
		sf_lut->row_entries[i - 1], sf_lut->sf[row1][i],
		sf_lut->row_entries[i], row_entry);

	scalefactorrow2 = lya_lookup_linear_interpolate(sf_lut->sf[row2][i - 1],
		sf_lut->row_entries[i - 1], sf_lut->sf[row2][i],
		sf_lut->row_entries[i], row_entry);

	scalefactor = lya_lookup_linear_interpolate(scalefactorrow1, sf_lut->percent[row1],
		scalefactorrow2, sf_lut->percent[row2], pc);

	return scalefactor;
}

static inline int lya_lookup_interpolate_scalingfactor(const struct lya_battery_sf_lut *sf_lut, int row_entry, int pc)
{
	int i, rows;
	int row1 = 0;
	int row2 = 0;

	/*
	 * sf table could be null when no battery aging data is available, in
	 * that case return 100%
	 */
	if (sf_lut == NULL)
		return 100;

	if ((sf_lut->rows < 1) || (sf_lut->cols < 1))
		return 100;

	rows = sf_lut->rows;
	if (pc > sf_lut->percent[0]) {
		row1 = 0;
		row2 = 0;
	}
	if (pc < sf_lut->percent[rows - 1]) {
		row1 = rows - 1;
		row2 = rows - 1;
	}
	for (i = 0; i < rows; i++) {
		if (pc == sf_lut->percent[i]) {
			row1 = i;
			row2 = i;
			break;
		}
		if (pc > sf_lut->percent[i]) {
			if (i == 0)
				row1 = i;
			else
				row1 = i - 1;
			row2 = i;
			break;
		}
	}
	return lya_lookup_calc_scalingfactor(sf_lut, row_entry, pc, row1, row2);
}

static inline int lya_lookup_calc_pc_by_ocv_not_exceed_bound(
	const struct lya_battery_ocv_lut *lut, int batt_temp, int ocv, int j, int rows)
{
	int i, pcj, pcj_minus_one, pc;

	pcj_minus_one = 0;
	pcj = 0;
	for (i = 0; i < rows - 1; i++) {
		if ((pcj == 0) &&
			lya_lookup_is_between(lut->ocv[i][j], lut->ocv[i + 1][j], ocv))
			pcj = lya_lookup_linear_interpolate(
				lut->percent[i] * 1000, lut->ocv[i][j],
				lut->percent[(int)(i + 1)] * 1000,
				lut->ocv[i + 1][j], ocv);

		if ((pcj_minus_one == 0) &&
			lya_lookup_is_between(lut->ocv[i][j - 1], lut->ocv[i + 1][j - 1], ocv))
			pcj_minus_one = lya_lookup_linear_interpolate(
				lut->percent[i] * 1000, lut->ocv[i][j - 1],
				lut->percent[(int)(i + 1)] * 1000,
				lut->ocv[i + 1][j - 1], ocv);

		if (pcj && pcj_minus_one) {
			pc = lya_lookup_linear_interpolate(pcj_minus_one, lut->temp[j - 1],
				pcj, lut->temp[j], batt_temp);
			return pc;
		}
	}

	if (pcj)
		return pcj;

	if (pcj_minus_one)
		return pcj_minus_one;

	return 1000 * 100;
}

static inline int lya_lookup_calc_pc_between_temps(const struct lya_battery_ocv_lut *lut,
	int batt_temp, int ocv, int j)
{
	int pcj, pcj_minus_one, pc, rows;

	rows = lut->rows;
	pcj_minus_one = 0;
	pcj = 0;
	if (ocv >= lut->ocv[0][j]) {
		pcj = lya_lookup_linear_interpolate(lut->percent[0] * 1000,
			lut->ocv[0][j], lut->percent[1] * 1000,
			lut->ocv[1][j], ocv);
		pcj_minus_one = lya_lookup_linear_interpolate(lut->percent[0] * 1000,
			lut->ocv[0][j - 1], lut->percent[1] * 1000,
			lut->ocv[1][j - 1], ocv);
		if (pcj && pcj_minus_one) {
			pc = lya_lookup_linear_interpolate(pcj_minus_one, lut->temp[j - 1],
				pcj, lut->temp[j], batt_temp);
			return pc;
		}
		if (pcj)
			return pcj;

		if (pcj_minus_one)
			return pcj_minus_one;
	}

	if (ocv <= lut->ocv[rows - 1][j - 1])
		return lut->percent[rows - 1] * 1000;

	return lya_lookup_calc_pc_by_ocv_not_exceed_bound(lut, batt_temp, ocv, j, rows);
}

static inline int lya_lookup_calc_pc_by_ocv(const struct lya_battery_ocv_lut *lut, int ocv,
	int i, int j)
{
	int pc;

	if ((ocv == lut->ocv[i][j]) || (i == 0))
		return lut->percent[i] * 1000;
	pc = lya_lookup_linear_interpolate(lut->percent[i] * 1000, lut->ocv[i][j],
		lut->percent[i - 1] * 1000, lut->ocv[i - 1][j], ocv);
	return pc;
}

static inline int lya_lookup_interpolate_pc_high_precision(const struct lya_battery_ocv_lut *lut,
	int batt_temp, int ocv)
{
	int i, j, pc, rows;

	/* batt_temp is in tenths of degC - convert it to degC for lookups */
	batt_temp = batt_temp / 10;
	if (lut == NULL) {
		return 1000 * 100;
	}
	if ((lut->rows < 1) || (lut->cols < 1)) {
		return 1000 * 100;
	}

	rows = lut->rows;
	batt_temp = clamp_val(batt_temp, lut->temp[0], lut->temp[lut->cols - 1]);
	for (j = 0; j < lut->cols; j++) {
		if (batt_temp <= lut->temp[j])
			break;
	}
	if ((batt_temp == lut->temp[j]) || (j == 0)) {
		/* found an exact match for temp in the table */
		if (ocv >= lut->ocv[0][j]) {
			pc = lya_lookup_linear_interpolate(lut->percent[1] * 1000,
				lut->ocv[1][j], lut->percent[0] * 1000,
				lut->ocv[0][j], ocv);
			return pc;
		}

		if (ocv <= lut->ocv[rows - 1][j])
			return lut->percent[rows - 1] * 1000;
		for (i = 0; i < rows; i++) {
			if (ocv >= lut->ocv[i][j])
				return lya_lookup_calc_pc_by_ocv(lut, ocv, i, j);
		}
	}

	/* batt_temp is within temperature for column j-1 and j */
	return lya_lookup_calc_pc_between_temps(lut, batt_temp, ocv, j);
}

static inline int lya_lookup_interpolate_pc(const struct lya_battery_ocv_lut *lut, int batt_temp, int ocv)
{
	int pc;

	if (lut == NULL) {
		return 10 * 100;
	}

	pc = lya_lookup_interpolate_pc_high_precision(lut, batt_temp, ocv) / 100;
	return (pc < 10 * 100) ? pc : 10 * 100;
}

/* Validate before calling the inherited private helpers: bad/missing data
 * returns an error rather than their historical "100 percent" fallback.
 */
static inline int lya_battery_ocv_lut_valid(const struct lya_battery_ocv_lut *lut)
{
 int i,j;

 if (!lut || lut->rows < 2 || lut->rows > 29 || lut->cols < 2 || lut->cols > 6)
  return 0;
 if (lut->percent[0] != 100 || lut->percent[lut->rows-1] != 0)
  return 0;
 for (j=0;j<lut->cols;j++) {
  if (lut->temp[j] < -40 || lut->temp[j] > 125 ||
      (j && lut->temp[j] <= lut->temp[j-1]))
   return 0;
  for (i=0;i<lut->rows;i++) {
   if (lut->ocv[i][j] < 2500 || lut->ocv[i][j] > 5000 ||
       (i && lut->ocv[i][j] >= lut->ocv[i-1][j]))
    return 0;
  }
 }
 for (i=1;i<lut->rows;i++)
  if (lut->percent[i] < 0 || lut->percent[i] >= lut->percent[i-1])
   return 0;
 return 1;
}

/* Return per-mille charge at the SAVED OCV temperature, not terminal voltage.
 * Preserve Huawei's whole-Celsius and whole-millivolt lookup quantization.
 * This is an OCV-model lookup, not the final live/displayed battery capacity.
 */
static inline int lya_battery_ocv_permille(const struct lya_battery_ocv_lut *lut,
                                         int temperature_decic, int ocv_uv, int *pc)
{
 int value;

 if (!pc || !lya_battery_ocv_lut_valid(lut))
  return -EINVAL;
 if (temperature_decic < -400 || temperature_decic > 1250 ||
     ocv_uv < 2500000 || ocv_uv > 5000000)
  return -ERANGE;
 value=lya_lookup_interpolate_pc(lut,temperature_decic,ocv_uv/1000);
 if (value < 0 || value > 1000)
  return -ERANGE;
 *pc=value;
 return 0;
}

static inline int lya_battery_fcc_lut_valid(const struct lya_battery_fcc_lut *lut,
                                          int min_x, int max_x, int min_y, int max_y)
{
 int i;
 if (!lut || lut->cols < 2 || lut->cols > 11)
  return 0;
 for (i=0;i<lut->cols;i++)
  if (lut->x[i] < min_x || lut->x[i] > max_x ||
      lut->y[i] < min_y || lut->y[i] > max_y ||
      (i && lut->x[i] <= lut->x[i-1]))
   return 0;
 return 1;
}

/* Nominal temperature/age-adjusted FCC, before learned full/termination limits.
 * Cycle units match Huawei NV (hundredths of a full charge cycle).
 */
static inline int lya_battery_full_uah(const struct lya_battery_fcc_lut *temperature,
                                     const struct lya_battery_fcc_lut *age,
                                     int temperature_decic, int cycle_hundredths, int *uah)
{
 int fcc, scale;
 if (!uah || !lya_battery_fcc_lut_valid(temperature,-40,125,100,10000) ||
     !lya_battery_fcc_lut_valid(age,0,2000,1,100))
  return -EINVAL;
 if (temperature_decic < -400 || temperature_decic > 1250 ||
     cycle_hundredths < 0 || cycle_hundredths > 100000000)
  return -ERANGE;
 fcc=lya_lookup_interpolate_single_lut(temperature,temperature_decic/10);
 scale=lya_lookup_interpolate_single_lut(age,cycle_hundredths/100);
 *uah=(fcc*scale*1000)/100;
 return 0;
}

/* Current nominal FCC and saved-OCV temperature are deliberately separate.
 * Callers must establish that the saved OCV and counters share an anchor.
 * Output excludes unusable charge, learned termination limits and smoothing;
 * it must not be published directly as the Android display percentage.
 */
static inline int lya_battery_remaining_charge(const struct lya_battery_ocv_lut *ocv,
 const struct lya_battery_fcc_lut *temperature, const struct lya_battery_fcc_lut *age,
 int saved_temperature_decic, int saved_ocv_uv, int live_temperature_decic,
 int cycle_hundredths, int net_out_uah, struct lya_battery_charge_estimate *out)
{
 struct lya_battery_charge_estimate result;
 s64 remaining;
 int ret;

 if (!out)
  return -EINVAL;
 ret=lya_battery_ocv_permille(ocv,saved_temperature_decic,saved_ocv_uv,&result.ocv_permille);
 if (ret)
  return ret;
 ret=lya_battery_full_uah(temperature,age,live_temperature_decic,cycle_hundredths,
                          &result.nominal_fcc_uah);
 if (ret)
  return ret;
 /* Match Huawei calc_rm_chg_uah: divide nominal FCC before multiplying PC. */
 remaining=(s64)(result.nominal_fcc_uah/1000)*result.ocv_permille-net_out_uah;
 if (remaining < -2147483647LL-1 || remaining > 2147483647)
  return -ERANGE;
 result.remaining_uah=remaining;
 *out=result;
 return 0;
}

#endif
