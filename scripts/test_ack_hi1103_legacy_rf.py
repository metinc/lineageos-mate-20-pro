#!/usr/bin/env python3
"""Check the Huawei 4.9 RF wire layout and field translation on the host."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
header = root / 'device/huawei/lya/ack/wifi/lya-hi1103-legacy-rf.h'
source = r'''
#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
typedef uint8_t u8; typedef int8_t s8; typedef uint16_t u16; typedef uint32_t u32;
#define WLAN_RF_CHANNEL_NUMS 2
#define WLAN_BAND_BUTT 2
#define MAC_NUM_2G_BAND 3
#define MAC_NUM_5G_BAND 7
#define CUS_RF_PA_BIAS_REG_NUM 43
#define BUILD_BUG_ON(x) _Static_assert(!(x), #x)
typedef struct { u8 bytes[40]; } mac_cfg_custom_gain_db_stru;
typedef struct { u8 bytes[6]; } mac_cfg_custom_delta_pwr_ref_stru;
typedef struct {
 u16 us_lna_on2off_time_ns, us_lna_off2on_time_ns;
 s8 c_lna_bypass_gain_db, c_lna_gain_db, c_pa_gain_b0_db;
 u8 uc_ext_switch_isexist, uc_ext_pa_isexist, en_fem_lp_enable;
 s8 c_fem_spec_value; u8 uc_ext_lna_isexist;
 s8 c_pa_gain_b1_db; u8 uc_pa_gain_lvl_num, reserved[2];
} mac_cfg_custom_ext_rf_stru;
typedef struct {
 mac_cfg_custom_gain_db_stru ast_rf_gain_db_rf[2];
 mac_cfg_custom_ext_rf_stru ast_ext_rf[2][2];
 mac_cfg_custom_delta_pwr_ref_stru ast_delta_pwr_ref_cfg[2];
 u8 uc_far_dist_pow_gain_switch, uc_far_dist_dsss_scale_promote_switch, uc_chn_radio_cap;
 s8 c_delta_cca_ed_high_80th_5g, c_delta_cca_ed_high_20th_2g,
    c_delta_cca_ed_high_40th_2g, c_delta_cca_ed_high_20th_5g, c_delta_cca_ed_high_40th_5g;
 u32 aul_5g_upc_mix_gain_rf_reg[7], aul_2g_pa_bias_rf_reg[43];
} mac_cfg_customize_rf;
#include "lya-hi1103-legacy-rf.h"
int main(void) {
 mac_cfg_customize_rf in = {0}; struct lya_hi1103_legacy_rf out;
 in.ast_ext_rf[1][1].uc_ext_lna_isexist=7;
 in.ast_ext_rf[1][1].c_pa_gain_b1_db=-9;
 in.ast_ext_rf[1][1].uc_pa_gain_lvl_num=3;
 in.ast_delta_pwr_ref_cfg[1].bytes[5]=42;
 in.uc_chn_radio_cap=5; in.c_delta_cca_ed_high_40th_5g=-11;
 in.aul_5g_upc_mix_gain_rf_reg[6]=0x12345678;
 in.aul_2g_pa_bias_rf_reg[42]=0xabcdef01;
 lya_hi1103_make_legacy_rf(&out,&in);
 assert(out.ext[1][1].ext_lna==7 && out.ext[1][1].pa_gain_b1==-9);
 assert(out.ext[1][1].pa_gain_levels==3 && out.delta[1].bytes[5]==42);
 assert(out.radio_cap==5 && out.cca_40_5g==-11);
 assert(out.upc_5g[6]==0x12345678 && out.pa_bias[42]==0xabcdef01);
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-legacy-rf-') as directory:
    path = Path(directory)
    (path / 'test.c').write_text(source)
    subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                    '-I', str(header.parent), str(path / 'test.c'), '-o', str(path / 'test')], check=True)
    subprocess.run([str(path / 'test')], check=True)
print('HI1103_LEGACY_RF_HOST_CHECK_OK')
