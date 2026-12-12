/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_DSS_BUS_DRAIN_API_H
#define LYA_DSS_BUS_DRAIN_API_H
struct lya_usb_voltage;

/* DSS NoC drain through the existing PMCTRL owner. The caller holds LDI
 * stopped and the DSS IRQ gated. On failure, do not access DSS registers or
 * release scanout buffers again in this boot. Does not change voltage votes.
 */
int lya_ldi_bus_drain(struct lya_usb_voltage *voltage);

#endif
