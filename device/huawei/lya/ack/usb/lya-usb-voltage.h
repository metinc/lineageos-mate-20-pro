/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef _LYA_USB_VOLTAGE_H
#define _LYA_USB_VOLTAGE_H

#include <linux/types.h>

struct device;
struct lya_usb_voltage;

/* All calls sleep. Consumer property: hisilicon,usb-voltage = <&provider>. */
struct lya_usb_voltage *devm_lya_usb_voltage_get(struct device *consumer);
int lya_usb_voltage_enable(struct lya_usb_voltage *voltage);
/* Stop USB clocks first. Preserves the USB request inherited on first enable. */
int lya_usb_voltage_disable(struct lya_usb_voltage *voltage);

/* CFC ID19 uses its own state/mask through the same serialized MMIO owner. */
struct lya_usb_voltage *devm_lya_cfc_voltage_get(struct device *consumer);
int lya_cfc_voltage_enable(struct lya_usb_voltage *voltage);
int lya_cfc_voltage_disable(struct lya_usb_voltage *voltage);
/* Non-sleeping status check; it cannot acquire or release a voltage vote. */
int lya_cfc_voltage_health(struct lya_usb_voltage *voltage);

/* LDI0 ID33: shared PMCTRL owner; callers must stop the fast clock first. */
struct lya_usb_voltage *devm_lya_ldi_voltage_get(struct device *consumer);
int lya_ldi_voltage_enable(struct lya_usb_voltage *voltage);
int lya_ldi_voltage_disable(struct lya_usb_voltage *voltage);
int lya_ldi_voltage_health(struct lya_usb_voltage *voltage);

enum lya_modem_mailbox_route {
	LYA_MODEM_MAILBOX_LPM3,
	LYA_MODEM_MAILBOX_HIFI,
};

bool lya_modem_mailbox_ready(void);
int lya_modem_mailbox_xfer(enum lya_modem_mailbox_route route, u32 request, u32 *reply);
int lya_hifi_audio_mailbox_kick(void);

/* Poll the ISP's dedicated receive mailbox while the camera owner is active. */
int lya_hisp200_mailbox_receive(struct lya_usb_voltage *voltage, u32 *message);
int lya_hisp200_mailbox_kick_tx(struct lya_usb_voltage *voltage);

#endif
