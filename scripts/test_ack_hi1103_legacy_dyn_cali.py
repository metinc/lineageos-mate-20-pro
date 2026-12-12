#!/usr/bin/env python3
"""Compile both Huawei declarations and verify the dynamic-calibration wire map."""
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
OLD = ROOT / 'work/kernel/source/drivers/connectivity/hi11xx/hi1103/wifi/1103/inc/dmac/mac_vap.h'
NEW = ROOT / 'work/reference/huawei-lya-harmony4/wifi-reference/Code_Opensource/kernel/drivers/connectivity/hi11xx/hi1105/wifi/hmac/mac_cfg.h'

def declaration(path):
    text = path.read_bytes().decode('latin1')
    end = text.index('mac_cus_dy_cali_param_stru;') + len('mac_cus_dy_cali_param_stru;')
    start = text.rfind('typedef struct', 0, end)
    return re.sub(r'/\*.*?\*/', '', text[start:end], flags=re.S)

source = r'''
#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include <assert.h>
typedef int32_t oal_int32; typedef int16_t oal_int16;
typedef int8_t oal_int8; typedef uint8_t oal_uint8;
#define CUS_DY_CALI_PARAMS_NUM 14
#define CUS_DY_CALI_PARAMS_TIMES 3
#define CUS_DY_CALI_DPN_PARAMS_NUM 4
#define CUS_DY_CALI_NUM_5G_BAND 5
#define MAC_NUM_5G_BAND 7
#define MAC_2G_CHANNEL_NUM 13
#define WLAN_BW_CAP_80PLUS80 4
#define BUILD_BUG_ON(x) _Static_assert(!(x), #x)
'''
source += declaration(OLD).replace('mac_cus_dy_cali_param_stru', 'old_dyn')
source += declaration(NEW)
source += r'''
#include "lya-hi1103-legacy-dyn-cali.h"
#define MATCH(member, old_member) \
 _Static_assert(offsetof(struct lya_hi1103_dyn_cali_wire, member) == offsetof(old_dyn, old_member), #member)
MATCH(ratio, al_dy_cali_base_ratio_params);
MATCH(ppa, al_dy_cali_base_ratio_ppa_params);
MATCH(dpn_2g, ac_dy_cali_2g_dpn_params);
MATCH(dpn_5g, ac_dy_cali_5g_dpn_params);
MATCH(extreme, as_extre_point_val);
MATCH(rf_id, uc_rf_id);
_Static_assert(sizeof(old_dyn) == sizeof(struct lya_hi1103_dyn_cali_wire), "old size");
_Static_assert(sizeof(mac_cus_dy_cali_param_stru) == 272, "new size");
int main(void) {
 mac_cus_dy_cali_param_stru in, backup;
 struct { uint32_t before; struct lya_hi1103_dyn_cali_wire wire; uint32_t after; } out;
 memset(&in, 0x35, sizeof(in));
 for (unsigned i=0; i<7; i++) memset(in.ac_dy_cali_5g_dpn_params[i], 0x70+i, 4);
 for (unsigned i=0; i<5; i++) in.as_extre_point_val[i] = 100+i;
 for (unsigned rf=0; rf<2; rf++) {
  in.uc_rf_id=rf; backup=in; memset(&out, 0xa5, sizeof(out));
  lya_hi1103_make_dyn_cali(&out.wire, &in);
  assert(out.before==0xa5a5a5a5 && out.after==0xa5a5a5a5);
  assert(!memcmp(&in,&backup,sizeof(in)));
  assert(!memcmp(out.wire.ratio,in.al_dy_cali_base_ratio_params,sizeof(out.wire.ratio)));
  assert(!memcmp(out.wire.ppa,in.al_dy_cali_base_ratio_ppa_params,sizeof(out.wire.ppa)));
  assert(!memcmp(out.wire.dpn_2g,in.ac_dy_cali_2g_dpn_params,sizeof(out.wire.dpn_2g)));
  assert(!memcmp(out.wire.dpn_5g,in.ac_dy_cali_5g_dpn_params,sizeof(out.wire.dpn_5g)));
  assert(!memcmp(out.wire.extreme,in.as_extre_point_val,sizeof(out.wire.extreme)));
  assert(out.wire.rf_id==rf && ((uint8_t *)&out.wire)[263]==0);
 }
}
'''
with tempfile.TemporaryDirectory(prefix='lya-dyn-cali-') as directory:
    path = Path(directory)
    (path / 'test.c').write_text(source)
    subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-I',
                    str(ROOT / 'device/huawei/lya/ack/wifi'), str(path / 'test.c'),
                    '-o', str(path / 'test')], check=True)
    subprocess.run([str(path / 'test')], check=True)
print('HI1103_LEGACY_DYN_CALI_HOST_CHECK_OK: legacy=264 newer=272 RF-offset=262')
