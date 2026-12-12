/* SPDX-License-Identifier: GPL-2.0-only */
/* EMUI 9 HI1103 dynamic-calibration wire format (without DPINIT). */
#ifndef LYA_HI1103_LEGACY_DYN_CALI_H
#define LYA_HI1103_LEGACY_DYN_CALI_H
#ifdef _PRE_WLAN_DPINIT_CALI
#error "DPINIT requires matching calibration inputs and a separate wire layout"
#endif

struct lya_hi1103_dyn_cali_wire {
    int32_t ratio[14][3];
    int32_t ppa[3];
    int8_t dpn_2g[13][4];
    int8_t dpn_5g[5][4];
    int16_t extreme[5];
    uint8_t rf_id;
};

static void lya_hi1103_make_dyn_cali(struct lya_hi1103_dyn_cali_wire *out,
                                   const mac_cus_dy_cali_param_stru *in)
{
    BUILD_BUG_ON(sizeof(*out) != 264);
    BUILD_BUG_ON(offsetof(struct lya_hi1103_dyn_cali_wire, extreme) != 252);
    BUILD_BUG_ON(offsetof(struct lya_hi1103_dyn_cali_wire, rf_id) != 262);
    BUILD_BUG_ON(sizeof(in->al_dy_cali_base_ratio_params) != sizeof(out->ratio));
    BUILD_BUG_ON(sizeof(in->al_dy_cali_base_ratio_ppa_params) != sizeof(out->ppa));
    BUILD_BUG_ON(sizeof(in->ac_dy_cali_2g_dpn_params) != sizeof(out->dpn_2g));
    BUILD_BUG_ON(sizeof(in->ac_dy_cali_5g_dpn_params) != 7 * 4);
    BUILD_BUG_ON(sizeof(in->as_extre_point_val) != sizeof(out->extreme));
    memset(out, 0, sizeof(*out));
    memcpy(out->ratio, in->al_dy_cali_base_ratio_params, sizeof(out->ratio));
    memcpy(out->ppa, in->al_dy_cali_base_ratio_ppa_params, sizeof(out->ppa));
    memcpy(out->dpn_2g, in->ac_dy_cali_2g_dpn_params, sizeof(out->dpn_2g));
    memcpy(out->dpn_5g, in->ac_dy_cali_5g_dpn_params, sizeof(out->dpn_5g));
    memcpy(out->extreme, in->as_extre_point_val, sizeof(out->extreme));
    out->rf_id = in->uc_rf_id;
}
#endif
