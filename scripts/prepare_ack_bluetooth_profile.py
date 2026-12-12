#!/usr/bin/env python3
"""Prepare a matched HI1103 Bluetooth derivative of the verified GNSS profile."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess

from build_ack_bluetooth_hal import BINARY, HAL, OUT, ROOT, build_hal
from check_image import Ext4, debug_quote
from prepare_ack_gnss_vendor import VENDOR_NAME as GNSS_VENDOR, MTP_VENDOR_SHA
from prepare_ack_mtp_system import SYSTEM_NAME as GNSS_SYSTEM
from prepare_ack_persistent_data import sha
from prepare_ack_radio_vendor import logged, read_label
from prepare_ack_speaker_boot import prepare_handoff

SYSTEM_NAME = "system-bluetooth-v1.img"
VENDOR_NAME = "vendor-bluetooth-v2.img"
GNSS_VENDOR_SHA = "fd9cec824a83cbb51937f3cd17e4912a53c5d8006f19e3a4ab5f7fc86eeeeeb1"
GNSS_SYSTEM_SHA = "6b3db8a11b2066160275b46237df997b847fec94440b52271804bb4bcfef9447"
PERMISSION = "/system/etc/permissions/lya-unavailable-features.xml"
# Keep a fixed EXT4 edit time so repeated builds can reuse a staged image by hash.
IMAGE_EDIT_TIME = "1795458296"


def patch_image(base, image, out, files, replacements):
    original = Ext4(base, out)
    commands = []
    labels = {}
    for index, (path, (source, mode, kind)) in enumerate(files.items()):
        label_path = out / f"label-{image.stem}-{index}"
        if path in replacements:
            if original.stat(path)["mode"] != mode:
                raise ValueError(f"Unexpected mode at {path}")
            if original.read(path) != replacements[path]:
                raise ValueError(f"Unexpected original content at {path}")
            labels[path] = read_label(original, path, label_path)
            commands.append(f"rm {path}")
        else:
            if original.stat(path):
                raise ValueError(f"Image patch would overwrite {path}")
            labels[path] = f"u:object_r:{kind}:s0\0".encode()
        label_path.write_bytes(labels[path])
        commands.extend((
            f"write {debug_quote(str(source))} {path}",
            f"set_inode_field {path} mode {0o100000 | mode:07o}",
            f"ea_set -f {debug_quote(str(label_path))} {path} security.selinux",
        ))
    subprocess.run(["cp", "--reflink=auto", "--sparse=always", base, image], check=True)
    batch = out / f"{image.stem}.debugfs"
    batch.write_text("\n".join(commands) + "\n")
    with (out / f"{image.stem}-debugfs.log").open("wb") as log:
        subprocess.run(["debugfs", "-w", "-f", batch, image],
                       env=os.environ | {"E2FSPROGS_FAKE_TIME": IMAGE_EDIT_TIME},
                       stdout=log, stderr=subprocess.STDOUT, check=True)
    logged(["e2fsck", "-fn", image], out / f"{image.stem}-e2fsck.log")
    updated = Ext4(image, out)
    label_check = out / "readback-label"
    for path, (source, mode, _) in files.items():
        if (updated.stat(path)["mode"] != mode or updated.read(path) != source.read_bytes()
                or read_label(updated, path, label_check) != labels[path]):
            raise ValueError(f"Image readback failed at {path}")
        label_check.unlink()


def prepare(parent, out):
    base = parent.parent
    profile = json.loads(parent.read_text())
    system_base = base / GNSS_SYSTEM
    vendor_base = base / GNSS_VENDOR
    handoff = base / "mtp-handoff.cpio"
    mounts = base / "prepare-mounts-mtp.sh"
    for path, component in ((system_base, "system"), (vendor_base, "vendor"),
                            (handoff, "handoff"), (mounts, "mounts")):
        if sha(path) != profile[component + "_sha256"]:
            raise ValueError(f"GNSS profile readback failed at {path}")
    if (profile["system_sha256"] != GNSS_SYSTEM_SHA or profile["vendor_sha256"] != GNSS_VENDOR_SHA
            or profile.get("gnss_base_vendor_sha256") != MTP_VENDOR_SHA):
        raise ValueError("Unknown GNSS parent image set")
    if shutil.disk_usage(out.parent).free < system_base.stat().st_size + 2 * vendor_base.stat().st_size:
        raise ValueError("Insufficient disk space to derive the Bluetooth images")

    out.mkdir(mode=0o700)
    binary = build_hal(out)
    permissions = out / "bluetooth-features.xml"
    permissions.write_text("""<?xml version="1.0" encoding="utf-8"?>
