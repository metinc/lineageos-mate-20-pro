#!/usr/bin/env python3
"""Prepare the existing persistent handoff for the tested supplicant hash."""
import hashlib
import json
from pathlib import Path
import shutil

from prepare_ack_usb_startup_initramfs import read_archive
import prepare_ack_usb_initramfs as runtime

ROOT = Path(__file__).resolve().parents[1]
PARENT = ROOT / "work/ack-persistent-data-v1"
OUT = ROOT / "work/ack-country-integration-v1"
OLD = "a4bc33b0a73aab84a6785b174dd029309f665d2d5eab8ac6f1e63e33ba30d92e"
NEW = "2dc689c1956739b236ab55f437b970d75cd618cae63810ab2df048cb1c263fa9"
CPIO = "b85fb6462d83724da271cb2fffa75db761293eecb180fadb90bfd66013ab5fb1"


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def main():
    output = OUT / "country-handoff.cpio"
    staged = OUT / "runtime"
    if output.exists() or staged.exists():
        raise SystemExit("Refusing to overwrite handoff candidate")
    manifest = json.loads((OUT / "manifest.json").read_text())
    if (manifest["supplicant_sha256"] != NEW or
            sha(OUT / "vendor-country.img") != manifest["vendor_sha256"] or
            sha(PARENT / "lya-wifi-handoff.cpio") != CPIO):
        raise SystemExit("Candidate or original handoff hash mismatch")
    before = read_archive((PARENT / "lya-wifi-handoff.cpio").read_bytes())
    if before["sbin/lya-usb-init"][1] != (PARENT / "runtime-build/init").read_bytes():
        raise SystemExit("Original handoff runtime differs from recorded build")
    shutil.copytree(PARENT / "runtime", staged)
    header = staged / "android-handoff.h"
    content = header.read_text()
    if content.count(OLD) != 1:
        raise SystemExit("Unexpected handoff hash check")
    header.write_text(content.replace(OLD, NEW))
    mounts = (PARENT / "prepare-mounts.sh").read_text()
    if mounts.count(OLD) != 1:
        raise SystemExit("Unexpected mount hash check")
    (OUT / "prepare-mounts-country.sh").write_text(mounts.replace(OLD, NEW))
    runtime.RUNTIME = staged
    runtime.WORKDIR = OUT / "runtime-build"
    binary, _, commands, _ = runtime.compile_runtime(False)
    after = dict(before)
    mode, _, major, minor = before["sbin/lya-usb-init"]
    after["sbin/lya-usb-init"] = (mode, binary.read_bytes(), major, minor)
    payload = runtime.archive([(name, *entry) for name, entry in after.items()])
    if read_archive(payload) != after or [n for n in before if before[n] != after[n]] != ["sbin/lya-usb-init"]:
        raise SystemExit("Unexpected cpio changes")
    output.write_bytes(payload)
    result = {"status": "host_prepared_not_device_tested", "parent_cpio_sha256": CPIO,
              "vendor_sha256": manifest["vendor_sha256"], "supplicant_sha256": NEW,
              "cpio_sha256": sha(output), "compile_commands": commands}
    (OUT / "handoff-manifest.json").write_text(json.dumps(result, indent=2) + "\n")
    print("COUNTRY_HANDOFF_PREPARED", result["cpio_sha256"])


if __name__ == "__main__":
    main()
