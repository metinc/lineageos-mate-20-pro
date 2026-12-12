#!/usr/bin/env python3
"""Prepare a separate ACK system with VNDK 29 and the HIDL service manager."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess

from check_image import Ext4, debug_quote
from prepare_ack_persistent_data import replace, sha

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "work/ack-charging-system-v1/system.img"
BASE_SHA = "8c964b4e1b757b4904d841291356ea385ff9ab418415c4dbc6c782d892e23175"
APEX_SHA = "0ef9b2aed222905c199bec81f211a9390c85dcd2b44c1c0edf9015b6fdc52e7f"
APEX_DIR = "/system/system_ext/apex"
APEX_PATH = f"{APEX_DIR}/com.android.vndk.v29.apex"
HIDL_PATH = "/system/system_ext/etc/vintf/manifest.xml"
HIDL_SHA = "051ad57cdb3d6f86662e2b17f23b7bf6fa01720cc64b52742f45bd2fefad6ae6"
RADIO_SYSTEM_FILES = {APEX_PATH: APEX_SHA, HIDL_PATH: HIDL_SHA}
SYSTEM_NAME = "system-radio-v29.img"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("apex", type=Path, help="verified com.android.vndk.v29.apex")
    parser.add_argument("output", type=Path, help="fresh directory under work/")
    args = parser.parse_args()
    out = args.output.resolve()
    if not out.is_relative_to(ROOT / "work"):
        parser.error("output directory must be under work/")
    if sha(BASE) != BASE_SHA or sha(args.apex) != APEX_SHA:
        raise SystemExit("Base system or VNDK 29 APEX hash mismatch")
    if shutil.disk_usage(ROOT).free < BASE.stat().st_size + args.apex.stat().st_size:
        raise SystemExit("Insufficient disk space for a separate system image")

    os.umask(0o077)
    out.mkdir(parents=True, exist_ok=False)
    original = Ext4(BASE, out)
    if original.stat(APEX_PATH) is not None:
        raise SystemExit("Base system already contains the VNDK 29 APEX")
    v28 = f"{APEX_DIR}/com.android.vndk.v28.apex"
    label = out / "apex-label"
    original.command(f"ea_get -f {debug_quote(str(label))} {v28} security.selinux")
    if label.read_bytes() != b"u:object_r:system_file:s0\0":
        raise SystemExit("Unexpected SELinux label on the base VNDK APEX")
    hidl_label = out / "hidl-label"
    original.command(f"ea_get -f {debug_quote(str(hidl_label))} {HIDL_PATH} security.selinux")
    manager = '    <hal format="hidl" max-level="8">\n        <name>android.hidl.manager</name>\n'
    hidl = out / "system-ext-vintf.xml"
    hidl.write_text(replace(original.read(HIDL_PATH).decode(), manager,
                            manager.replace(' max-level="8"', "")))
    if sha(hidl) != HIDL_SHA:
        raise SystemExit("Unexpected HIDL service manager manifest")

    image = out / SYSTEM_NAME
    subprocess.run(["cp", "--reflink=auto", "--sparse=always", BASE, image], check=True)
    batch = out / "system-debugfs.cmd"
    files = {APEX_PATH: (args.apex.resolve(), label), HIDL_PATH: (hidl, hidl_label)}
    commands = [f"rm {HIDL_PATH}"]
    for path, (source, context) in files.items():
        commands.extend([
            f"write {debug_quote(str(source))} {path}",
            f"set_inode_field {path} mode 0100644",
            f"set_inode_field {path} uid 0",
            f"set_inode_field {path} gid 0",
            f"ea_set -f {debug_quote(str(context))} {path} security.selinux",
        ])
    batch.write_text("\n".join(commands) + "\n")
    with (out / "system-debugfs.log").open("wb") as log:
        subprocess.run(["debugfs", "-w", "-f", batch, image], stdout=log,
                       stderr=subprocess.STDOUT, check=True)
    candidate = Ext4(image, out)
    if candidate.stat(v28) != original.stat(v28) or image.stat().st_size != BASE.stat().st_size:
        raise SystemExit("Unexpected change to the base image layout")
    for path, (source, context) in files.items():
        added = candidate.stat(path)
        if not added or added["type"] != "regular" or added["mode"] != 0o644:
            raise SystemExit(f"Incorrect inode metadata for {path}")
        label_check = context.with_name(context.name + "-readback")
        candidate.command(f"ea_get -f {debug_quote(str(label_check))} {path} security.selinux")
        readback = candidate.dump(path, out / (source.name + ".readback"))
        if sha(readback) != RADIO_SYSTEM_FILES[path] or label_check.read_bytes() != context.read_bytes():
            raise SystemExit(f"Readback differs from the verified input at {path}")
        readback.unlink()
    with (out / "system-e2fsck.log").open("wb") as log:
        subprocess.run(["e2fsck", "-fn", image], stdout=log, stderr=subprocess.STDOUT, check=True)

    report = {
        "base_system_sha256": BASE_SHA,
        "system_name": SYSTEM_NAME,
        "system_sha256": sha(image),
        "files": RADIO_SYSTEM_FILES,
    }
    (out / "manifest.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"ACK radio system prepared at {image}")


if __name__ == "__main__":
    main()
