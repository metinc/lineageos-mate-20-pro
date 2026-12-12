/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_BATTERY_NTC_H
#define LYA_BATTERY_NTC_H
#include <linux/errno.h>
#include <linux/math64.h>
#include <linux/types.h>

/* LYA's default battery NTC ADC curve, shared by official 4.9 and HarmonyOS4
 * coul_temp.c. The actual reference DT has no ntc_table override. Exclude the
 * disconnected-probe (-273 C) and array terminator entries, not real readings.
 * This converts a BATTERY HKADC sample, never PMIC die/SoH temperature.
 */
static const int lya_battery_ntc[][2] = {
	{ -40, 3764 }, { -36, 3689 }, { -32, 3602 }, { -28, 3500 },
	{ -24, 3387 }, { -20, 3261 }, { -16, 3122 }, { -12, 2973 },
	{ -8, 2814 }, { -4, 2650 }, { 0, 2480 }, { 4, 2308 },
	{ 8, 2136 }, { 12, 1967 }, { 16, 1803 }, { 20, 1646 },
	{ 24, 1497 }, { 28, 1360 }, { 32, 1230 }, { 36, 1111 },
	{ 40, 1001 }, { 44, 903 }, { 48, 812 }, { 52, 729 },
	{ 56, 655 }, { 60, 590 }, { 64, 531 }, { 74, 406 },
	{ 84, 313 }, { 125, 110 },
};

static inline int lya_battery_ntc_millic(int adc, int *millic)
{
	unsigned int i;
	s64 numerator;
	const unsigned int length = sizeof(lya_battery_ntc) / sizeof(lya_battery_ntc[0]);

	if (adc > lya_battery_ntc[0][1] || adc < lya_battery_ntc[length - 1][1])
		return -ERANGE;
	for (i = 0; i < length; i++) {
		if (adc == lya_battery_ntc[i][1]) {
			*millic = lya_battery_ntc[i][0] * 1000;
			return 0;
		}
		if (adc > lya_battery_ntc[i][1])
			break;
	}
	if (!i || i >= length)
		return -ERANGE;
	numerator = (s64)(adc - lya_battery_ntc[i - 1][1]) * 1000 *
		(lya_battery_ntc[i][0] - lya_battery_ntc[i - 1][0]);
	*millic = lya_battery_ntc[i - 1][0] * 1000 +
		div_s64(numerator, lya_battery_ntc[i][1] - lya_battery_ntc[i - 1][1]);
	return 0;
}
#endif
