/* SPDX-License-Identifier: GPL-2.0 */
/* EMUI 9 HI1103 WLAN_CFGID_SET_CUS_RF wire layout. */
struct lya_hi1103_legacy_ext_rf {
    u16 lna_on2off_ns, lna_off2on_ns;
    s8 lna_bypass_gain, lna_gain, pa_gain_b0;
    u8 ext_switch, ext_pa, ext_lna;
    s8 pa_gain_b1;
    u8 pa_gain_levels;
};

struct lya_hi1103_legacy_rf {
    mac_cfg_custom_gain_db_stru gain[2];
    struct lya_hi1103_legacy_ext_rf ext[2][2];
    mac_cfg_custom_delta_pwr_ref_stru delta[2];
    u8 far_power, far_dsss, radio_cap;
    s8 cca_80_5g, cca_20_2g, cca_40_2g, cca_20_5g, cca_40_5g;
    u32 upc_5g[7];
    u32 pa_bias[43];
};

static void lya_hi1103_make_legacy_rf(struct lya_hi1103_legacy_rf *dst,
                                     const mac_cfg_customize_rf *src)
{
    unsigned int band, rf;

    BUILD_BUG_ON(WLAN_RF_CHANNEL_NUMS != 2 || WLAN_BAND_BUTT != 2);
    BUILD_BUG_ON(MAC_NUM_2G_BAND != 3 || MAC_NUM_5G_BAND != 7);
    BUILD_BUG_ON(CUS_RF_PA_BIAS_REG_NUM != 43);
    BUILD_BUG_ON(sizeof(mac_cfg_custom_gain_db_stru) != 40);
    BUILD_BUG_ON(sizeof(mac_cfg_custom_delta_pwr_ref_stru) != 6);
    BUILD_BUG_ON(sizeof(struct lya_hi1103_legacy_ext_rf) != 12);
    BUILD_BUG_ON(offsetof(struct lya_hi1103_legacy_rf, delta) != 128);
    BUILD_BUG_ON(offsetof(struct lya_hi1103_legacy_rf, upc_5g) != 148);
    BUILD_BUG_ON(sizeof(struct lya_hi1103_legacy_rf) != 348);
    memset(dst, 0, sizeof(*dst));
    for (rf = 0; rf < 2; rf++) {
        dst->gain[rf] = src->ast_rf_gain_db_rf[rf];
        dst->delta[rf] = src->ast_delta_pwr_ref_cfg[rf];
        for (band = 0; band < 2; band++) {
            const mac_cfg_custom_ext_rf_stru *s = &src->ast_ext_rf[band][rf];
            struct lya_hi1103_legacy_ext_rf *d = &dst->ext[band][rf];

            d->lna_on2off_ns = s->us_lna_on2off_time_ns;
            d->lna_off2on_ns = s->us_lna_off2on_time_ns;
            d->lna_bypass_gain = s->c_lna_bypass_gain_db;
            d->lna_gain = s->c_lna_gain_db;
            d->pa_gain_b0 = s->c_pa_gain_b0_db;
            d->ext_switch = s->uc_ext_switch_isexist;
            d->ext_pa = s->uc_ext_pa_isexist;
            d->ext_lna = s->uc_ext_lna_isexist;
            d->pa_gain_b1 = s->c_pa_gain_b1_db;
            d->pa_gain_levels = s->uc_pa_gain_lvl_num;
        }
    }
    dst->far_power = src->uc_far_dist_pow_gain_switch;
    dst->far_dsss = src->uc_far_dist_dsss_scale_promote_switch;
    dst->radio_cap = src->uc_chn_radio_cap;
    dst->cca_80_5g = src->c_delta_cca_ed_high_80th_5g;
    dst->cca_20_2g = src->c_delta_cca_ed_high_20th_2g;
    dst->cca_40_2g = src->c_delta_cca_ed_high_40th_2g;
    dst->cca_20_5g = src->c_delta_cca_ed_high_20th_5g;
    dst->cca_40_5g = src->c_delta_cca_ed_high_40th_5g;
    memcpy(dst->upc_5g, src->aul_5g_upc_mix_gain_rf_reg, sizeof(dst->upc_5g));
    memcpy(dst->pa_bias, src->aul_2g_pa_bias_rf_reg, sizeof(dst->pa_bias));
}
