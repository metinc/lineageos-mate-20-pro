/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_BOE_PCTRL_H
#define LYA_BOE_PCTRL_H
#include <linux/errno.h>
#include <linux/math64.h>
/* Actual Huawei pctrl_dphytx_stopcnt_config, installed primary command panel:
 * hbp=hfp=hpw=12, single DSI, pxl_clk_rate=320MHz (before LDI /3).
 */
static inline int lya_boe_pctrl_stop_count(unsigned long rate, unsigned int *count)
{
	if (!count || !rate || rate > 384000000UL) return -ERANGE;
	*count = div64_u64(41ULL * rate, 320000000);
	return *count ? 0 : -ERANGE;
}
#endif
