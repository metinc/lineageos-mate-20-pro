#!/usr/bin/env python3
"""Capture a fixed, read-only set of HI1103 NV records from reference Android.

The output contains device-specific calibration and a MAC address. It is kept
in ignored work/ with mode 0600, and never printed or added to Git.
"""
from lya_local import REFERENCE_SERIAL
import os
from pathlib import Path
import struct
import subprocess

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "work/wifi-nv-reference"
SERIAL = REFERENCE_SERIAL
ITEMS = ((193, "MACWLAN", 12), (235, "XOA1A0", 88), (236, "XOCOE", 32),
         (340, "WINVRAM", 104), (352, "BTCALNV", 104), (367, "WITXCCK", 104),
         (368, "WITXRF1", 104), (369, "W5GLOW0", 104), (370, "W5GLOW1", 104),
         (384, "WITXLC0", 104), (385, "WITXLC1", 104), (386, "W160MC0", 104),
         (387, "W160MC1", 104), (396, "WC0OFDM", 104), (397, "WC1OFDM", 104),
         (398, "C02G40M", 104), (399, "C12G40M", 104), (400, "WIC0CCK", 104),
         (401, "WIC1CCK", 104))


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    os.chmod(WORK, 0o700)
    target = WORK / "reference-nv-records.bin"
    if target.exists():
        raise SystemExit(f"Refusing to overwrite {target}")
    source = (ROOT / "device/huawei/lya/ack/battery/lya-coul-nv-read.S").read_text()
    source = source.replace("mov x21, #3", f"mov x21, #{len(ITEMS)}")
    source = source[:source.index("requests:\n") + len("requests:\n")]
    for number, name, size in ITEMS:
        name_bytes = name.encode().ljust(8, b"\0")
        source += f" .word 0, 1, {number}\n .byte " + ",".join(str(b) for b in name_bytes)
        source += f"\n .word {size}\n .zero 104\n"
    source += '.section .note.GNU-stack,"",%progbits\n'
    asm = WORK / "wifi-nv-read.S"
    binary = WORK / "wifi-nv-read"
    asm.write_text(source)
    clang = ROOT / "work/android/prebuilts/clang/host/linux-x86/clang-r584948b/bin/clang"
    subprocess.run([str(clang), "--target=aarch64-linux-android", "-nostdlib", "-static",
                    "-fuse-ld=lld", "-Wl,-e,_start,--build-id=none", str(asm), "-o", str(binary)], check=True)
    device_path = "/data/local/tmp/lya-wifi-nv-read"
    subprocess.run(["adb", "-s", SERIAL, "push", str(binary), device_path], check=True,
                   stdout=subprocess.DEVNULL)
    try:
        result = subprocess.run(["adb", "-s", SERIAL, "exec-out", "su", "-c", device_path],
                                check=True, stdout=subprocess.PIPE).stdout
    finally:
        subprocess.run(["adb", "-s", SERIAL, "shell", "rm", "-f", device_path], check=False)
    if len(result) != len(ITEMS) * 128:
        raise RuntimeError("Unexpected NVE response size")
    statuses = []
    for i, (number, _name, _size) in enumerate(ITEMS):
        status, operation, returned = struct.unpack_from("<iII", result, i * 128)
        if operation != 1 or returned != number:
            raise RuntimeError("NVE response identity mismatch")
        statuses.append(status)
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(result)
    print(f"Captured {len(ITEMS)} fixed read-only NV requests: "
          f"{statuses.count(0)} successful; private data stored in {target}")
    print("Failed item numbers:", [number for (number, _, _), status in zip(ITEMS, statuses) if status])


if __name__ == "__main__":
    main()
