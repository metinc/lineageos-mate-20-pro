/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_GPU_VOTE_H
#define LYA_GPU_VOTE_H
#ifdef __KERNEL__
#include <linux/errno.h>
#include <linux/types.h>
#else
#include <errno.h>
#include <stdint.h>
typedef uint32_t u32;
#endif

/* Captured EMUI 9 OPP minimum and Huawei's 16 MHz voting ratio. The
 * write-enable mask updates vote-src-1 only, preserving thermal vote-src-2.
 * This value is a firmware vote, not a measurement of the physical clock.
 */
#define LYA_GPU_MIN_KHZ 139000U
#define LYA_GPU_208_KHZ 208000U
#ifdef CONFIG_HUAWEI_LYA_GPU_208_DIAG
#define LYA_GPU_SELECTED_KHZ LYA_GPU_208_KHZ
#else
#define LYA_GPU_SELECTED_KHZ LYA_GPU_MIN_KHZ
#endif
#define LYA_GPU_VOTE_REG 0x290U
#define LYA_GPU_RESULT_REG 0x2dcU

#ifdef CONFIG_HUAWEI_LYA_GPU_THERMAL
/* The LYA EMUI 9 live OPP table. Firmware handles voltage sequencing. */
static const u32 lya_gpu_opps_khz[] = {
	139000, 208000, 277000, 332000, 415000, 490000,
	538000, 586000, 644000, 682000, 720000,
};

static inline u32 lya_gpu_round_vote(u32 khz)
{
	unsigned int i;
	u32 rate = LYA_GPU_MIN_KHZ;

	for (i = 0; i < sizeof(lya_gpu_opps_khz) / sizeof(lya_gpu_opps_khz[0]); i++) {
		if (lya_gpu_opps_khz[i] > khz)
			break;
		rate = lya_gpu_opps_khz[i];
	}
	return rate;
}
#endif

static inline int lya_gpu_vote_encode(u32 khz, u32 *encoded)
{
	if (!encoded)
		return -EINVAL;
#ifdef CONFIG_HUAWEI_LYA_GPU_THERMAL
	if (khz != lya_gpu_round_vote(khz))
		return -ERANGE;
#else
	if (khz != LYA_GPU_MIN_KHZ
#ifdef CONFIG_HUAWEI_LYA_GPU_208_DIAG
	    && khz != LYA_GPU_208_KHZ
#endif
	   )
		return -ERANGE;
#endif
	*encoded = 0x00ff0000U | (khz / 16000U);
	return 0;
}

static inline int lya_gpu_min_vote(u32 khz, u32 *encoded)
{
	if (!encoded)
		return -EINVAL;
	if (khz != LYA_GPU_SELECTED_KHZ)
		return -ERANGE;
	*encoded = 0x00ff0000U | (khz / 16000U);
	return 0;
}
static inline u32 lya_gpu_vote_result(u32 reg)
{
	return ((reg >> 16) & 0xffU) * 16000U;
}
#endif
