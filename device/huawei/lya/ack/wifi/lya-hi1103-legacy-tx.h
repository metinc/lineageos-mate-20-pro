/* SPDX-License-Identifier: GPL-2.0-only */
/* Translate the HI1105 host's 19-byte TX control prefix to the HI1103
 * EMUI 9 firmware layout. The host skb control block itself is unchanged.
 */
#ifndef LYA_HI1103_LEGACY_TX_H
#define LYA_HI1103_LEGACY_TX_H

static void lya_hi1103_legacy_tx_cb(uint8_t *wire, const mac_tx_ctl_stru *tx)
{
    uint32_t timestamp_us = (uint32_t)tx->us_timestamp_ms * 1000U;

    BUILD_BUG_ON(offsetof(mac_tx_ctl_stru, st_expand_cb) != 19);
    /* Byte 12: legacy AMSDU and Ethernet-header flags replace the newer
     * TCP-ACK and RTSP flags. The 1103 encoder includes the Ethernet header
     * exactly when its large-AMSDU level is nonzero. */
    wire[11] = (wire[11] & 0x9f) |
               (tx->bit_is_large_skb_amsdu ? 0x20 : 0) |
               (tx->bit_large_amsdu_level ? 0x40 : 0);
    /* Bytes 13–16 were a little-endian 32-bit microsecond timestamp. */
    wire[12] = timestamp_us;
    wire[13] = timestamp_us >> 8;
    wire[14] = timestamp_us >> 16;
    wire[15] = timestamp_us >> 24;
    /* Legacy algorithm tag is a byte; discard the newer HID2D delay bits. */
    wire[17] = tx->uc_alg_frame_tag;
    /* Byte 19: alignment in bits 0–1 and TCP ACK in bit 2. */
    wire[18] = tx->bit_align_padding | (tx->bit_is_tcp_ack ? 0x04 : 0);
}
#endif
