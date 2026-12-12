/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_HI1103_POWER_H
#define LYA_HI1103_POWER_H

#include <linux/clk.h>
#include <linux/gpio/consumer.h>

/*
 * Diagnostic WLAN-only ownership: Bluetooth/GNSS users are not supported.
 * Caller owns GPIO descriptors, sets output directions and enables required
 * shared supplies before chip_on; GPIO values use active-high polarity.
 */
struct lya_hi1103_power {
	struct gpio_desc *chip_enable;
	struct gpio_desc *wlan_enable;
	struct gpio_desc *bfg_enable;
	struct gpio_desc *host_wakeup;
	struct clk *clk32k;
	bool chip_on;
	bool wlan_on;
	bool bfg_on;
};

int lya_hi1103_chip_on(struct lya_hi1103_power *p);
/* This is the PCIe endpoint-power callback, not an independent probe. */
int lya_hi1103_wlan_on(struct lya_hi1103_power *p);
int lya_hi1103_bfg_on(struct lya_hi1103_power *p);
void lya_hi1103_wlan_off(struct lya_hi1103_power *p);
void lya_hi1103_chip_off(struct lya_hi1103_power *p);

#endif
