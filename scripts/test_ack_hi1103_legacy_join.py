#!/usr/bin/env python3
"""Check the legacy join payload's source layout and field serialization."""
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
old = (ROOT / "work/kernel/source/drivers/connectivity/hi11xx/hi1103/wifi/1103/inc/dmac/dmac_ext_if.h").read_bytes().decode("latin1")
match = re.search(r"typedef struct\s*\{([^{}]*)\}\s*dmac_ctx_join_req_set_reg_stru\s*;", old, re.S)
assert match
names = ["auc_bssid", "us_beacon_period", "st_current_channel", "ul_beacon_filter",
         "ul_non_frame_filter", "auc_ssid", "uc_dtim_period",
         "en_dot11FortyMHzOperationImplemented", "auc_resv", "st_min_rate"]
positions = [match.group(1).index(name) for name in names]
assert positions == sorted(positions)
old_sta = (ROOT / "work/kernel/source/drivers/connectivity/hi11xx/hi1103/wifi/1103/hmac/hmac_mgmt_sta.c").read_bytes().decode("latin1")
rate_table = old_sta[old_sta.index("g_st_data_rates[DATARATES_80211G_NUM]"):old_sta.index("/*****", old_sta.index("g_st_data_rates[DATARATES_80211G_NUM]"))]
ofdm = re.findall(r"\{\s*(?:0x[0-9A-Fa-f]+|\d+)\s*,\s*(?:0x[0-9A-Fa-f]+|\d+)\s*,\s*(0x[0-9A-Fa-f]+|\d+)\s*,\s*WLAN_LEGACY_OFDM_PHY_PROTOCOL_MODE", rate_table)
assert [int(value, 0) for value in ofdm] == [11, 15, 10, 14, 9, 13, 8, 12]
assert "if (uc_min_rate_idx == 0x08)" in old_sta
new_sta = (ROOT / "work/lya-hi1103-kbuild/hi1105/wifi/hmac/hmac_mgmt_sta.c").read_bytes().decode("latin1")
assert "if (uc_protocol == 1 && uc_min_rate_idx == WLAN_11AG_24M_BPS)" in new_sta
source = r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
#define WLAN_MAC_ADDR_LEN 6
#define WLAN_SSID_MAX_LEN 33
#define BUILD_BUG_ON(x) _Static_assert(!(x), #x)
typedef struct {
 union { uint8_t uc_value; struct { uint8_t bit_support_11b:1, bit_support_11ag:1,
     bit_ht_capable:1, bit_vht_capable:1, reserved:4; } st_capable; } un_capable_flag;
 uint8_t uc_min_rate[2], uc_reserved;
} dmac_set_rate_stru;
typedef struct { uint8_t uc_chan_number, en_band, en_bandwidth, uc_chan_idx; } channel;
typedef struct {
 uint8_t auc_bssid[6]; uint16_t us_beacon_period; channel st_current_channel;
 uint32_t beacon_filter, non_frame_filter; uint8_t auc_ssid[33];
 uint8_t uc_dtim_period, en_dot11FortyMHzOperationImplemented, flags;
 dmac_set_rate_stru st_min_rate; uint8_t newer_fields[12];
} dmac_ctx_join_req_set_reg_stru;
#include "lya-hi1103-legacy-join.h"
int main(void) {
 dmac_ctx_join_req_set_reg_stru in = {0}; struct lya_hi1103_join_wire out;
 in.auc_bssid[5]=0x5a; in.us_beacon_period=100; in.st_current_channel=(channel){36,1,2,3};
 in.beacon_filter=1; in.non_frame_filter=0x12345678; in.auc_ssid[0]='M';
 in.uc_dtim_period=3; in.en_dot11FortyMHzOperationImplemented=1; in.flags=255;
 in.st_min_rate.uc_reserved=0xa5; memset(in.newer_fields,0xee,sizeof(in.newer_fields));
 memset(&out,0xaa,sizeof(out)); assert(lya_hi1103_make_join_wire(&out,&in));
 assert(sizeof(out)==60 && out.bssid[5]==0x5a && out.beacon_period==100);
 assert(out.channel[0]==36 && out.channel[1]==1 && out.channel[2]==2 && out.channel[3]==3);
 assert(out.beacon_filter==1 && out.non_frame_filter==0x12345678 && out.ssid[0]=='M');
 assert(out.dtim_period==3 && out.forty_mhz==1 && out.reserved==0 && out.min_rate.uc_reserved==0xa5);
 { uint8_t expected[] = {11,15,10,14,9,13,8,12};
   in.st_min_rate.un_capable_flag.st_capable.bit_support_11ag=1;
   for (unsigned i=0; i<sizeof(expected); i++) {
     in.st_min_rate.uc_min_rate[1]=i; assert(lya_hi1103_make_join_wire(&out,&in));
     assert(out.min_rate.uc_min_rate[1]==expected[i]);
   }
   in.st_min_rate.uc_min_rate[1]=8; assert(!lya_hi1103_make_join_wire(&out,&in));
 }
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix="lya-legacy-join-") as tmp:
    path = Path(tmp)
    (path / "test.c").write_text(source)
    subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-I",
                    str(ROOT / "device/huawei/lya/ack/wifi"), str(path / "test.c"),
                    "-o", str(path / "test")], check=True)
    subprocess.run([str(path / "test")], check=True)
print("HI1103_LEGACY_JOIN_HOST_CHECK_OK")