<permissions>
    <feature name="android.hardware.bluetooth" />
    <feature name="android.hardware.bluetooth_le" />
</permissions>
""")
    override = ROOT / "device/huawei/lya_ack/permissions/lya-unavailable-features.xml"
    system = out / SYSTEM_NAME
    patch_image(system_base, system, out, {PERMISSION: (permissions, 0o644, None)},
                {PERMISSION: override.read_bytes()})

    original = Ext4(vendor_base, out)
    if b"hal_bluetooth_default_exec" not in original.read("/etc/selinux/precompiled_sepolicy"):
        raise ValueError("Base vendor lacks the Bluetooth HAL domain")
    ueventd_path = "/etc/ueventd.rc"
    original_ueventd = original.read(ueventd_path)
    ueventd = out / "ueventd.rc"
    ueventd.write_bytes(original_ueventd.rstrip() + b"\n/dev/hwbt 0660 bluetooth bluetooth\n")
    contexts_path = "/etc/selinux/vendor_file_contexts"
    original_contexts = original.read(contexts_path)
    contexts = out / "vendor_file_contexts"
    contexts.write_bytes(original_contexts +
                         b"\n/vendor/bin/hw/android\\.hardware\\.bluetooth-service\\.lya u:object_r:hal_bluetooth_default_exec:s0\n"
                         b"/dev/hwbt u:object_r:bt_device:s0\n")
    rc = HAL / "bluetooth-lya.rc"
    vintf = HAL / "bluetooth-lya.xml"
    files = {
        "/bin/hw/" + BINARY: (binary, 0o755, "hal_bluetooth_default_exec"),
        "/etc/init/" + rc.name: (rc, 0o644, "vendor_configs_file"),
        "/etc/vintf/manifest/" + vintf.name: (vintf, 0o644, "vendor_configs_file"),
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
    replacements = {ueventd_path: original_ueventd, contexts_path: original_contexts}
    patch_image(vendor_base, vendor, out, files, replacements)
    checks = {"/mnt/lya-a17-vendor" + path: sha(source)
              for path, (source, _, _) in files.items() if path not in replacements}
    checks["/mnt/lya-a17-system" + PERMISSION] = sha(permissions)
    replaced = {sha(original.dump(path, out / ("original-" + Path(path).name))): sha(files[path][0])
                for path in replacements}
    cpio, script = prepare_handoff(out, vendor_base, vendor, handoff, mounts, checks, replaced,
                                   system=(system_base, system))
    cpio.rename(out / handoff.name)
    script.rename(out / mounts.name)
    profile.update(system_name=SYSTEM_NAME, system_sha256=sha(system),
                   vendor_name=VENDOR_NAME, vendor_sha256=sha(vendor),
                   handoff_sha256=sha(out / handoff.name), mounts_sha256=sha(out / mounts.name),
                   bluetooth_base_vendor_sha256=GNSS_VENDOR_SHA, bluetooth_files=checks)
    manifest = out / "manifest.json"
    manifest.write_text(json.dumps(profile, indent=2) + "\n")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gnss_profile", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    if not out.is_relative_to(ROOT / "work") or out.exists():
        parser.error("use a new output directory under work/")
    print(prepare(args.gnss_profile.resolve(), out))


if __name__ == "__main__":
    main()
