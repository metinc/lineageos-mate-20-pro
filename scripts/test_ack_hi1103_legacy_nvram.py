#!/usr/bin/env python3
"""Compare the mapper with the archived EMUI 9 declaration and input keys."""
from pathlib import Path
import re
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
old = root / 'work/kernel/source/drivers/connectivity/hi11xx/hi1103/common/customize'
new = root / 'work/reference/huawei-lya-harmony4/wifi-reference/Code_Opensource/kernel/drivers/connectivity/hi11xx/hi1105/wifi/chip/1103/hisi_customize_wifi_hi1103.c'
header = (old / 'hisi_customize_wifi_hi110x.h').read_bytes().decode('latin1')
struct = re.search(r'struct wlan_cust_nvram\s*\{.*?\}__OAL_DECLARE_PACKED;', header, re.S).group()
struct = struct.replace('struct wlan_cust_nvram', 'struct old_nvram').replace('__OAL_DECLARE_PACKED', '__packed')
oldc = (old / 'hisi_customize_wifi_hi110x.c').read_bytes().decode('latin1')
newc = new.read_bytes().decode('latin1')
def keys(text):
    return {x for x in re.findall(r'"([^"\n]+)"\s*,\s*NVRAM_[A-Z0-9_]+', text)
            if x.startswith(('sar_txpwr_ctrl', 'fcc_side_band', 'ce_side_band'))}
assert len(keys(oldc)) == 80 and keys(oldc) <= keys(newc)
source = r'''
#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include <assert.h>
typedef uint8_t u8; typedef int8_t s8; typedef uint8_t oal_uint8; typedef int8_t oal_int8;
#define __packed __attribute__((packed))
#define BUILD_BUG_ON(x) _Static_assert(!(x), #x)
#define NUM_OF_NV_MAX_TXPOWER 71
#define NUM_OF_NV_DPD_MAX_TXPOWER 10
#define NUM_OF_NV_11B_DELTA_TXPOWER 2
#define NUM_OF_IQ_CAL_POWER 2
#define NUM_OF_NV_5G_UPPER_UPC 4
#define NUM_OF_NV_2G_LOW_POW_DELTA_VAL 4
#define WLAN_RF_CHANNEL_NUMS 2
#define WLAN_BAND_BUTT 2
#define CUS_BASE_PWR_NUM_2G 1
#define CUS_BASE_PWR_NUM_5G 5
#define CUS_NUM_5G_20M_SIDE_BAND 6
#define CUS_NUM_5G_40M_SIDE_BAND 6
#define CUS_NUM_5G_80M_SIDE_BAND 5
#define CUS_NUM_5G_160M_SIDE_BAND 2
#define MAC_2G_CHANNEL_NUM 13
#define CUS_NUM_FCC_CE_2G_PRO 3
#define CUS_NUM_OF_SAR_LVL 20
#define CUS_NUM_OF_SAR_PARAMS 8
''' + struct + r'''
typedef struct {u8 auc_5g_fcc_txpwr_limit_params_20m[6],auc_5g_fcc_txpwr_limit_params_40m[6],auc_5g_fcc_txpwr_limit_params_80m[5],auc_5g_fcc_txpwr_limit_params_160m[2],auc_2g_fcc_txpwr_limit_params[13][3],rsv[2];} wlan_cust_cfg_custom_fcc_ce_txpwr_limit_stru;
typedef struct {s8 ac_delt_txpwr_params[71], ac_dpd_delt_txpwr_params[10],ac_11b_delt_txpwr_params[2];u8 auc_fem_off_iq_cal_pow_params[2],auc_5g_upper_upc_params[4];s8 ac_2g_low_pow_amend_params[4];u8 auc_2g_txpwr_base_params[2][1],auc_5g_txpwr_base_params[2][5];s8 ac_delt_txpwr_base_params[2][2];wlan_cust_cfg_custom_fcc_ce_txpwr_limit_stru ast_fcc_ce_param[2];
#ifdef _PRE_WLAN_FEATURE_TAS_ANT_SWITCH
u8 auc_tas_ctrl_params[2][2];
#endif
u8 uc_5g_max_pwr_fcc_ce_for_high_band;} wlan_cust_nvram_params;
typedef struct {u8 auc_sar_ctrl_params_c0,auc_sar_ctrl_params_c1;} sar_pair;
typedef struct {wlan_cust_nvram_params st_pow_ctrl_custom_param;sar_pair st_sar_ctrl_params[20][8];} wlan_init_cust_nvram_params;
#include "lya-hi1103-legacy-nvram.h"
#define SAME(a,b) _Static_assert(offsetof(struct old_nvram,a)==offsetof(struct lya_hi1103_legacy_nvram,b),#a)
SAME(ac_delt_txpwr_params,delta); SAME(auc_5g_txpwr_base_params,base_5g);
SAME(auc_5g_fcc_txpwr_limit_params_20M,limit_20); SAME(auc_2g_fcc_txpwr_limit_params,limit_2g);
SAME(uc_5g_max_pwr_fcc_ce_for_high_band,high_band); SAME(auc_sar_ctrl_params,sar);
#ifdef _PRE_WLAN_FEATURE_TAS_ANT_SWITCH
SAME(auc_tas_ctrl_params,tas);
#endif
_Static_assert(sizeof(struct old_nvram)==sizeof(struct lya_hi1103_legacy_nvram),"size");
int main(void) {
 wlan_init_cust_nvram_params in={0}; struct lya_hi1103_legacy_nvram out;
 in.st_pow_ctrl_custom_param.ac_delt_txpwr_params[70]=-9;
 in.st_pow_ctrl_custom_param.ast_fcc_ce_param[0].auc_5g_fcc_txpwr_limit_params_20m[5]=23;
 in.st_pow_ctrl_custom_param.ast_fcc_ce_param[1].auc_5g_fcc_txpwr_limit_params_20m[5]=99;
 in.st_pow_ctrl_custom_param.ast_fcc_ce_param[0].auc_2g_fcc_txpwr_limit_params[12][2]=43;
 in.st_pow_ctrl_custom_param.uc_5g_max_pwr_fcc_ce_for_high_band=51;
 in.st_sar_ctrl_params[19][7].auc_sar_ctrl_params_c0=62;
 in.st_sar_ctrl_params[19][7].auc_sar_ctrl_params_c1=93;
 lya_hi1103_make_legacy_nvram(&out,&in);
 assert(out.delta[70]==-9 && out.limit_20[5]==23 && out.limit_2g[12][2]==43);
 assert(out.high_band==51 && out.sar[19][7]==62);
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-nvram-') as d:
    p = Path(d); (p/'test.c').write_text(source)
    for flags in ([], ['-D_PRE_WLAN_FEATURE_TAS_ANT_SWITCH']):
        subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror',*flags,'-I',str(root/'device/huawei/lya/ack/wifi'),str(p/'test.c'),'-o',str(p/'test')],check=True)
        subprocess.run([str(p/'test')],check=True)
print('HI1103_LEGACY_NVRAM_LAYOUT_AND_KEYS_OK')
