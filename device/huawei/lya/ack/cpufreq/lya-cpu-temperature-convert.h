/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_CPU_TEMPERATURE_CONVERT_H
#define LYA_CPU_TEMPERATURE_CONVERT_H
#ifdef __KERNEL__
#include <linux/errno.h>
#else
#include <errno.h>
#endif

/* Huawei's integer-degree TSENS calibration for the captured LYA DT. */
static inline int lya_cpu_temperature_convert(unsigned long raw, int *millic)
{
	if (!millic)
		return -EINVAL;
	if (raw < 109 || raw > 907)
		return -ERANGE;
	*millic = ((int)(raw - 109) * 165 / 798 - 40) * 1000;
	return 0;
}

/* GPU sensor 2 is a PVT sensor, with different captured DT calibration. */
static inline int lya_gpu_temperature_convert(unsigned long raw, int *millic)
{
	if (!millic)
		return -EINVAL;
	if (raw < 500 || raw > 851)
		return -ERANGE;
	*millic = ((int)(raw - 500) * 165 / 351 - 40) * 1000;
	return 0;
}
#endif
