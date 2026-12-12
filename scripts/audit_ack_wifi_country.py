#!/usr/bin/env python3
"""Record source evidence for HI1103's initial and world country handling."""
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
FILES = {
    "device_ini": "work/wifi-device-firmware/etc/cfg_laya_lx9_vb.ini",
    "device_tree": "device/huawei/lya/ack/wifi/kirin980-lya-hi1103-identity.dtsi",
    "country_config": "work/lya-hi1103-kbuild/hi1105/wifi/customize/hisi_customize_wifi.c",
    "vendor_command": "work/lya-hi1103-kbuild/hi1105/wifi/wal/wal_linux_cfgvendor.c",
    "wal_ioctl": "work/lya-hi1103-kbuild/hi1105/wifi/wal/wal_linux_ioctl.c",
    "regdb": "work/lya-hi1103-kbuild/hi1105/wifi/wal/wal_regdb.c",
    "firmware_flags": "work/lya-hi1103-kbuild/hi1105/wifi/hmac/mac_regdomain.h",
    "android_country": "work/android/packages/modules/Wifi/service/java/com/android/server/wifi/WifiCountryCode.java",
    "ack_world": "work/kernel-ack-6.18/keymint-kernel/net/wireless/reg.c",
}


def section(text, start, end):
    a = text.index(start)
    return text[a:text.index(end, a)]


def main():
    data = {key: (ROOT / value).read_bytes() for key, value in FILES.items()}
    text = {key: value.decode("latin1") for key, value in data.items()}
    assert re.search(r"(?m)^country_code=CN\s*$", text["device_ini"])
    assert '/vendor/etc/cfg_laya_lx9_vb.ini' in text["device_tree"]
    country = section(text["country_config"], "char *hwifi_get_country_code(void)",
                      "void hwifi_set_country_code(")
    assert "get_cust_conf_string(INI_MODU_WIFI, STR_COUNTRY_CODE" in country
    ioctl = text["wal_ioctl"]
    dfs = section(ioctl, "int32_t wal_regdomain_update_for_dfs(oal_net_device_stru *net_dev, int8_t *pc_country)\n{",
                  "uint32_t wal_regdomain_update_sta(")
    assert "wal_is_alpha_upper(pc_country[0])" in dfs
    assert "pc_country[0] == '9'" in dfs and "pc_country[1] == '9'" in dfs
    assert "pc_country[0] == '0'" not in dfs and "return -OAL_EINVAL" in dfs
    vendor = section(text["vendor_command"], "OAL_STATIC int32_t wal_cfgvendor_set_country(",
                     "OAL_STATIC uint32_t wal_cfgvendor_do_get_feature_set(")
    assert "wal_regdomain_update_country_code(wdev->netdev, auc_country_code)" in vendor
    fill = section(ioctl, "OAL_STATIC void wal_regdomain_fill_info(",
                   "static void fill_kernel_regdom_disable_w58(")
    assert all(name in fill for name in ("NL80211_RRF_DFS", "NL80211_RRF_NO_INDOOR", "NL80211_RRF_NO_OUTDOOR"))
    assert "NL80211_RRF_NO_IR" not in fill
    flags = section(text["firmware_flags"], "MAC_RC_DFS = BIT0", "} mac_behaviour_bmap_enum;")
    assert "NO_IR" not in flags and "PASSIVE" not in flags
    assert ' .alpha2 = "99"' in text["regdb"] or '.alpha2 = "99"' in text["regdb"]
    assert 'REG_RULE(5180-10, 5240+10' in text["ack_world"]
    assert "NL80211_RRF_NO_IR" in section(text["ack_world"], "static const struct ieee80211_regdomain world_regdom",
                                           "/* protected by RTNL */")
    android = text["android_country"]
    assert "MIN_COUNTRY_CODE_COUNT_OTHER = 2" in android and "MIN_COUNTRY_CODE_COUNT_US = 3" in android
    assert "if (!selectedCountryCode.equalsIgnoreCase(countryCode))" in android
    report = {
        "status": "source_audit_not_a_firmware_or_runtime_proof",
        "source_sha256": {FILES[k]: hashlib.sha256(v).hexdigest() for k, v in data.items()},
        "findings": [
            "Reference device INI declares CN; its configured path and reader are present.",
            "Huawei DFS country validation rejects Android world code 00 before vendor country update.",
            "Huawei's default 99 domain is not the ACK kernel's world 00 domain.",
            "The host-to-firmware regulatory serializer maps DFS and indoor/outdoor flags but not NO_IR; the documented firmware behavior enum has no passive flag.",
            "Android scan-derived inference requires multiple matching strong country advertisements and rejects disagreement."
        ],
        "limits": ["The firmware's private behavior and the exact Android scan input are not established.",
                   "No new regulatory domain, transmit limit or country was installed by this audit."]
    }
    out = ROOT / "reports/ack-wifi-country-source-audit.json"
    out.write_text(json.dumps(report, indent=2) + "\n")
    print("ACK_WIFI_COUNTRY_SOURCE_AUDIT_OK")


if __name__ == "__main__":
    main()
