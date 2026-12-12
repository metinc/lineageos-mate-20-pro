/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_SYSTEM_H_NTC_H
#define LYA_SYSTEM_H_NTC_H

/* Huawei Austin SoC NTC curve in mV, from 125 C down to -40 C. */
static const unsigned short lya_system_h_mv[] = {
	44, 46, 47, 48, 50, 51, 53, 54, 56, 57,
	59, 61, 62, 64, 66, 68, 70, 72, 74, 77,
	79, 81, 84, 86, 89, 92, 95, 98, 101, 104,
	107, 110, 114, 118, 121, 125, 129, 133, 137, 142,
	146, 151, 156, 161, 166, 172, 177, 183, 189, 195,
	201, 208, 215, 222, 229, 237, 245, 253, 261, 269,
	278, 287, 297, 306, 316, 327, 337, 348, 360, 371,
	383, 395, 408, 421, 434, 448, 462, 477, 491, 506,
	522, 538, 554, 571, 588, 605, 623, 641, 659, 677,
	696, 716, 735, 755, 775, 795, 816, 836, 857, 878,
	900, 921, 942, 964, 985, 1007, 1028, 1050, 1071, 1093,
	1114, 1135, 1156, 1177, 1197, 1218, 1238, 1258, 1277, 1296,
	1315, 1334, 1352, 1370, 1387, 1404, 1421, 1437, 1453, 1468,
	1483, 1498, 1512, 1525, 1538, 1551, 1563, 1575, 1586, 1597,
	1608, 1618, 1627, 1636, 1645, 1654, 1662, 1670, 1677, 1684,
	1691, 1697, 1703, 1709, 1714, 1719, 1724, 1729, 1733, 1738,
	1742, 1745, 1749, 1752, 1755, 1758,
};

static inline int lya_system_h_millic(int adc, int *temperature)
{
	unsigned int low = 0;
	unsigned int high = sizeof(lya_system_h_mv) / sizeof(lya_system_h_mv[0]) - 1;
	int mv;

	if (adc < 0 || adc > 4095)
		return -ERANGE;
	mv = adc * 1800 / 4095;
	if (mv < lya_system_h_mv[low] || mv > lya_system_h_mv[high])
		return -ERANGE;

	while (high - low > 1) {
		unsigned int mid = low + (high - low) / 2;

		if (mv < lya_system_h_mv[mid])
			high = mid;
		else
			low = mid;
	}

	/* Use the same millivolt conversion and interpolation as Huawei. */
	*temperature = (125 - (int)high) * 1000 +
		(lya_system_h_mv[high] - mv) * 1000 /
		(lya_system_h_mv[high] - lya_system_h_mv[low]);
	return 0;
}
#endif
