/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_CPU_VOTE_GUARD_H
#define LYA_CPU_VOTE_GUARD_H
#define LYA_VOTE_THROTTLE_MC 75000
#define LYA_VOTE_RELEASE_MC 70000
#define LYA_VOTE_SHUTDOWN_MC 105000
#define LYA_VOTE_STOCK_FALLBACK_MC 80000

enum lya_cpu_vote_limit {
	LYA_CPU_VOTE_UNLIMITED,
	LYA_CPU_VOTE_WARM,
	LYA_CPU_VOTE_MINIMUM,
};

struct lya_cpu_vote_guard {
	enum lya_cpu_vote_limit limited;
	int stock_cooling;
};

static inline unsigned int lya_cpu_vote_cap(const struct lya_cpu_vote_guard *g,
					     unsigned int domain)
{
	static const unsigned int minimum_khz[] = { 830000, 826000, 1460000 };
	static const unsigned int warm_khz[] = { 1613000, 1594000, 2304000 };

	if (g->limited == LYA_CPU_VOTE_MINIMUM)
		return minimum_khz[domain];
	if (g->limited == LYA_CPU_VOTE_WARM)
		return warm_khz[domain];
	return ~0U;
}

static inline int lya_cpu_vote_guard_update(struct lya_cpu_vote_guard *g,
		int error0, int temp0, int error1, int temp1)
{
	int temperature = temp0 > temp1 ? temp0 : temp1;

	if ((!error0 && temp0 >= LYA_VOTE_SHUTDOWN_MC) ||
	    (!error1 && temp1 >= LYA_VOTE_SHUTDOWN_MC)) {
		g->limited = LYA_CPU_VOTE_MINIMUM;
		return 1;
	}
	if (error0 || error1) {
		g->limited = LYA_CPU_VOTE_MINIMUM;
		return 0;
	}

	if (g->stock_cooling) {
		if (temperature >= LYA_VOTE_STOCK_FALLBACK_MC ||
		    (g->limited == LYA_CPU_VOTE_MINIMUM && temperature >= 77000))
			g->limited = LYA_CPU_VOTE_MINIMUM;
		else if (temperature >= LYA_VOTE_THROTTLE_MC ||
			 (g->limited && temperature >= 73000))
			g->limited = LYA_CPU_VOTE_WARM;
		else
			g->limited = LYA_CPU_VOTE_UNLIMITED;
	} else if (temperature >= LYA_VOTE_THROTTLE_MC) {
		g->limited = LYA_CPU_VOTE_MINIMUM;
	} else if (temperature < LYA_VOTE_RELEASE_MC) {
		g->limited = LYA_CPU_VOTE_UNLIMITED;
	}
	return 0;
}
#endif
