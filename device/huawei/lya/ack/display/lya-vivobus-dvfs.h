/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_VIVOBUS_DVFS_H
#define LYA_VIVOBUS_DVFS_H
struct lya_usb_voltage;
/* Sleepable, serialized lifetime pin of the installed shared DVFS command12.
 * Firmware ACK is not a parent-domain, leaf-clock or voltage lease.
 */
int lya_vivobus_dvfs_pin(struct lya_usb_voltage *owner);
#endif
