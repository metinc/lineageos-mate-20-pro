/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_HI1103_SCAN_ABI_H
#define LYA_HI1103_SCAN_ABI_H

#include "board.h"

#ifndef _PRE_WLAN_FEATURE_M2S
#error "The verified HI1103 scan trailer requires the M2S firmware layout"
#endif

/* EMUI 9 HI1103 scan trailer: RSSI, type, 3 reserved bytes, two RSSIs,
 * 2 reserved bytes, and (with M2S) NSS/opmode/sounding dimensions. */
#define LYA_HI1103_SCAN_TAIL_SIZE 15U

static inline unsigned int lya_scan_tail_size(void)
{
	return get_hi110x_subchip_type() == BOARD_VERSION_HI1103 ?
		LYA_HI1103_SCAN_TAIL_SIZE : sizeof(mac_scanned_result_extend_info_stru);
}

static inline void lya_scan_decode_legacy(mac_scanned_result_extend_info_stru *dst,
					  const unsigned char *src)
{
	memset(dst, 0, sizeof(*dst));
	memcpy(&dst->l_rssi, src, sizeof(dst->l_rssi));
	dst->en_bss_type = src[4];
	dst->rssi[0] = (int8_t)src[8];
	dst->rssi[1] = (int8_t)src[9];
	dst->en_support_max_nss = src[12];
#ifdef _PRE_WLAN_FEATURE_M2S
	dst->en_support_opmode = src[13];
	dst->uc_num_sounding_dim = src[14];
#endif
}

#endif
