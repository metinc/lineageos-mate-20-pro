/* SPDX-License-Identifier: GPL-2.0 */
/* EMUI 9 HI1103 WLAN_CFGID_SET_CUS_NVRAM_PARAM wire layout. */
struct lya_hi1103_legacy_nvram {
    s8 delta[NUM_OF_NV_MAX_TXPOWER];
    s8 dpd_delta[NUM_OF_NV_DPD_MAX_TXPOWER];
    s8 b_delta[NUM_OF_NV_11B_DELTA_TXPOWER];
    u8 iq_power[NUM_OF_IQ_CAL_POWER];
    u8 upper_upc[NUM_OF_NV_5G_UPPER_UPC];
    s8 low_power[NUM_OF_NV_2G_LOW_POW_DELTA_VAL];
    u8 base_2g[WLAN_RF_CHANNEL_NUMS][CUS_BASE_PWR_NUM_2G];
    u8 base_5g[WLAN_RF_CHANNEL_NUMS][CUS_BASE_PWR_NUM_5G];
    u8 limit_20[CUS_NUM_5G_20M_SIDE_BAND];
    u8 limit_40[CUS_NUM_5G_40M_SIDE_BAND];
    u8 limit_80[CUS_NUM_5G_80M_SIDE_BAND];
    u8 limit_160[CUS_NUM_5G_160M_SIDE_BAND];
    u8 limit_2g[MAC_2G_CHANNEL_NUM][CUS_NUM_FCC_CE_2G_PRO];
#ifdef _PRE_WLAN_FEATURE_TAS_ANT_SWITCH
    u8 tas[WLAN_RF_CHANNEL_NUMS][WLAN_BAND_BUTT];
#endif
    u8 high_band;
    u8 sar[CUS_NUM_OF_SAR_LVL][CUS_NUM_OF_SAR_PARAMS];
} __packed;

static void lya_hi1103_make_legacy_nvram(struct lya_hi1103_legacy_nvram *dst,
                                        const wlan_init_cust_nvram_params *input)
{
    const wlan_cust_nvram_params *src = &input->st_pow_ctrl_custom_param;
    const wlan_cust_cfg_custom_fcc_ce_txpwr_limit_stru *limit = &src->ast_fcc_ce_param[0];
    unsigned int level, band;

    BUILD_BUG_ON(WLAN_RF_CHANNEL_NUMS != 2 || WLAN_BAND_BUTT != 2);
    BUILD_BUG_ON(NUM_OF_NV_MAX_TXPOWER != 71 || NUM_OF_NV_DPD_MAX_TXPOWER != 10);
    BUILD_BUG_ON(NUM_OF_NV_11B_DELTA_TXPOWER != 2 || NUM_OF_IQ_CAL_POWER != 2);
    BUILD_BUG_ON(NUM_OF_NV_5G_UPPER_UPC != 4 || NUM_OF_NV_2G_LOW_POW_DELTA_VAL != 4);
    BUILD_BUG_ON(CUS_BASE_PWR_NUM_2G != 1 || CUS_BASE_PWR_NUM_5G != 5);
    BUILD_BUG_ON(CUS_NUM_5G_20M_SIDE_BAND != 6 || CUS_NUM_5G_40M_SIDE_BAND != 6);
    BUILD_BUG_ON(CUS_NUM_5G_80M_SIDE_BAND != 5 || CUS_NUM_5G_160M_SIDE_BAND != 2);
    BUILD_BUG_ON(MAC_2G_CHANNEL_NUM != 13 || CUS_NUM_FCC_CE_2G_PRO != 3);
    BUILD_BUG_ON(CUS_NUM_OF_SAR_LVL != 20 || CUS_NUM_OF_SAR_PARAMS != 8);
    BUILD_BUG_ON(offsetof(struct lya_hi1103_legacy_nvram, limit_20) != 105);
#ifdef _PRE_WLAN_FEATURE_TAS_ANT_SWITCH
    BUILD_BUG_ON(offsetof(struct lya_hi1103_legacy_nvram, sar) != 168);
    BUILD_BUG_ON(sizeof(struct lya_hi1103_legacy_nvram) != 328);
#else
    BUILD_BUG_ON(offsetof(struct lya_hi1103_legacy_nvram, sar) != 164);
    BUILD_BUG_ON(sizeof(struct lya_hi1103_legacy_nvram) != 324);
#endif
#define LYA_COPY(field, source) memcpy(dst->field, source, sizeof(dst->field))
    LYA_COPY(delta, src->ac_delt_txpwr_params);
    LYA_COPY(dpd_delta, src->ac_dpd_delt_txpwr_params);
    LYA_COPY(b_delta, src->ac_11b_delt_txpwr_params);
    LYA_COPY(iq_power, src->auc_fem_off_iq_cal_pow_params);
    LYA_COPY(upper_upc, src->auc_5g_upper_upc_params);
    LYA_COPY(low_power, src->ac_2g_low_pow_amend_params);
    LYA_COPY(base_2g, src->auc_2g_txpwr_base_params);
    LYA_COPY(base_5g, src->auc_5g_txpwr_base_params);
    LYA_COPY(limit_20, limit->auc_5g_fcc_txpwr_limit_params_20m);
    LYA_COPY(limit_40, limit->auc_5g_fcc_txpwr_limit_params_40m);
    LYA_COPY(limit_80, limit->auc_5g_fcc_txpwr_limit_params_80m);
    LYA_COPY(limit_160, limit->auc_5g_fcc_txpwr_limit_params_160m);
    LYA_COPY(limit_2g, limit->auc_2g_fcc_txpwr_limit_params);
#ifdef _PRE_WLAN_FEATURE_TAS_ANT_SWITCH
    LYA_COPY(tas, src->auc_tas_ctrl_params);
#endif
#undef LYA_COPY
    dst->high_band = src->uc_5g_max_pwr_fcc_ce_for_high_band;
    for (level = 0; level < CUS_NUM_OF_SAR_LVL; level++)
        for (band = 0; band < CUS_NUM_OF_SAR_PARAMS; band++)
            dst->sar[level][band] = input->st_sar_ctrl_params[level][band].auc_sar_ctrl_params_c0;
}
