/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_CFC_CLOCK_CORE_H
#define LYA_CFC_CLOCK_CORE_H

#include "lya-usb-gates-core.h"

/* Reference clk_cssys_div: CRG0ec bit13 value1 is /2. Adopt only; never
 * select a divider or change the shared sysbus mux/PLL for this consumer.
 */
static inline bool lya_cfc_clock_config_valid(const struct lya_gate_io *io)
{
	u32 first = io->read(io->context, LYA_GATE_CRG, 0x0ec);
	u32 second = io->read(io->context, LYA_GATE_CRG, 0x0ec);

	return (first & 0x2000) && (second & 0x2000);
}

static inline int lya_cfc_clock_prepare(const struct lya_gate_io *io,
		const struct lya_gate_dependencies *dep, struct lya_gate_lease *lease)
{
	int ret;

	if (lease->poisoned)
		return -EIO;
	if (!lya_cfc_clock_config_valid(io))
		return -ERANGE;
	if (lease->voltage_held)
		return 0;
	ret = dep->parent_get(dep->context);
	if (ret)
		return ret;
	lease->pin_held = true;
	ret = dep->voltage_get(dep->context);
	if (ret) {
		/* The failed voltage operation may retain an uncertain own vote.
		 * Keep its extra parent reference until the reference boot returns.
		 */
		lease->poisoned = true;
		return ret;
	}
	lease->voltage_held = true;
	if (!lya_cfc_clock_config_valid(io)) {
		lease->poisoned = true;
		return -EAGAIN;
	}
	return 0;
}

/* The trace source must already be stopped. No physical clock register is
 * written; restore only this consumer's voltage field and parent pin.
 */
static inline int lya_cfc_clock_unprepare(const struct lya_gate_dependencies *dep,
					 struct lya_gate_lease *lease)
{
	int ret;

	if (lease->poisoned)
		return -EIO;
	if (lease->voltage_held) {
		ret = dep->voltage_put(dep->context);
		if (ret) {
			lease->poisoned = true;
			return ret;
		}
		lease->voltage_held = false;
	}
	if (lease->pin_held) {
		dep->parent_put(dep->context);
		lease->pin_held = false;
	}
	return 0;
}

#endif
