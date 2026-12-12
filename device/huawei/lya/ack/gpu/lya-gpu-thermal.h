/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_GPU_THERMAL_H
#define LYA_GPU_THERMAL_H

#define LYA_GPU_WARM_STEP_KHZ 538000U
#define LYA_GPU_HOT_STEP_KHZ 490000U
#define LYA_GPU_NEAR_TRIP_KHZ 415000U
#define LYA_GPU_BIG_CPU_CAP_KHZ 2112000U
#define LYA_GPU_HEADROOM_RECOVERY_MC 67000
#define LYA_GPU_HEADROOM_RECOVERY_MS 2000
#define LYA_GPU_HEADROOM_REVIEW_MS 800
#define LYA_GPU_DEFAULT_TRIP_MC 70000
#define LYA_GPU_STOCK_TARGET_MC 80000
#define LYA_GPU_STOCK_TRIP_MC 82000
#define LYA_GPU_COOLING_HYSTERESIS_MC 5000

/* Give the warm CPU cluster headroom during sustained graphics demand. */
static inline int lya_gpu_cpu_budget_requested(int capped, unsigned int requested_khz)
{
	return capped ? requested_khz > LYA_GPU_NEAR_TRIP_KHZ :
			requested_khz >= LYA_GPU_WARM_STEP_KHZ;
}

static inline int lya_gpu_cpu_budget(int capped, unsigned int requested_khz,
				     int cpu_temperature_mc)
{
	return lya_gpu_cpu_budget_requested(capped, requested_khz) &&
	       (capped ? cpu_temperature_mc > 59000 : cpu_temperature_mc >= 63000);
}

/* Step down through stock OPPs before reaching the hard cooling trip. */
static inline unsigned int lya_gpu_soft_cap(unsigned int cap_khz, int temperature_mc)
{
	if (temperature_mc >= 68000 ||
	    (cap_khz == LYA_GPU_NEAR_TRIP_KHZ && temperature_mc > 66000))
		return LYA_GPU_NEAR_TRIP_KHZ;
	if (temperature_mc >= 65000)
		return LYA_GPU_HOT_STEP_KHZ;
	if (temperature_mc <= 56000)
		return 0;
	if ((!cap_khz && temperature_mc >= 60000) ||
	    (cap_khz == LYA_GPU_HOT_STEP_KHZ && temperature_mc <= 61000))
		return LYA_GPU_WARM_STEP_KHZ;
	return cap_khz;
}

/* Use intermediate stock OPPs as the GPU approaches the independent trip. */
static inline unsigned int lya_gpu_headroom_cap(unsigned int cap_khz,
					       int temperature_mc)
{
	if (temperature_mc >= 69000 ||
	    (cap_khz == LYA_GPU_NEAR_TRIP_KHZ && temperature_mc >= 68000))
		return LYA_GPU_NEAR_TRIP_KHZ;
	if (temperature_mc >= 68000 ||
	    (cap_khz == LYA_GPU_HOT_STEP_KHZ && temperature_mc >= 67000))
		return LYA_GPU_HOT_STEP_KHZ;
	if (temperature_mc >= 67000 ||
	    (cap_khz == LYA_GPU_WARM_STEP_KHZ && temperature_mc >= 66000))
		return LYA_GPU_WARM_STEP_KHZ;
	if (temperature_mc >= 65000 || (cap_khz == 586000 && temperature_mc >= 64000))
		return 586000;
	if (temperature_mc >= 62000 || (cap_khz == 644000 && temperature_mc >= 61000))
		return 644000;
	if (temperature_mc >= 60000 || (cap_khz == 682000 && temperature_mc >= 59000))
		return 682000;
	return 0;
}

#ifdef CONFIG_HUAWEI_LYA_GPU_THERMAL
struct lya_gpu_headroom_feedback {
	unsigned long reviewed_at;
	int reviewed_mc;
	unsigned int raises;
	unsigned int reductions;
};

static inline unsigned int lya_gpu_headroom_feedback_cap(struct lya_gpu_headroom_feedback *feedback,
							 unsigned int cap_khz, unsigned int requested_khz,
							 int temp, unsigned long now, unsigned long interval)
{
	unsigned int ceiling, next, i;

	if (temp < 65000 || requested_khz <= LYA_GPU_NEAR_TRIP_KHZ) {
		feedback->reviewed_mc = 0;
		return lya_gpu_headroom_cap(cap_khz, temp);
	}
	/* Enforce the temperature ceiling immediately, including between reviews. */
	ceiling = lya_gpu_headroom_cap(0, temp);
	if (!feedback->reviewed_mc || !cap_khz || cap_khz > ceiling) {
		feedback->reviewed_at = now;
		feedback->reviewed_mc = temp;
		return cap_khz && cap_khz < ceiling ? cap_khz : ceiling;
	}
	if (now - feedback->reviewed_at < interval)
		return cap_khz;

	next = cap_khz;
	if (temp >= 68000 && temp >= feedback->reviewed_mc && cap_khz > LYA_GPU_NEAR_TRIP_KHZ) {
		next = lya_gpu_round_vote(cap_khz - 1);
		feedback->reductions++;
	} else if (temp <= 67000 && temp <= feedback->reviewed_mc && cap_khz < ceiling &&
		   cap_khz < requested_khz) {
		for (i = 0; i < sizeof(lya_gpu_opps_khz) / sizeof(lya_gpu_opps_khz[0]); i++) {
			if (lya_gpu_opps_khz[i] > cap_khz) {
				next = lya_gpu_opps_khz[i];
				break;
			}
		}
		feedback->raises++;
	}
	feedback->reviewed_at = now;
	feedback->reviewed_mc = temp;
	return next;
}
#endif

static inline unsigned int lya_gpu_thermal_poll_ms(int headroom_active,
						  unsigned int requested_khz)
{
	return headroom_active && requested_khz > LYA_GPU_NEAR_TRIP_KHZ ? 200 : 1000;
}

/* Keep the independent 85 C shutdown alongside the cooling vote. */
static inline int lya_gpu_thermal_limit(int limited, int temperature_mc, int trip_mc)
{
	if (temperature_mc >= trip_mc)
		return 1;
	if (temperature_mc <= trip_mc - LYA_GPU_COOLING_HYSTERESIS_MC)
		return 0;
	return limited;
}

static inline unsigned int lya_gpu_stock_soft_cap(int temperature_mc)
{
	if (temperature_mc >= LYA_GPU_STOCK_TRIP_MC - 1000)
		return 586000;
	if (temperature_mc >= LYA_GPU_STOCK_TARGET_MC)
		return 682000;
	return 0;
}

/* Give each step 2 C of hysteresis before restoring a higher vote. */
static inline unsigned int lya_gpu_stock_smooth_cap(unsigned int cap_khz,
						   int temperature_mc)
{
	if (temperature_mc >= 81000 ||
	    (cap_khz == LYA_GPU_WARM_STEP_KHZ && temperature_mc > 79000))
		return LYA_GPU_WARM_STEP_KHZ;
	if (temperature_mc >= 79000 ||
	    (cap_khz && cap_khz <= 644000 && temperature_mc > 77000))
		return 644000;
	if (temperature_mc >= 78000 || (cap_khz && temperature_mc > 76000))
		return 682000;
	return 0;
}

static inline unsigned int lya_gpu_thermal_target(unsigned long state, int limited,
						   unsigned int cap_khz,
						   unsigned int requested_khz)
{
	if (state || limited)
		return LYA_GPU_MIN_KHZ;
	return cap_khz && requested_khz > cap_khz ? cap_khz : requested_khz;
}
#endif
