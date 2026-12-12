#!/usr/bin/env python3
"""Stage the LYA HI1103 country-code fallback in the pinned Android checkout."""
import argparse
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path("external/wpa_supplicant_8/wpa_supplicant/aidl/sta_iface.cpp")
UPSTREAM_SHA256 = "bda2d59d61b823eeb047d02f124f3172bb1efc148278210cccb91a1eab635773"
OLD = '''\tif (!status.isOk()) {
\t\treturn status;
\t}
\tstruct p2p_data *p2p = wpa_s->global->p2p;
'''
NEW = '''\tif (!status.isOk()) {
\t\t// LYA HI1103: use the tested nl80211 vendor command when the
\t\t// generic supplicant COUNTRY command is unavailable.
\t\t// nlattr length includes its four-byte native-endian header; padding
\t\t// is outside the attribute length but inside the vendor data.
\t\tstruct {
\t\t\tu16 len;
\t\t\tu16 type;
\t\t\tu8 country[2];
\t\t\tu8 padding[2];
\t\t} attr = {6, 4, {code[0], code[1]}, {0, 0}};
\t\tstatic_assert(sizeof(attr) == 8, "unexpected nlattr layout");
\t\tif (!((code[0] >= 'A' && code[0] <= 'Z' &&
\t\t       code[1] >= 'A' && code[1] <= 'Z') ||
\t\t      (code[0] == '0' && code[1] == '0')) ||
\t\t    wpa_drv_vendor_cmd(wpa_s, 0x001a11, 0x100e,
\t\t                       reinterpret_cast<const u8 *>(&attr),
\t\t                       sizeof(attr), NESTED_ATTR_NOT_USED,
\t\t                       nullptr) != 0) {
\t\t\treturn status;
\t\t}
\t}
\tstruct p2p_data *p2p = wpa_s->global->p2p;
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-dir', type=Path, default=ROOT / 'work/android')
    path = parser.parse_args().source_dir / SOURCE
    raw = path.read_bytes()
    source = raw.decode()
    if NEW in source:
        print("LYA country fallback already staged")
        return
    if hashlib.sha256(raw).hexdigest() != UPSTREAM_SHA256 or source.count(OLD) != 1:
        raise SystemExit("Unexpected supplicant source; refusing to modify it")
    path.write_text(source.replace(OLD, NEW, 1))
    print("Staged LYA country fallback in pinned supplicant source")


if __name__ == "__main__":
    main()
