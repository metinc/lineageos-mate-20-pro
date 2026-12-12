#!/usr/bin/env python3
"""Compare identifiable old Huawei HAL table stores to Android 17 slots.

This static AArch64 disassembly audit is not an ABI or runtime proof. It only
interprets GOT loads and stores in this exact pinned reference binary.
"""
import hashlib
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
BINARY = ROOT / "work/wifi-reference-hal/libwifi-hal.so"
HEADER = ROOT / "work/android/hardware/interfaces/wifi/legacy_headers/include/hardware_legacy/wifi_hal.h"
TOOLS = ROOT / "work/kernel-ack-6.18/prebuilts/clang/host/linux-x86/clang-r584948c/bin"
SHA = "4ad433c2bff43ecfc9467e6e337a79c1f3b36b6705f6d23adbeae6b21118ce5e"


def main():
    if hashlib.sha256(BINARY.read_bytes()).hexdigest() != SHA:
        raise SystemExit("Unexpected reference HAL binary")
    text = HEADER.read_text()
    start = text.index("//wifi HAL function pointer table")
    end = text.index("} wifi_hal_fn;", start)
    fields = re.findall(r"\(\s*\*\s*(\w+)\s*\)", text[start:end])
    relocations = subprocess.check_output([str(TOOLS / "llvm-readobj"), "--relocations", str(BINARY)], text=True)
    syms = {int(addr, 16): sym for addr, sym in re.findall(
        r"^\s*0x([0-9A-Fa-f]+) R_AARCH64_GLOB_DAT (\S+)", relocations, re.M)}
    assembly = subprocess.check_output([str(TOOLS / "llvm-objdump"), "-d",
                                       "--disassemble-symbols=init_wifi_vendor_hal_func_table", str(BINARY)], text=True)
    regs, writes = {}, {}
    for line in assembly.splitlines():
        match = re.search(r"ldr\s+(x\d+), \[\1, #(0x[0-9a-f]+)\]", line)
        if match:
            regs[match[1]] = syms.get(0x2f000 + int(match[2], 16))
        match = re.search(r"stp\s+(x\d+), (x\d+), \[x19(?:, #(0x[0-9a-f]+))?\]", line)
        if match:
            offset = int(match[3] or "0", 16)
            writes[offset], writes[offset + 8] = regs.get(match[1]), regs.get(match[2])
        match = re.search(r"str\s+(x\d+), \[x19, #(0x[0-9a-f]+)\]", line)
        if match:
            writes[int(match[2], 16)] = regs.get(match[1])
    comparisons = [{"offset": offset, "reference": name,
                    "android17": fields[offset // 8] if offset // 8 < len(fields) else None}
                   for offset, name in sorted(writes.items()) if name and offset % 8 == 0]
    if not comparisons or comparisons[0] != {"offset": 0, "reference": "wifi_initialize", "android17": "wifi_initialize"}:
        raise SystemExit("Reference disassembly or Android table layout is unexpected")
    different = [entry for entry in comparisons if entry["reference"] != entry["android17"]]
    if not different:
        raise SystemExit("Expected ABI mismatch not detected; re-audit before using the binary")
    print(json.dumps({"reference_sha256": SHA, "android_header_sha256": hashlib.sha256(HEADER.read_bytes()).hexdigest(),
                      "compared": len(comparisons), "mismatches": different,
                      "limitations": "Static identifiable assignments only; no runtime or type compatibility proof."}, indent=2))


if __name__ == "__main__":
    main()
