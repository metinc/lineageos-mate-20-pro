#!/usr/bin/env python3
"""Read-only inspection of the opt-in HI1103 vendor image."""
import hashlib
import argparse
import json
from pathlib import Path
import struct
import xml.etree.ElementTree as ET

from check_image import Ext4

ROOT = Path(__file__).resolve().parents[1]
IMAGE = ROOT / "work/android/out/gapps/target/product/lya_ack/vendor.img"
STAGE = ROOT / "work/android/out/gapps/target/product/lya_ack/vendor"
WORK = ROOT / "work/lya-wifi-vendorimage-check"
REPORT = ROOT / "reports/hi1103-vendorimage-check.json"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def has_symbolic_flag(data):
    if data[:6] != b"\x7fELF\x02\x01" or len(data) < 64:
        return False
    phoff = struct.unpack_from("<Q", data, 32)[0]
    phentsize, phnum = struct.unpack_from("<HH", data, 54)
    if phentsize != 56 or phoff + phentsize * phnum > len(data):
        return False
    for i in range(phnum):
        ph = phoff + i * phentsize
        if struct.unpack_from("<I", data, ph)[0] != 2:
            continue
        offset = struct.unpack_from("<Q", data, ph + 8)[0]
        size = struct.unpack_from("<Q", data, ph + 32)[0]
        if offset + size > len(data) or size % 16:
            return False
        for pos in range(offset, offset + size, 16):
            tag, value = struct.unpack_from("<QQ", data, pos)
            if tag == 0:
                break
            if tag == 30 and value & 2:  # DT_FLAGS / DF_SYMBOLIC
                return True
    return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--require-services", action="store_true")
    parser.add_argument("--allow-staged-helper", action="store_true",
                        help="Allow an older helper if image and build staging match")
    args = parser.parse_args()
    WORK.mkdir(mode=0o700, parents=True, exist_ok=True)
    fs = Ext4(IMAGE, WORK)
    files = json.loads((ROOT / "reports/hi1103-reference-firmware.json").read_text())["files"]
    for relative, expected in files.items():
        data = fs.read("/" + relative, limit=128 * 1024 * 1024)
        if digest(data) != expected:
            raise SystemExit(f"Firmware image mismatch: {relative}")
    paths = ("lib64/libwifi-hal-lya-reference-bridge.so", "lib64/libhwwifi-hal.so",
             "lib64/lya-wifi/libwifi-hal-reference.so", "etc/wifi/vendor_hals/lya-reference.xml",
             "bin/lya-wifi-start.sh")
    for relative in paths:
        data = fs.read("/" + relative, limit=16 * 1024 * 1024)
        if data != (STAGE / relative).read_bytes():
            raise SystemExit(f"Vendor staging/image mismatch: {relative}")
    descriptor = ET.fromstring(fs.read("/etc/wifi/vendor_hals/lya-reference.xml"))
    if (descriptor.tag != "WifiVendorHal" or descriptor.get("version") != "1" or
            descriptor.findtext("path") != "/vendor/lib64/libwifi-hal-lya-reference-bridge.so" or
            descriptor.findtext("primary") != "1"):
        raise SystemExit("Unexpected Wi-Fi HAL descriptor")
    helper = fs.read("/bin/lya-wifi-start.sh")
    helper_current = helper == (ROOT / "device/huawei/lya/ack/wifi/lya-wifi-start.sh").read_bytes()
    if not helper_current and not args.allow_staged_helper:
        raise SystemExit("Startup helper differs from maintained source")
    if args.require_services:
        if not has_symbolic_flag(fs.read("/lib64/lya-wifi/libwifi-hal-reference.so")):
            raise SystemExit("Reference HAL lacks DF_SYMBOLIC")
        for path in ("/bin/hw/android.hardware.wifi-service", "/bin/hw/wpa_supplicant",
                     "/etc/init/lya-wpa-supplicant.rc", "/etc/wifi/wpa_supplicant.conf",
                     "/etc/permissions/android.hardware.wifi.xml", "/etc/init/init.lya-wifi.rc",
                     "/etc/vintf/manifest/android.hardware.wifi-service.xml",
                     "/etc/vintf/manifest/android.hardware.wifi.supplicant.xml"):
            if not fs.stat(path):
                raise SystemExit(f"Wi-Fi service input missing: {path}")
        features = ET.fromstring(fs.read("/etc/permissions/android.hardware.wifi.xml"))
        if not any(node.get("name") == "android.hardware.wifi" for node in features.findall("feature")):
            raise SystemExit("Wi-Fi hardware feature is not declared")
        if fs.read("/etc/init/init.lya-wifi.rc") != (ROOT / "device/huawei/lya/ack/wifi/init.lya-wifi.rc").read_bytes():
            raise SystemExit("Wi-Fi data-directory init file differs from maintained source")
        for filename, interface in (("android.hardware.wifi-service.xml", "IWifi/default"),
                                    ("android.hardware.wifi.supplicant.xml", "ISupplicant/default")):
            manifest = ET.fromstring(fs.read("/etc/vintf/manifest/" + filename))
            if interface not in [item.text for item in manifest.findall("./hal/fqname")]:
                raise SystemExit(f"Missing VINTF interface: {interface}")
        properties = fs.read("/build.prop").decode().splitlines()
        if [line for line in properties if line.startswith("wifi.interface=")] != ["wifi.interface=wlan0"]:
            raise SystemExit("Unexpected Wi-Fi interface property")
    with IMAGE.open("rb") as image:
        image_sha = hashlib.file_digest(image, "sha256").hexdigest()
    REPORT.write_text(json.dumps({"status": "image_contents_checked_not_device_tested",
                                  "image_sha256": image_sha,
                                  "firmware_files_checked": len(files),
                                  "additional_paths_checked": list(paths),
                                  "services_checked": args.require_services,
                                  "helper_matches_current_source": helper_current,
                                  "limitations": ["No HAL runtime or hardware verification.",
                                                  "No private NVE calibration included."]}, indent=2) + "\n")
    print(f"Checked {len(files)} firmware inputs and {len(paths)} integration files")


if __name__ == "__main__":
    main()
