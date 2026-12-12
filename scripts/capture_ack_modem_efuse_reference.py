#!/usr/bin/env python3
"""Capture the stock chip and die IDs without exposing them in output."""

import base64
import hashlib
import json
import os
import re
import subprocess

from stage_ack_modem_nv_seeds import (
    EFUSE_CAPTURE, EFUSE_NAME, EFUSE_SIZE, REFERENCE, ROOT, adb, device, reference_guard,
)
from verify_ack_ufs_resources_device import build_id


def main():
    os.umask(0o077)
    if EFUSE_CAPTURE.exists():
        raise SystemExit("Preserve the existing private eFuse ID capture")
    source = json.loads(REFERENCE.read_text())
    notes = base64.b64decode(device("cat /sys/kernel/notes | base64\n"))
    if build_id(notes) != source["kernel_build_id"]:
        raise SystemExit("Unexpected reference kernel build")
    boot = device("cat /proc/sys/kernel/random/boot_id\n").strip()
    if not re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", boot):
        raise SystemExit("Missing reference boot ID")
    device(reference_guard(boot, source))

    EFUSE_CAPTURE.mkdir(mode=0o700, parents=True)
    asm = ROOT / "device/huawei/lya/ack/modem/lya-efuse-ids-read.S"
    binary = EFUSE_CAPTURE / "read"
    compiler = ROOT / "work/android/prebuilts/clang/host/linux-x86/clang-r584948b/bin/clang"
    subprocess.run([str(compiler), "--target=aarch64-linux-android", "-nostdlib", "-static",
                    "-fuse-ld=lld", "-Wl,-e,_start,--build-id=none", str(asm), "-o", str(binary)],
                   check=True, timeout=30)
    directory = adb("shell", "-T", "mktemp", "-d", "/data/local/tmp/lya-efuse.XXXXXXXX",
                    capture_output=True, text=True, timeout=30).stdout.strip()
    if not re.fullmatch(r"/data/local/tmp/lya-efuse\.[A-Za-z0-9]+", directory):
        raise SystemExit("Unexpected device helper path")
    probe = directory + "/read"
    try:
        adb("push", binary, probe, capture_output=True, timeout=30)
        data = adb("exec-out", "su", "-c", probe, capture_output=True, timeout=30).stdout
        check = adb("exec-out", "su", "-c", probe, capture_output=True, timeout=30).stdout
        device(reference_guard(boot, source))
    finally:
        adb("shell", "-T", "rm", "-f", probe, capture_output=True, timeout=30)
        adb("shell", "-T", "rmdir", directory, capture_output=True, timeout=30)
    if len(data) != EFUSE_SIZE or data != check:
        raise SystemExit("eFuse ID read failed size or repeat-read verification")
    (EFUSE_CAPTURE / EFUSE_NAME).write_bytes(data)
    (EFUSE_CAPTURE / "manifest.json").write_text(json.dumps({
        "boot_id": boot, "kernel_build_id": source["kernel_build_id"],
        "read_ioctls": [0x1000, 0x2000], "stored": True, "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(), "repeat_read_verified": True,
    }, indent=2) + "\n")
    print("Verified and stored the private stock chip and die IDs")


if __name__ == "__main__":
    main()
