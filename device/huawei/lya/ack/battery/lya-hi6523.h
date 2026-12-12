/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_HI6523_H
#define LYA_HI6523_H
#include <linux/types.h>

#define LYA_HI6523_PHASE_FAST 2

/* Official Kirin980 soc_schargerV300_interface.h, STATUS0/STATUS1.
 * Keep observations separate from final Android charging/plug classification.
 */
struct lya_hi6523_status {
	bool buck_ok, charge_done, watchdog_fault, otg_on;
	bool thermal_limited, input_current_limited, input_voltage_limited;
	bool battery_fet_overcurrent;
	u8 charge_phase;
};

static inline void lya_hi6523_decode(u8 status0, u8 status1,
				   struct lya_hi6523_status *status)
{
	status->buck_ok = !!(status0 & 0x80);
	status->charge_phase = (status0 >> 4) & 3;
	status->charge_done = status->charge_phase == 3;
	status->watchdog_fault = !(status1 & 0x02);
	status->otg_on = !!(status0 & 0x40);
	status->thermal_limited = !!(status0 & 0x02);
	status->input_current_limited = !!(status0 & 0x08);
	status->input_voltage_limited = !!(status0 & 0x04);
	status->battery_fet_overcurrent = !!(status1 & 0x08);
}

#endif
