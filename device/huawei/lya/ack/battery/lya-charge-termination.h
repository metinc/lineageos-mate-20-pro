/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_CHARGE_TERMINATION_H
#define LYA_CHARGE_TERMINATION_H

#define LYA_CHARGE_TERM_WINDOW_MV 100

struct lya_charge_termination {
	unsigned long long since, last;
	int tracking, armed, done, voltage_mv;
};

/* Huawei qualifies both signed battery currents below the battery's iterm;
 * Hi6523's 400mA minimum hardware threshold alone cannot establish taper.
 * Thirty seconds of fresh samples cannot be shortened by extra poll requests.
 * Both Huawei Hi6523 drivers arm only above CV minus 100 mV. An armed DONE
 * phase may relax to that boundary. While hardware remains DONE, a load that
 * draws battery current does not invalidate the completed charge. A subsequent
 * recharge starts fresh taper qualification.
 */
static inline int lya_charge_termination_update(struct lya_charge_termination *p,
		int enabled, int voltage_uv, int voltage_mv, int current_out_ua,
		int average_out_ua, int limit_ua, int input_current_limited, int charge_done,
		unsigned long long seconds)
{
	int floor_uv = (voltage_mv - LYA_CHARGE_TERM_WINDOW_MV) * 1000;

	if (!enabled || limit_ua < 50000 || limit_ua > 400000 ||
	    current_out_ua <= -limit_ua || average_out_ua <= -limit_ua ||
	    (p->tracking && (p->voltage_mv != voltage_mv || seconds < p->last ||
			    seconds - p->last > 10)))
		goto reset;
	if (charge_done) {
		if (!p->armed || voltage_uv < floor_uv)
			goto reset;
		p->done = 1;
		p->last = seconds;
		return 1;
	}
	if (voltage_uv <= floor_uv || input_current_limited ||
	    current_out_ua >= 10000 || average_out_ua >= 10000)
		goto reset;
	if (!p->tracking || p->done) {
		p->tracking = 1;
		p->done = 0;
		p->since = seconds;
		p->voltage_mv = voltage_mv;
	}
	p->last = seconds;
	p->armed = seconds - p->since >= 30;
	return p->armed;
reset:
	*p = (struct lya_charge_termination) { 0 };
	return 0;
}
#endif
