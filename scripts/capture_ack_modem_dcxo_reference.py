#!/usr/bin/env python3
"""Capture the fixed CALC1C2 item from the rooted stock LYA kernel."""

import base64
import hashlib
import json
import os
import re
import struct
import subprocess

from stage_ack_modem_nv_seeds import (
    DCXO_CAPTURE, DCXO_NAME, DCXO_SIZE, REFERENCE, ROOT, adb, device, reference_guard,
)
from verify_ack_ufs_resources_device import build_id


def main():
    os.umask(0o077)
    if DCXO_CAPTURE.exists():
        raise SystemExit("Preserve the existing private CALC1C2 capture")
    source = json.loads(REFERENCE.read_text())
    notes = base64.b64decode(device("cat /sys/kernel/notes | base64\n"))
    if build_id(notes) != source["kernel_build_id"]:
        raise SystemExit("Unexpected reference kernel build")
    boot = device("cat /proc/sys/kernel/random/boot_id\n").strip()
    if not re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", boot):
        raise SystemExit("Missing reference boot ID")
    device(reference_guard(boot, source))

    DCXO_CAPTURE.mkdir(mode=0o700, parents=True)
    template = ROOT / "device/huawei/lya/ack/battery/lya-coul-nv-read.S"
    body = template.read_text().split(".text\n", 1)[1].split("requests:\n", 1)[0]
    if body.count("mov x21, #3") != 1:
        raise SystemExit("Unexpected read-only NVE helper template")
    asm = DCXO_CAPTURE / "read.S"
    asm.write_text(
        ".text\n" + body.replace("mov x21, #3", "mov x21, #1") + "requests:\n"
        ' .word 0, 1, 259\n .ascii "CALC1C2\\0"\n'
        f" .word {DCXO_SIZE}\n .zero 104\n"
        '.section .note.GNU-stack,"",%progbits\n'
    )
    compiler = ROOT / "work/android/prebuilts/clang/host/linux-x86/clang-r584948b/bin/clang"
    binary = DCXO_CAPTURE / "read"
    subprocess.run([str(compiler), "--target=aarch64-linux-android", "-nostdlib", "-static",
                    "-fuse-ld=lld", "-Wl,-e,_start,--build-id=none", str(asm), "-o", str(binary)],
                   check=True, timeout=30)
    directory = adb("shell", "-T", "mktemp", "-d", "/data/local/tmp/lya-dcxo.XXXXXXXX",
                    capture_output=True, text=True, timeout=30).stdout.strip()
    if not re.fullmatch(r"/data/local/tmp/lya-dcxo\.[A-Za-z0-9]+", directory):
        raise SystemExit("Unexpected device helper path")
    probe = directory + "/read"
    try:
        adb("push", binary, probe, capture_output=True, timeout=30)
        # Run the fixed reader twice within the checked boot and compare without exposing bytes.
        data = adb("exec-out", "su", "-c", probe, capture_output=True, timeout=30).stdout
        check = adb("exec-out", "su", "-c", probe, capture_output=True, timeout=30).stdout
        device(reference_guard(boot, source))
    finally:
        adb("shell", "-T", "rm", "-f", probe, capture_output=True, timeout=30)
        adb("shell", "-T", "rmdir", directory, capture_output=True, timeout=30)
    if len(data) != 128 or data != check or struct.unpack_from("<iII8sI", data) != (
        0, 1, 259, b"CALC1C2\0", DCXO_SIZE
    ):
        raise SystemExit("CALC1C2 read failed metadata or repeat-read verification")
    record = data[24:24 + DCXO_SIZE]
    (DCXO_CAPTURE / DCXO_NAME).write_bytes(record)
    (DCXO_CAPTURE / "manifest.json").write_text(json.dumps({
        "boot_id": boot, "kernel_build_id": source["kernel_build_id"],
        "item": 259, "operation": 1, "ioctl_status": 0, "stored": True,
        "bytes": len(record), "sha256": hashlib.sha256(record).hexdigest(),
        "repeat_read_verified": True,
    }, indent=2) + "\n")
    print("Verified and stored the private six-byte CALC1C2 record")


if __name__ == "__main__":
    main()
