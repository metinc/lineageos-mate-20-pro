#!/usr/bin/env python3
"""Stage the EMUI 12 radio files and test their private linker namespace offline."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

from prepare_ack_persistent_data import sha

ROOT = Path(__file__).resolve().parents[1]
CAPTURE_SHA = "02a6ff53ddc057df38e4adf1c6673fdc66e8a837a705ef7b9166c1e39b0688d2"
VINTF_SHA = "444eddcbdb90cad3f02c34f6d0f6ec62286a1703eaaaebcb2aaa8a3bb9d7c7bc"
RILD = "vendor/bin/hw/rild"
VENDOR_LIBS = "vendor/lib64"
VNDK_LIBS = "apex/com.android.vndk.v29/lib64"
RUNTIME_LIBS = "apex/com.android.runtime/lib64/bionic"
SYSTEM_LIBS = "system/lib64"
RADIO_HALS = {
    "android.hardware.radio",
    "android.hardware.radio.config",
    "vendor.huawei.hardware.hisiradio",
    "vendor.huawei.hardware.radio",
    "vendor.huawei.hardware.radio.chr",
    "vendor.huawei.hardware.radio.deprecated",
    "vendor.huawei.hardware.radio.ims",
}


def linker_config(executables, search_paths):
    directories = "".join(f"dir.lya_radio = {path}\n" for path in executables)
    return (directories + "\n[lya_radio]\nnamespace.default.isolated = true\n"
            + "namespace.default.search.paths = " + ":".join(map(str, search_paths)) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, help="verified archived radio capture")
    parser.add_argument("product", type=Path, help="extracted VNDK 29 and matched Android runtime")
    parser.add_argument("output", type=Path, help="fresh directory under work/")
    args = parser.parse_args()
    capture = args.capture.resolve()
    product = args.product.resolve()
    out = args.output.resolve()
    if not out.is_relative_to(ROOT / "work"):
        parser.error("output directory must be under work/")
    capture_manifest = capture / "manifest.json"
    vintf = capture / "vendor/etc/vintf/manifest.xml"
    if sha(capture_manifest) != CAPTURE_SHA or sha(vintf) != VINTF_SHA:
        raise SystemExit("EMUI 12 capture or vendor manifest hash mismatch")
    entries = json.loads(capture_manifest.read_text())["libraries"]
    subprocess.run([sys.executable, str(ROOT / "scripts/check_ack_radio_elf.py"),
                    "--vndk-version", "29", capture, product], check=True)

    os.umask(0o077)
    out.mkdir(parents=True, exist_ok=False)
    for path, metadata in sorted(entries.items()):
        source = capture / path.lstrip("/")
        target = out / path.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        target.chmod(0o755 if path == "/" + RILD else 0o644)
        if sha(target) != metadata["sha256"]:
            raise SystemExit(f"Archived radio file changed during staging: {path}")

    fragment = ET.Element("manifest", {"version": "1.0", "type": "device"})
    for hal in ET.parse(vintf).getroot().findall("hal"):
        if hal.findtext("name") in RADIO_HALS:
            fragment.append(hal)
    if {hal.findtext("name") for hal in fragment} != RADIO_HALS:
        raise SystemExit("Unexpected radio declarations in the archived manifest")
    ET.indent(fragment)
    (out / "radio-vintf.xml").write_text(ET.tostring(fragment, encoding="unicode") + "\n")

    device_paths = (VENDOR_LIBS, VNDK_LIBS, RUNTIME_LIBS, SYSTEM_LIBS)
    (out / "ld.config.radio.txt").write_text(linker_config(
        ["/vendor/bin/hw"], ["/" + directory for directory in device_paths]))

    # Use paths within the staged tree and the matched product for the QEMU run.
    # --list maps dependencies without running rild or invoking constructors.
    host_config = out / "ld.config.host.txt"
    host_config.write_text(linker_config(
        [(out / RILD).parent, out / VENDOR_LIBS],
        [out / VENDOR_LIBS, *(product / name for name in device_paths[1:])]))
    for binary in (RILD, *(f"{VENDOR_LIBS}/{name}" for name in (
            "libbalong-ril.so", "libbalong-ril-1.so", "libbalong-ril-2.so"))):
        command = ["qemu-aarch64", "-L", product, "-U", "LD_LIBRARY_PATH", "-U", "LD_PRELOAD",
                   "-E", f"LD_CONFIG_FILE={host_config}",
                   product / "apex/com.android.runtime/bin/linker64", "--list", out / binary]
        log = out / (Path(binary).name + ".linker.log")
        with log.open("wb") as stream:
            subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT,
                           timeout=20, check=True)
        output = log.read_text()
        if "Warning:" in output or str(product / VNDK_LIBS) not in output:
            raise SystemExit(f"Linker did not use the VNDK 29 namespace for {binary}")

    report = {
        "capture_sha256": CAPTURE_SHA,
        "files": {path: value["sha256"] for path, value in entries.items()},
        "radio_vintf_sha256": sha(out / "radio-vintf.xml"),
        "linker_config_sha256": sha(out / "ld.config.radio.txt"),
    }
    (out / "manifest.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"Verified the radio linker namespace and staged {len(entries)} files in {out}")


if __name__ == "__main__":
    main()
