/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef _LYA_USB_GATES_H
#define _LYA_USB_GATES_H

#define LYA_USB_CLK_HCLK 0
#define LYA_USB_CLK_TCXO 1
#define LYA_USB_CLK_ACLK 2
#define LYA_USB_CLK_REF 3
#define LYA_USB_CLK_USB2REF 4
#define LYA_USB_CLK_COUNT 5

/* Additional aliases only on hisilicon,kirin980-usb-ufs-clocks.
 * Public indices are independent of the provider's private node enum.
 */
#define LYA_SHARED_CLK_PPLL0 5
#define LYA_SHARED_CLK_SYS_INI 6
#define LYA_SHARED_CLK_UFS_SUBSYS 7
#define LYA_SHARED_CLK_COUNT 8
/* Present only with the explicit hisilicon,enable-cfc-clock board property. */
#define LYA_SHARED_CLK_CFC_AT 8
#define LYA_SHARED_CFC_CLK_COUNT 9
/* Explicit inherited-state-only LDI diagnostic output. */
#define LYA_SHARED_CLK_PPLL2 9
#define LYA_SHARED_LDI_CLK_COUNT 10
/* Present with hisilicon,enable-modem-clocks. */
#define LYA_SHARED_CLK_IPF 10
#define LYA_SHARED_CLK_PSAM 11
#define LYA_SHARED_CLK_SOCP 12
#define LYA_SHARED_MODEM_CLK_COUNT 13

#ifndef __DTS__
struct clk;
/* Read-only, sticky provider-wide transition fault; accepts any output handle. */
int lya_usb_clocks_health(struct clk *known_output);
/* Private consumer handle to the existing SYSBUS node; caller clk_put(). */
struct clk *lya_dss_sysbus_clock_get(struct clk *known_output);
/* Rejects every handle except the extended provider's UFS subsystem output. */
int lya_ufs_subsystem_clock_health(struct clk *clock);
/* Exact CFC AT/APB handles, held voltage and inherited divider; no sleep. */
int lya_cfc_clocks_health(struct clk *at, struct clk *apb);
/* Verifies the local CCF lease and current registers, not firmware ownership. */
int lya_ldi_ppll2_health(struct clk *clock);
#endif

#endif
