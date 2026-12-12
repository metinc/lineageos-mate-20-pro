/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_WIFI_NVE_H
#define LYA_WIFI_NVE_H

struct device;

/* Process context; the caller owns dev until lya_wifi_nve_release(). */
int lya_wifi_nve_load(struct device *dev);
void lya_wifi_nve_release(void);

#endif
