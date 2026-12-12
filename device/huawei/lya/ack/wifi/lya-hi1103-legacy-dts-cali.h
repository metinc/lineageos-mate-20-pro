/* SPDX-License-Identifier: GPL-2.0 */
/* EMUI 9 HI1103: ONLINE_DPD and FIT_BASED_REALTIME_CALI enabled. */
struct lya_hi1103_legacy_dts_cali {
    mac_cus_cali_stru cali[2];
    u32 dpd[2][5];
    u16 dyn_interval[2];
    s16 gm0_amend[2];
    u8 dyn_switch;
    s8 band_5g;
    u8 tone_amp;
    u8 reserved;
};

static void lya_hi1103_make_legacy_dts_cali(
    struct lya_hi1103_legacy_dts_cali *dst, const mac_cus_dts_cali_stru *src)
{
    unsigned int rf, i;

    BUILD_BUG_ON(WLAN_RF_CHANNEL_NUMS != 2);
    BUILD_BUG_ON(WLAN_BAND_BUTT != 2);
    BUILD_BUG_ON(MAC_DPD_CALI_CUS_PARAMS_NUM < 5);
    BUILD_BUG_ON(sizeof(mac_cus_cali_stru) != 40);
    BUILD_BUG_ON(sizeof(struct lya_hi1103_legacy_dts_cali) != 132);
    BUILD_BUG_ON(offsetof(struct lya_hi1103_legacy_dts_cali, dyn_interval) != 120);
    memset(dst, 0, sizeof(*dst));
    for (rf = 0; rf < 2; rf++) {
        dst->cali[rf] = src->ast_cali[rf];
        for (i = 0; i < 5; i++)
            dst->dpd[rf][i] = src->ast_dpd_cali_para[rf].aul_dpd_cali_cus_dts[i];
        dst->dyn_interval[rf] = src->aus_dyn_cali_dscr_interval[rf];
        dst->gm0_amend[rf] = src->gm0_db10_amend[rf];
    }
    dst->dyn_switch = src->en_dyn_cali_opt_switch;
    dst->band_5g = src->uc_band_5g_enable;
    dst->tone_amp = src->uc_tone_amp_grade;
}
