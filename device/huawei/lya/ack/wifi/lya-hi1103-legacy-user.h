/* SPDX-License-Identifier: GPL-2.0-only */
/* Serialize the user-add event's VHT fields for the EMUI 9 HI1103 ABI. */
#ifndef LYA_HI1103_LEGACY_USER_H
#define LYA_HI1103_LEGACY_USER_H

static void lya_hi1103_legacy_user(dmac_ctx_add_user_stru *wire)
{
    uint8_t *vht = (uint8_t *)&wire->st_vht_hdl;
    uint16_t rx = wire->st_vht_hdl.bit_rx_highest_rate;
    uint16_t tx = wire->st_vht_hdl.bit_tx_highest_rate;

    /* The reference uses two separately padded little-endian 16-bit rates;
     * the newer host packs the same 13-bit values into one 32-bit field. */
    BUILD_BUG_ON(offsetof(mac_vht_hdl_stru, st_tx_max_mcs_map) != 8);
    BUILD_BUG_ON(offsetof(mac_vht_hdl_stru, st_rx_max_mcs_map) != 10);
    BUILD_BUG_ON(offsetof(mac_vht_hdl_stru, en_vht_capable) != 16);
    vht[7] &= 0x3f; /* The older ABI reserves the two extension bits. */
    vht[12] = rx;
    vht[13] = rx >> 8;
    vht[14] = tx;
    vht[15] = tx >> 8;
    /* These bytes were reserved in the old HT and user structures. */
    wire->st_ht_hdl.uc_chan_center_freq_seg2 = 0;
    wire->lut_index = 0;
}
#endif
