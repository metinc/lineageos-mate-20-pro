#!/usr/bin/env python3
"""Prepare matched Android 17 images for the Mate 20 Pro PN80T NFC reader."""
import argparse
import json
from pathlib import Path
import shutil

from build_ack_nfc_hal import ANDROID, BINARY, HAL, OUT, ROOT, build_hal
from check_image import Ext4
from prepare_ack_bluetooth_profile import (
    IMAGE_EDIT_TIME, SYSTEM_NAME, VENDOR_NAME as BT_VENDOR, patch_image,
)
from prepare_ack_persistent_data import sha
from prepare_ack_radio_vendor import logged
from prepare_ack_speaker_boot import prepare_handoff

VENDOR_NAME = "vendor-nfc-v3.img"
BT_SYSTEM_SHA = "20afe817cc727a796ce4fe556532994efa671a2f0a2edfd3a3b6c6be7889910f"
BT_VENDOR_SHA = "4f44c1501b3e270c366d4ecf9dfbfb582bb583f18b16825338c5ec8d81e171a5"
FEATURE = "/etc/permissions/android.hardware.nfc.xml"
VENDOR_RESERVE_KIB = 64 * 1024


def prepare(parent, out):
    profile = json.loads(parent.read_text())
    base = parent.parent
    system_base = base / SYSTEM_NAME
    vendor_base = base / BT_VENDOR
    handoff = base / "mtp-handoff.cpio"
    mounts = base / "prepare-mounts-mtp.sh"
    if (profile["system_sha256"], profile["vendor_sha256"]) != (BT_SYSTEM_SHA, BT_VENDOR_SHA):
        raise ValueError("Unknown Bluetooth parent image set")
    for component, path in (("system", system_base), ("vendor", vendor_base),
                            ("handoff", handoff), ("mounts", mounts)):
        if sha(path) != profile[component + "_sha256"]:
            raise ValueError(f"Bluetooth profile readback failed at {path}")
    if shutil.disk_usage(out.parent).free < 2 * vendor_base.stat().st_size:
        raise ValueError("Insufficient disk space to prepare the NFC images")

    out.mkdir(mode=0o700)
    binary = build_hal(out)
    feature = ANDROID / "frameworks/native/data/etc/android.hardware.nfc.xml"
    (out / SYSTEM_NAME).hardlink_to(system_base)

    original = Ext4(vendor_base, out)
    if b"hal_nfc_default_exec" not in original.read("/etc/selinux/precompiled_sepolicy"):
        raise ValueError("Base vendor lacks the NFC HAL domain")
    ueventd_path = "/etc/ueventd.rc"
    contexts_path = "/etc/selinux/vendor_file_contexts"
    replacements = {path: original.read(path) for path in (ueventd_path, contexts_path)}
    ueventd = out / "ueventd.rc"
    ueventd.write_bytes(replacements[ueventd_path].rstrip() + b"\n/dev/pn544 0660 nfc nfc\n")
    contexts = out / "vendor_file_contexts"
    contexts.write_bytes(replacements[contexts_path].rstrip() +
                         b"\n/vendor/bin/hw/android\\.hardware\\.nfc-service\\.lya u:object_r:hal_nfc_default_exec:s0\n")
    rc = HAL / "nfc-lya.rc"
    vintf = HAL / "nfc-lya.xml"
    files = {
        "/bin/hw/" + BINARY: (binary, 0o755, "hal_nfc_default_exec"),
        "/etc/init/" + rc.name: (rc, 0o644, "vendor_configs_file"),
        "/etc/vintf/manifest/" + vintf.name: (vintf, 0o644, "vendor_configs_file"),
        FEATURE: (feature, 0o644, "vendor_configs_file"),
        ueventd_path: (ueventd, 0o644, None),
        contexts_path: (contexts, 0o644, None),
    }
    tools = OUT / "host/linux-x86/bin"
    logged([tools / "host_init_verifier", rc], out / "init-verifier.log")
    manifests = [original.dump("/etc/vintf/manifest.xml", out / "base-device.xml")]
    for entry in original.listdir("/etc/vintf/manifest"):
        if entry["name"].endswith(".xml"):
            manifests.append(original.dump(entry["path"], out / entry["name"]))
    logged([tools / "assemble_vintf", "-i", ":".join(map(str, [*manifests, vintf])),
            "-o", out / "merged-device.xml"], out / "assemble-vintf.log")
    vendor = out / VENDOR_NAME
    patch_image(vendor_base, vendor, out, files, replacements)
    resize = ["env", f"E2FSPROGS_FAKE_TIME={IMAGE_EDIT_TIME}", "resize2fs"]
    logged([*resize, "-M", vendor], out / "vendor-compact.log")
    # Leave room for the launcher's speaker and microphone vendor derivative.
    reserved = vendor.stat().st_size // 1024 + VENDOR_RESERVE_KIB
    logged([*resize, vendor, f"{reserved}K"], out / "vendor-reserve.log")
    logged(["e2fsck", "-fn", vendor], out / "vendor-final-e2fsck.log")
    checks = {"/mnt/lya-a17-vendor" + path: sha(source)
              for path, (source, _, _) in files.items() if path not in replacements}
    replaced = {sha(original.dump(path, out / ("original-" + Path(path).name))): sha(files[path][0])
                for path in replacements}
    cpio, script = prepare_handoff(out, vendor_base, vendor, handoff, mounts, checks, replaced)
    cpio.rename(out / handoff.name)
    script.rename(out / mounts.name)
    profile.update(vendor_name=VENDOR_NAME, vendor_sha256=sha(vendor), vendor_bytes=vendor.stat().st_size,
                   handoff_sha256=sha(out / handoff.name), mounts_sha256=sha(out / mounts.name),
                   nfc_base_vendor_sha256=BT_VENDOR_SHA, nfc_files=checks)
    manifest = out / "manifest.json"
    manifest.write_text(json.dumps(profile, indent=2) + "\n")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bluetooth_profile", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    if not out.is_relative_to(ROOT / "work") or out.exists():
        parser.error("use a new output directory under work/")
    print(prepare(args.bluetooth_profile.resolve(), out))


if __name__ == "__main__":
    main()
