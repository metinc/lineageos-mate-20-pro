/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_DSS_POWER_H
#define LYA_DSS_POWER_H
struct device;
/* Pins firmware parent domains and adopts boot-powered DSS. Built-in lifetime
 * ownership; does not permit cold DSS power-off or release any scanout buffer.
 */
int lya_dss_power_pin(struct device *consumer);
/* Also requires the private DSS CCF tree; refuses power-only profiles. */
int lya_dss_power_clocks_pin(struct device *consumer);
#endif
