#!/usr/bin/env python3
"""Carry the origin of HI1103 host disconnect events into cfg80211.

These events are internal HMAC-to-WAL host events, not firmware wire structs.
Call only on a freshly staged, pinned Huawei source tree.
"""
from pathlib import Path
import re


def replace_exact(data, old, new, count=1):
    if data.count(old) != count:
        raise ValueError(f'expected {count} occurrences of {old!r}, found {data.count(old)}')
    return data.replace(old, new)


def apply(root: Path):
    user = root / 'wifi/hmac/hmac_user.h'
    data = user.read_bytes()
    anchor = b'} hmac_disconnect;'
    pos = data.index(anchor)
    data = data[:pos] + b'    uint8_t locally_generated; /* host event, not firmware ABI */\n' + data[pos:]
    user.write_bytes(data)

    # Receive-frame reports are remote. All other enumerated paths initiate
    # removal locally (cfg kick, firmware link-loss handling, roam failure,
    # coexistence recovery, or an SA-query timeout).
    files = {
        'hmac_mgmt_sta_up.c': (b'OAL_FALSE', 1, b'OAL_FALSE'),
        'hmac_mgmt_classifier.c': (b'OAL_FALSE', 1, b'OAL_TRUE'),
        'hmac_vap.c': (b'OAL_FALSE', 1, b'OAL_TRUE'),
        'hmac_11w.c': (b'OAL_FALSE', 1, b'OAL_TRUE'),
        'hmac_btcoex.c': (b'OAL_FALSE', 1, b'OAL_TRUE'),
        'hmac_roam_main.c': (b'OAL_TRUE', 2, b'OAL_TRUE'),
    }
    for name, (roam, count, origin) in files.items():
        path = root / 'wifi/hmac' / name
        data = path.read_bytes()
        pattern = rb'(?m)^( +)disconnect\.is_roam = ' + roam + rb';'
        data, found = re.subn(pattern, lambda m: m[0] + b'\n' + m[1] +
                              b'disconnect.locally_generated = ' + origin + b';', data)
        if found != count:
            raise ValueError(f'expected {count} origin sites in {name}, found {found}')
        if name == 'hmac_mgmt_sta_up.c':
            old = b'h2w_disconnect->is_roam = disconnect->is_roam;'
            data = replace_exact(data, old, old + b'\n    h2w_disconnect->locally_generated = disconnect->locally_generated;')
        path.write_bytes(data)

    # Both declaration and definition change together; the legacy (<4.4)
    # cfg80211 signature has no origin argument and remains unchanged.
    for name in ('platform/inc/oal/oal_cfg80211.h', 'platform/oal/oal_cfg80211.c'):
        path = root / name
        data = path.read_bytes()
        start = data.index(b'oal_cfg80211_disconnected(')
        end = data.index(b'oal_gfp_enum_uint8 en_gfp)', start)
        data = data[:end] + b'bool locally_generated,\n                                   ' + data[end:]
        if name.endswith('.c'):
            data = replace_exact(data,
                b'cfg80211_disconnected(pst_net_device, us_reason, puc_ie, ul_ie_len, 0, en_gfp);',
                b'cfg80211_disconnected(pst_net_device, us_reason, puc_ie, ul_ie_len, locally_generated, en_gfp);')
        path.write_bytes(data)
    wal = root / 'wifi/wal/wal_linux_rx_rsp.c'
    data = wal.read_bytes()
    pattern = rb'(?m)^( +)st_disconnect_result\.us_disconn_ie_len,\n( +)GFP_ATOMIC\);'
    data, count = re.subn(pattern, lambda m: m[1] + b'st_disconnect_result.us_disconn_ie_len,\n' +
                          m[2] + b'disconnect->locally_generated,\n' + m[2] + b'GFP_ATOMIC);', data)
    if count != 2:
        raise ValueError(f'expected two cfg80211 wrapper calls, found {count}')
    wal.write_bytes(data)
