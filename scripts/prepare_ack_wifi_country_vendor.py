#!/usr/bin/env python3
"""Create a vendor image copy containing the device-tested country supplicant."""
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

from check_image import Ext4

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "work/ack-country-integration-v1"
BASE = OUT / "base-vendor.img"
IMAGE = OUT / "vendor-country.img"
BIN = ROOT / "work/android/out/gapps/target/product/lya_ack/vendor/bin/hw/wpa_supplicant"
BASE_SHA = "6387959596f78fc4098735fd61bef5fe5e370a9b9dd3cfd528178f1f6206d031"
BIN_SHA = "2dc689c1956739b236ab55f437b970d75cd618cae63810ab2df048cb1c263fa9"
OLD_SHA = "a4bc33b0a73aab84a6785b174dd029309f665d2d5eab8ac6f1e63e33ba30d92e"
TARGET = "/bin/hw/wpa_supplicant"


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def quote(path):
    value = str(path)
    if '"' in value or "\n" in value:
        raise ValueError("Unsafe debugfs path")
    return '"' + value + '"'


def main():
    if IMAGE.exists() or (OUT / "manifest.json").exists():
        raise SystemExit("Refusing to overwrite a prepared image")
    if sha(BASE) != BASE_SHA or sha(BIN) != BIN_SHA:
        raise SystemExit("Unexpected base image or supplicant hash")
    if shutil.disk_usage(OUT).free < 3 * 1024**3:
        raise SystemExit("At least 3 GiB of host space required")
    old = Ext4(BASE, OUT)
    info = old.stat(TARGET)
    if not info or info["type"] != "regular" or info["mode"] != 0o755:
        raise SystemExit("Unexpected original supplicant metadata")
    if hashlib.sha256(old.read(TARGET)).hexdigest() != OLD_SHA:
        raise SystemExit("Unexpected original supplicant contents")
    stat = old.command("stat " + quote(TARGET)).stdout.decode()
    if "User:     0" not in stat or "Group:  2000" not in stat:
        raise SystemExit("Unexpected original supplicant owner/group")
    label = OUT / "supplicant-label"
    old.command("ea_get -f " + quote(label) + " " + quote(TARGET) + " security.selinux")
    if label.read_bytes() != b"u:object_r:hal_wifi_supplicant_default_exec:s0\0":
        raise SystemExit("Unexpected original supplicant SELinux label")
    subprocess.run(["cp", "--reflink=auto", "--sparse=always", str(BASE), str(IMAGE)], check=True)
    commands = OUT / "vendor-debugfs.cmd"
    commands.write_text("\n".join([
        "rm " + quote(TARGET), "write " + quote(BIN) + " " + quote(TARGET),
        "set_inode_field " + quote(TARGET) + " mode 0100755",
        "set_inode_field " + quote(TARGET) + " uid 0",
        "set_inode_field " + quote(TARGET) + " gid 2000",
        "ea_set -f " + quote(label) + " " + quote(TARGET) + " security.selinux",
    ]) + "\n")
    result = subprocess.run(["debugfs", "-w", "-f", str(commands), str(IMAGE)],
                            capture_output=True, text=True, check=True)
    log = result.stdout + result.stderr
    (OUT / "vendor-debugfs.log").write_text(log)
    if any(s in log for s in ("Couldn't", "File not found", "No space left", "while writing")):
        raise SystemExit("debugfs reported an error")
    new = Ext4(IMAGE, OUT)
    if hashlib.sha256(new.read(TARGET)).hexdigest() != BIN_SHA or new.stat(TARGET)["mode"] != 0o755:
        raise SystemExit("Replacement contents or mode mismatch")
    new_stat = new.command("stat " + quote(TARGET)).stdout.decode()
    if "User:     0" not in new_stat or "Group:  2000" not in new_stat:
        raise SystemExit("Replacement owner/group mismatch")
    check_label = OUT / "supplicant-check-label"
    new.command("ea_get -f " + quote(check_label) + " " + quote(TARGET) + " security.selinux")
    if check_label.read_bytes() != label.read_bytes():
        raise SystemExit("Replacement label mismatch")
    check = subprocess.run(["e2fsck", "-fn", str(IMAGE)], capture_output=True, text=True)
    (OUT / "vendor-e2fsck.log").write_text(check.stdout + check.stderr)
    if check.returncode != 0:
        raise SystemExit(f"e2fsck failed: {check.returncode}")
    manifest = {"status": "host_prepared_not_staged_or_booted", "base_sha256": BASE_SHA,
                "vendor_sha256": sha(IMAGE), "supplicant_sha256": BIN_SHA,
                "original_supplicant_sha256": OLD_SHA, "selinux_label_preserved": True}
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print("COUNTRY_VENDOR_PREPARED", manifest["vendor_sha256"])


if __name__ == "__main__":
    main()
