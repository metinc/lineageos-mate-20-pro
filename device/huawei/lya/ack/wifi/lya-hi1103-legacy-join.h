/* SPDX-License-Identifier: GPL-2.0-only */
/* Serialize the EMUI 9 HI1103 join-register event without newer tail fields. */
#ifndef LYA_HI1103_LEGACY_JOIN_H
#define LYA_HI1103_LEGACY_JOIN_H

struct lya_hi1103_join_wire {
    uint8_t bssid[WLAN_MAC_ADDR_LEN];
    uint16_t beacon_period;
    uint8_t channel[4];
    uint32_t beacon_filter;
    uint32_t non_frame_filter;
    uint8_t ssid[WLAN_SSID_MAX_LEN];
    uint8_t dtim_period;
    uint8_t forty_mhz;
    uint8_t reserved;
    dmac_set_rate_stru min_rate;
};

static bool lya_hi1103_make_join_wire(struct lya_hi1103_join_wire *out,
                                      const dmac_ctx_join_req_set_reg_stru *in)
{
    /* HI1103's legacy OFDM hardware rate values, ordered by the newer
     * host's 6, 9, 12, 18, 24, 36, 48 and 54 Mbps indices. */
    static const uint8_t legacy_ofdm[] = { 0x0b, 0x0f, 0x0a, 0x0e,
                                           0x09, 0x0d, 0x08, 0x0c };
    BUILD_BUG_ON(WLAN_SSID_MAX_LEN != 33);
    BUILD_BUG_ON(sizeof(dmac_set_rate_stru) != 4);
    BUILD_BUG_ON(offsetof(struct lya_hi1103_join_wire, min_rate) != 56);
    BUILD_BUG_ON(sizeof(struct lya_hi1103_join_wire) != 60);
    memset(out, 0, sizeof(*out));
    memcpy(out->bssid, in->auc_bssid, sizeof(out->bssid));
    out->beacon_period = in->us_beacon_period;
    out->channel[0] = in->st_current_channel.uc_chan_number;
    out->channel[1] = in->st_current_channel.en_band;
    out->channel[2] = in->st_current_channel.en_bandwidth;
    out->channel[3] = in->st_current_channel.uc_chan_idx;
    out->beacon_filter = in->beacon_filter;
    out->non_frame_filter = in->non_frame_filter;
    memcpy(out->ssid, in->auc_ssid, sizeof(out->ssid));
    out->dtim_period = in->uc_dtim_period;
    out->forty_mhz = in->en_dot11FortyMHzOperationImplemented;
    out->min_rate = in->st_min_rate;
    if (out->min_rate.un_capable_flag.st_capable.bit_support_11ag) {
        uint8_t index = out->min_rate.uc_min_rate[1];

        if (index >= sizeof(legacy_ofdm))
            return false;
        out->min_rate.uc_min_rate[1] = legacy_ofdm[index];
    }
    return true;
}
#endif
