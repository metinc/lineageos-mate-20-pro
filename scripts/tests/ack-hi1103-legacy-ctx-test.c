#include <assert.h>
#include <stdint.h>

enum {
    FRW_EVENT_TYPE_WLAN_CTX = 3,
    DMAC_WLAN_CTX_EVENT_SUB_TYPE_SWITCH_TO_NEW_CHAN = 14,
    DMAC_WALN_CTX_EVENT_SUB_TYPR_SELECT_CHAN,
    DMAC_WALN_CTX_EVENT_SUB_TYPR_DISABLE_TX,
    DMAC_WALN_CTX_EVENT_SUB_TYPR_ENABLE_TX,
    DMAC_WLAN_CTX_EVENT_SUB_TYPR_RESTART_NETWORK,
#if defined(_PRE_WLAN_FEATURE_DFS) && !defined(_PRE_WLAN_FEATURE_OFFCHAN_CAC) && \
    defined(_PRE_WLAN_FEATURE_EDCA_OPT_AP) && defined(_PRE_WLAN_FEATURE_IP_FILTER) && \
    defined(_PRE_WLAN_FEATURE_APF)
    DMAC_WLAN_CTX_EVENT_SUB_TYPR_DFS_TEST,
    DMAC_WALN_CTX_EVENT_SUB_TYPR_DFS_CAC_CTRL_TX,
    DMAC_WLAN_CTX_EVENT_SUB_TYPR_EDCA_OPT,
    DMAC_WLAN_CTX_EVENT_SUB_TYPE_CALI_HMAC2DMAC,
    DMAC_WLAN_CTX_EVENT_SUB_TYPE_DSCR_OPT,
    DMAC_WLAN_CTX_EVENT_SUB_TYPE_CALI_MATRIX_HMAC2DMAC,
    DMAC_WLAN_CTX_EVENT_SUB_TYPE_APP_IE_H2D,
    DMAC_WLAN_CTX_EVENT_SUB_TYPE_IP_FILTER,
    DMAC_WLAN_CTX_EVENT_SUB_TYPE_APF_CMD,
#endif
};
#include "lya-hi1103-legacy-ctx.h"

int main(void)
{
    for (unsigned int i = 0; i < 256; i++) {
#if defined(_PRE_WLAN_FEATURE_DFS) && !defined(_PRE_WLAN_FEATURE_OFFCHAN_CAC) && \
    defined(_PRE_WLAN_FEATURE_EDCA_OPT_AP) && defined(_PRE_WLAN_FEATURE_IP_FILTER) && \
    defined(_PRE_WLAN_FEATURE_APF)
        unsigned int last = 27;
#else
        unsigned int last = 18;
#endif
        assert(lya_hi1103_legacy_ctx_subtype(3, i) ==
               (i >= 14 && i <= last ? i + 1 : i));
        assert(lya_hi1103_legacy_ctx_subtype(2, i) == i);
    }
    return 0;
}
