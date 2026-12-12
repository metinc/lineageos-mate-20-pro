#!/usr/bin/env python3
"""Prepare a private opt-in Android Wi-Fi HAL bridge build directory."""
import argparse
import hashlib
from pathlib import Path
import shutil
import struct
import subprocess

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "work/wifi-reference-hal"
TARGET = ROOT / "work/android/vendor/huawei/lya_wifi_hal_bridge"
BRIDGE = ROOT / "device/huawei/lya/ack/wifi/hal"
FILES = {
    "libwifi-hal.so": "4ad433c2bff43ecfc9467e6e337a79c1f3b36b6705f6d23adbeae6b21118ce5e",
    "libhwwifi-hal.so": "cf8d25fa1d3f4563270c99ab34aa1566833f58c7803153de5baabcf0a063939a",
}


def prefer_own_symbols(path):
    """Set DF_SYMBOLIC on the validated ELF64 AArch64 Huawei copy."""
    data = bytearray(path.read_bytes())
    if data[:6] != b"\x7fELF\x02\x01" or struct.unpack_from("<H", data, 18)[0] != 183:
        raise SystemExit("Unexpected reference HAL ELF class, byte order or machine")
    phoff = struct.unpack_from("<Q", data, 32)[0]
    phentsize, phnum = struct.unpack_from("<HH", data, 54)
    if phentsize != 56 or phoff + phentsize * phnum > len(data):
        raise SystemExit("Invalid reference HAL program headers")
    dynamic = []
    for i in range(phnum):
        ph = phoff + i * phentsize
        if struct.unpack_from("<I", data, ph)[0] == 2:  # PT_DYNAMIC
            offset, size = struct.unpack_from("<Q", data, ph + 8)[0], struct.unpack_from("<Q", data, ph + 32)[0]
            if offset + size > len(data) or size % 16:
                raise SystemExit("Invalid reference HAL dynamic segment")
            dynamic.append((offset, size))
    if len(dynamic) != 1:
        raise SystemExit("Expected exactly one dynamic segment")
    offset, size = dynamic[0]
    flags = []
    for pos in range(offset, offset + size, 16):
        tag, value = struct.unpack_from("<QQ", data, pos)
        if tag == 0:
            break
        if tag == 30:  # DT_FLAGS
            flags.append((pos, value))
    if len(flags) != 1 or flags[0][1] != 8:  # Existing DF_BIND_NOW only.
        raise SystemExit("Unexpected reference HAL dynamic flags")
    struct.pack_into("<Q", data, flags[0][0] + 8, flags[0][1] | 2)  # DF_SYMBOLIC
    path.write_bytes(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stock-lib64', type=Path)
    parser.add_argument('--output', type=Path, default=TARGET)
    args = parser.parse_args()
    source = args.stock_lib64 or SOURCE
    target = args.output.resolve()
    if not target.is_relative_to(ROOT / 'work'):
        parser.error('Output must be under work/')
    if target.exists() and args.stock_lib64 is None:
        parser.error(f'Refusing to overwrite {target}')
    for name, digest in FILES.items():
        path = source / name
        if path.is_symlink() or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise SystemExit(f"Reference HAL hash mismatch: {name}")
    target.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source / "libhwwifi-hal.so", target / "libhwwifi-hal.so")
    library = target / "libwifi-hal-reference.so"
    shutil.copyfile(source / "libwifi-hal.so", library)
    subprocess.run(["patchelf", "--set-soname", "libwifi-hal-reference.so", str(library)], check=True)
    soname = subprocess.check_output(["patchelf", "--print-soname", str(library)], text=True).strip()
    if soname != "libwifi-hal-reference.so":
        raise SystemExit("Failed to assign distinct reference HAL SONAME")
    prefer_own_symbols(library)
    for name in ("lya-wifi-legacy-bridge.cpp", "lya-reference.xml"):
        shutil.copyfile(BRIDGE / name, target / name)
    shutil.copyfile(BRIDGE.parent / "lya-wifi-start.sh", target / "lya-wifi-start.sh")
    shutil.copyfile(BRIDGE.parent / "init.lya-wifi.rc", target / "init.lya-wifi.rc")
    # The bridge module is already declared in device/huawei/lya/ack/wifi/hal.
    # Only private prebuilts belong in this namespace; exporting the same bridge
    # from two namespaces makes Kati reject the product as a duplicate module.
    base = '''soong_namespace {}

package {
    default_applicable_licenses: ["Android-Apache-2.0"],
}
'''
    base += '''
license {
    name: "lya_wifi_reference_proprietary_license",
    license_kinds: ["legacy_proprietary"],
}

cc_prebuilt_library_shared {
    name: "libhwwifi-hal",
    licenses: ["lya_wifi_reference_proprietary_license"],
    vendor: true,
    compile_multilib: "64",
    srcs: ["libhwwifi-hal.so"],
    shared_libs: ["liblog", "libcutils", "libc++", "libc", "libm", "libdl"],
}

cc_prebuilt_library_shared {
    name: "libwifi-hal-reference",
    licenses: ["lya_wifi_reference_proprietary_license"],
    vendor: true,
    compile_multilib: "64",
    relative_install_path: "lya-wifi",
    srcs: ["libwifi-hal-reference.so"],
    shared_libs: ["libbase", "libcutils", "liblog", "libnl", "libutils", "libhwwifi-hal", "libc++", "libc", "libm", "libdl"],
}
'''
    (target / "Android.bp").write_text(base)
    (target / "wifi-hal-diagnostic.mk").write_text('''# Explicitly opt in only after HAL and driver integration are ready.
PRODUCT_SOONG_NAMESPACES += vendor/huawei/lya_wifi_hal_bridge
PRODUCT_PACKAGES += libwifi-hal-lya-reference-bridge libwifi-hal-reference libhwwifi-hal
PRODUCT_PACKAGES += android.hardware.wifi-service wpa_supplicant
PRODUCT_VENDOR_PROPERTIES += wifi.interface=wlan0
PRODUCT_COPY_FILES += vendor/huawei/lya_wifi_hal_bridge/lya-reference.xml:$(TARGET_COPY_OUT_VENDOR)/etc/wifi/vendor_hals/lya-reference.xml
PRODUCT_COPY_FILES += vendor/huawei/lya_wifi_hal_bridge/lya-wifi-start.sh:$(TARGET_COPY_OUT_VENDOR)/bin/lya-wifi-start.sh
PRODUCT_COPY_FILES += vendor/huawei/lya_wifi_hal_bridge/init.lya-wifi.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/init.lya-wifi.rc
PRODUCT_COPY_FILES += external/wpa_supplicant_8/wpa_supplicant/aidl/android.hardware.wifi.supplicant-service.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/lya-wpa-supplicant.rc
PRODUCT_COPY_FILES += external/wpa_supplicant_8/wpa_supplicant/wpa_supplicant_template.conf:$(TARGET_COPY_OUT_VENDOR)/etc/wifi/wpa_supplicant.conf
PRODUCT_COPY_FILES += frameworks/native/data/etc/android.hardware.wifi.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.wifi.xml
''')
    print(f"Staged verified Huawei Wi-Fi HALs in {target}")


if __name__ == "__main__":
    main()
