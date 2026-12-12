/* SPDX-License-Identifier: GPL-2.0 */
/* EMUI 9 HI1103 firmware customization IDs; value is old ID plus one. */
#include <linux/unaligned.h>

static const u8 lya_hi1103_legacy_ids[CUSTOM_CFGID_INI_BUTT] = {
    [CUSTOM_CFGID_INI_ENDING_ID] = 1,
    [CUSTOM_CFGID_INI_FREQ_ID] = 2,
    [CUSTOM_CFGID_INI_PERF_ID] = 3,
    [CUSTOM_CFGID_INI_LINKLOSS_ID] = 4,
    [CUSTOM_CFGID_INI_PM_SWITCH_ID] = 5,
    [CUSTOM_CFGID_INI_PS_FAST_CHECK_CNT_ID] = 6,
    [CUSTOM_CFGID_PRIV_INI_RADIO_CAP_ID] = 7,
    [CUSTOM_CFGID_PRIV_FASTSCAN_SWITCH_ID] = 8,
    [CUSTOM_CFGID_PRIV_ANT_SWITCH_ID] = 9,
    [CUSTOM_CFGID_PRIV_LINKLOSS_THRESHOLD_FIXED_ID] = 10,
    [CUSTOM_CFGID_PRIV_INI_BW_MAX_WITH_ID] = 11,
    [CUSTOM_CFGID_PRIV_INI_LDPC_CODING_ID] = 12,
    [CUSTOM_CFGID_PRIV_INI_RX_STBC_ID] = 13,
    [CUSTOM_CFGID_PRIV_INI_TX_STBC_ID] = 14,
    [CUSTOM_CFGID_PRIV_INI_SU_BFER_ID] = 15,
    [CUSTOM_CFGID_PRIV_INI_SU_BFEE_ID] = 16,
    [CUSTOM_CFGID_PRIV_INI_MU_BFER_ID] = 17,
    [CUSTOM_CFGID_PRIV_INI_MU_BFEE_ID] = 18,
    [CUSTOM_CFGID_PRIV_INI_11N_TXBF_ID] = 19,
    [CUSTOM_CFGID_PRIV_INI_1024_QAM_ID] = 20,
    [CUSTOM_CFGID_PRIV_INI_CALI_MASK_ID] = 21,
    [CUSTOM_CFGID_PRIV_CALI_DATA_MASK_ID] = 22,
    [CUSTOM_CFGID_PRIV_INI_AUTOCALI_MASK_ID] = 23,
    [CUSTOM_CFGID_PRIV_INI_DOWNLOAD_RATELIMIT_PPS] = 24,
    [CUSTOM_CFGID_PRIV_INI_TXOPPS_SWITCH_ID] = 25,
    [CUSTOM_CFGID_PRIV_INI_OVER_TEMPER_PROTECT_THRESHOLD_ID] = 26,
    [CUSTOM_CFGID_PRIV_INI_TEMP_PRO_ENABLE_ID] = 27,
    [CUSTOM_CFGID_PRIV_INI_TEMP_PRO_REDUCE_PWR_ENABLE_ID] = 28,
    [CUSTOM_CFGID_PRIV_INI_TEMP_PRO_SAFE_TH_ID] = 29,
    [CUSTOM_CFGID_PRIV_INI_TEMP_PRO_OVER_TH_ID] = 30,
    [CUSTOM_CFGID_PRIV_INI_TEMP_PRO_PA_OFF_TH_ID] = 31,
    [CUSTOM_CFGID_PRIV_INI_DSSS2OFDM_DBB_PWR_BO_VAL_ID] = 32,
    [CUSTOM_CFGID_PRIV_INI_EVM_PLL_REG_FIX_ID] = 33,
    [CUSTOM_CFGID_PRIV_INI_VOE_SWITCH_ID] = 34,
    [CUSTOM_CFGID_PRIV_M2S_FUNCTION_MASK_ID] = 35,
    [CUSTOM_CFGID_PRIV_INI_11AX_SWITCH_ID] = 36,
    [CUSTOM_CFGID_PRIV_DYN_BYPASS_EXTLNA_ID] = 37,
    [CUSTOM_CFGID_PRIV_CTRL_FRAME_TX_CHAIN_ID] = 38,
    [CUSTOM_CFGID_PRIV_CTRL_UPC_FOR_18DBM_C0_ID] = 39,
    [CUSTOM_CFGID_PRIV_CTRL_UPC_FOR_18DBM_C1_ID] = 40,
    [CUSTOM_CFGID_PRIV_INI_LDAC_M2S_TH_ID] = 41,
};

/* In-place translation of the HI1103 HCC INI TLV stream. Unknown later
 * fields are omitted; known values, including thermal limits, are preserved.
 * The INI terminator occupies a full 12-byte vendor structure despite len=0.
 */
static int lya_hi1103_legacy_custom(u8 *buf, u32 len, bool ini)
{
    u32 src = 0, dst = 0;
    bool ended = false;

    while (src < len) {
        u32 id, payload, size;
        u8 mapped;

        if (len - src < 8)
            return -EINVAL;
        id = get_unaligned_le32(buf + src);
        payload = get_unaligned_le32(buf + src + 4);
        if (payload > len - src - 8)
            return -EINVAL;
        size = 8 + payload;
        if (ini && id == CUSTOM_CFGID_INI_ENDING_ID) {
            if (payload || len - src != 12)
                return -EINVAL;
            size = 12;
            ended = true;
        }
        mapped = id < ARRAY_SIZE(lya_hi1103_legacy_ids) ? lya_hi1103_legacy_ids[id] : 0;
        if (mapped) {
            memmove(buf + dst, buf + src, size);
            put_unaligned_le32(mapped - 1, buf + dst);
            dst += size;
        }
        src += size;
        if (ended)
            break;
    }
    if (ini && !ended)
        return -EINVAL;
    return (int)dst;
}
