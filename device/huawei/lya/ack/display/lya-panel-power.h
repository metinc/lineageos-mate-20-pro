/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_PANEL_POWER_H
#define LYA_PANEL_POWER_H
struct device;
struct lya_panel_power;
struct lya_panel_power *lya_panel_power_get(struct device *dev);
int lya_panel_power_sleep_begin(struct lya_panel_power *p);
int lya_panel_power_off(struct lya_panel_power *p);
int lya_panel_power_on(struct lya_panel_power *p);
#endif
