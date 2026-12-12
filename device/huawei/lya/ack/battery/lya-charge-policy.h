/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_CHARGE_POLICY_H
#define LYA_CHARGE_POLICY_H

/* Normal 4.40V / temperature-derated 4.20V policy. No temperature or cable observation can
 * increase the USB gadget's source allowance.
 */
struct lya_charge_policy {
	int cold, hot, overvoltage, derated;
	int voltage_mv;
};

static inline int lya_charge_input_limit(int source_ma)
{
	return source_ma >= 500 ? 470 : source_ma >= 100 ? 100 : 0;
}

static inline int lya_charge_current_limit(int source_ma, int derated)
{
	if (source_ma < 100)
		return 0;
	return source_ma >= 500 && !derated ? 400 : 100;
}

static inline int lya_charge_policy_update(struct lya_charge_policy *p,
		int valid, int online, int fault, int temperature_decic, int voltage_uv)
{
	if (!valid) {
		p->cold = p->hot = p->overvoltage = p->derated = 1;
		return 0;
	}
	if (temperature_decic <= 0)
		p->cold = 1;
	else if (temperature_decic >= 20)
		p->cold = 0;
	if (temperature_decic >= 450)
		p->hot = 1;
	else if (temperature_decic <= 430)
		p->hot = 0;
	if (temperature_decic < 100 || temperature_decic >= 400)
		p->derated = 1;
	else if (temperature_decic >= 120 && temperature_decic <= 380)
		p->derated = 0;
	p->voltage_mv = p->derated ? 4200 : 4400;
	if (voltage_uv >= (p->voltage_mv + 50) * 1000)
		p->overvoltage = 1;
	else if (voltage_uv <= (p->voltage_mv - 50) * 1000)
		p->overvoltage = 0;
	return online && !fault && !p->cold && !p->hot && !p->overvoltage ? 100 : 0;
}
/* Diagnostic restrictions compose with the real policy, never replace it. */
static inline void lya_charge_policy_restrict(struct lya_charge_policy *p,
		int temperature_decic, int voltage_uv, int source_ma,
		int *current_ma, int *voltage_mv)
{
	int target = lya_charge_policy_update(p, 1, 1, 0, temperature_decic, voltage_uv);

	if (target)
		target = lya_charge_current_limit(source_ma, p->derated);
	if (target < *current_ma)
		*current_ma = target;
	if (p->voltage_mv < *voltage_mv)
		*voltage_mv = p->voltage_mv;
}
#endif
