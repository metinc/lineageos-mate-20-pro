/* SPDX-License-Identifier: GPL-2.0-only */
/* Read only while the CPU owns the skb, before mapping or after unmapping. */
#ifndef LYA_PCIE_MGMT_TRACE_H
#define LYA_PCIE_MGMT_TRACE_H
#include "frw_ext_if.h"

static inline void lya_pcie_trace_mgmt(const char *stage, oal_netbuf_stru *skb, int queue)
{
#ifdef CONFIG_LYA_HI1103_PACKET_TRACE
    const struct hcc_header *hdr;
    const struct frw_hcc_extend_hdr *ext;
    unsigned int offset;

    if (oal_netbuf_len(skb) < HCC_HDR_TOTAL_LEN)
        return;
    hdr = (const void *)oal_netbuf_data(skb);
    offset = HCC_HDR_LEN + hdr->pad_hdr;
    if (hdr->main_type != HCC_ACTION_TYPE_WIFI ||
        offset + sizeof(*ext) > HCC_HDR_TOTAL_LEN)
        return;
    ext = (const void *)(oal_netbuf_data(skb) + offset);
    /* Both compared Huawei hosts declare WLAN_CTX MGMT as subtype zero. */
    if (ext->en_nest_type != FRW_EVENT_TYPE_WLAN_CTX || ext->uc_nest_sub_type != 0)
        return;
    pr_info_ratelimited("lya-pcie-mgmt: stage=%s seq=%u vap=%u queue=%d bytes=%u payload=%u pad=%u\n",
        stage, hdr->seq, ext->vap_id, queue,
        (unsigned int)oal_netbuf_len(skb), hdr->pay_len, hdr->pad_hdr);
#endif
}
#endif
