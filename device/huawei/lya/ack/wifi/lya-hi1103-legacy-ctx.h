/* SPDX-License-Identifier: GPL-2.0-only */
/* The Huawei 4.9 HI1103 host retained a default-VO event that the later
 * host removed. Calibration and other later IDs also depend on feature flags;
 * translate them only for the compared reference feature configuration.
 */
#ifndef LYA_HI1103_LEGACY_CTX_H
#define LYA_HI1103_LEGACY_CTX_H

static uint8_t lya_hi1103_legacy_ctx_subtype(uint8_t type, uint8_t subtype)
{
    if (type != FRW_EVENT_TYPE_WLAN_CTX)
        return subtype;
    switch (subtype) {
    case DMAC_WLAN_CTX_EVENT_SUB_TYPE_SWITCH_TO_NEW_CHAN:
        return 15;
    case DMAC_WALN_CTX_EVENT_SUB_TYPR_SELECT_CHAN:
        return 16;
    case DMAC_WALN_CTX_EVENT_SUB_TYPR_DISABLE_TX:
        return 17;
    case DMAC_WALN_CTX_EVENT_SUB_TYPR_ENABLE_TX:
        return 18;
    case DMAC_WLAN_CTX_EVENT_SUB_TYPR_RESTART_NETWORK:
        return 19;
#if defined(_PRE_WLAN_FEATURE_DFS) && !defined(_PRE_WLAN_FEATURE_OFFCHAN_CAC) && \
    defined(_PRE_WLAN_FEATURE_EDCA_OPT_AP) && defined(_PRE_WLAN_FEATURE_IP_FILTER) && \
    defined(_PRE_WLAN_FEATURE_APF)
    case DMAC_WLAN_CTX_EVENT_SUB_TYPR_DFS_TEST:
        return 20;
    case DMAC_WALN_CTX_EVENT_SUB_TYPR_DFS_CAC_CTRL_TX:
        return 21;
    case DMAC_WLAN_CTX_EVENT_SUB_TYPR_EDCA_OPT:
        return 22;
    case DMAC_WLAN_CTX_EVENT_SUB_TYPE_CALI_HMAC2DMAC:
        return 23;
    case DMAC_WLAN_CTX_EVENT_SUB_TYPE_DSCR_OPT:
        return 24;
    case DMAC_WLAN_CTX_EVENT_SUB_TYPE_CALI_MATRIX_HMAC2DMAC:
        return 25;
    case DMAC_WLAN_CTX_EVENT_SUB_TYPE_APP_IE_H2D:
        return 26;
    case DMAC_WLAN_CTX_EVENT_SUB_TYPE_IP_FILTER:
        return 27;
    case DMAC_WLAN_CTX_EVENT_SUB_TYPE_APF_CMD:
        return 28;
#endif
    default:
        return subtype;
    }
}
#endif
