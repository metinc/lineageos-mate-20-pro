/* SPDX-License-Identifier: GPL-2.0-only */
/* Opt-in experiment on the private join-request copy, not the scan cache.
 * Disable and recreate the WLAN VAP after changing this setting.
 */
#ifndef LYA_HI1103_JOIN_CONTROL_H
#define LYA_HI1103_JOIN_CONTROL_H
#include <linux/moduleparam.h>

static bool lya_force_join20;
module_param_named(lya_join20, lya_force_join20, bool, 0644);
MODULE_PARM_DESC(lya_join20, "Diagnostic 5-GHz join bandwidth cap; recreate WLAN VAP after changing");

static void lya_hi1103_limit_join(hmac_join_req_stru *request)
{
    mac_bss_dscr_stru *bss = &request->st_bss_dscr;

    if (!READ_ONCE(lya_force_join20) || bss->st_channel.en_band != WLAN_BAND_5G)
        return;
    pr_info_ratelimited("lya-hi1103-join-control: channel=%u old_bw=%u new_bw=0\n",
        bss->st_channel.uc_chan_number, bss->en_channel_bandwidth);
    bss->en_bw_cap = WLAN_BW_CAP_20M;
    bss->en_channel_bandwidth = WLAN_BAND_WIDTH_20M;
    bss->st_channel.en_bandwidth = WLAN_BAND_WIDTH_20M;
}
#endif
