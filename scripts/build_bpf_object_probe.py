#!/usr/bin/env python3
"""Build, but never run or deploy, the standalone ARM64 BPF probe."""
import hashlib
import json
from pathlib import Path
import struct
import subprocess

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "tests/kernel/bpf_object_probe.c"
KERNEL = ROOT / "work/kernel-screen-log/kernel/source"
CLANG = ROOT / "work/android/prebuilts/clang/host/linux-x86/clang-r596125/bin/clang"
UAPI = ROOT / "work/android/bionic/libc/kernel/uapi"
OUTPUT = ROOT / "artifacts/kernel-bpf-object-probe"


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    # Use the candidate BPF ABI with exported Bionic UAPI scalar/syscall headers.
    # Unexported kernel-internal linux/types.h is not a userspace build input.
    include = ROOT / "work/kernel-bpf-object/probe-include"
    (include / "linux").mkdir(parents=True, exist_ok=True)
    (include / "linux/bpf.h").write_bytes((KERNEL / "include/uapi/linux/bpf.h").read_bytes())
    binary = OUTPUT / "bpf-object-probe-arm64"
    cmd = [str(CLANG), "--target=aarch64-linux-android", "-fuse-ld=lld",
           "-std=gnu11", "-Oz", "-Wall", "-Wextra", "-Werror", "-static",
           "-nostdlib", "-nostdinc", "-ffreestanding", "-fno-builtin",
           "-fno-stack-protector", "-fno-pie", "-Wl,-no-pie,-e,_start,--build-id=none",
           "-I" + str(include), "-I" + str(UAPI / "asm-arm64"),
           "-I" + str(UAPI), str(SOURCE), "-o", str(binary)]
    subprocess.run(cmd, check=True)
    data = binary.read_bytes()
    assert data[:6] == b"\x7fELF\x02\x01"
    assert struct.unpack_from("<HH", data, 16) == (2, 183)  # ET_EXEC, AArch64
    phoff = struct.unpack_from("<Q", data, 32)[0]
    entsize, count = struct.unpack_from("<HH", data, 54)
    types = [struct.unpack_from("<I", data, phoff + i * entsize)[0] for i in range(count)]
    assert 2 not in types and 3 not in types  # no dynamic segment or interpreter
    symbols = subprocess.check_output([str(CLANG.with_name("llvm-readelf")), "--symbols", str(binary)], text=True)
    assert not any("UND" in line and line.split()[-1] != "UND" for line in symbols.splitlines())
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    report = {
        "status": "cross_compiled_not_executed", "argv": cmd,
        "source_sha256": sha(SOURCE), "included_source_sha256": sha(ROOT / "tests/kernel/bpf_runtime_probe.c"), "kernel_bpf_uapi_sha256": sha(KERNEL / "include/uapi/linux/bpf.h"),
        "compiler_sha256": sha(CLANG), "binary_sha256": sha(binary), "binary_bytes": len(data),
        "elf": "ELF64 little-endian AArch64 ET_EXEC, no interpreter/dynamic section/undefined imports",
        "phone_operations": 0, "executed_on_host": False, "executed_on_device": False,
        "scope": "BPF object IDs and 24-byte metadata prefixes, map/program ownership, SHA1 tags, isolated UID65534 privilege checks and concurrent ID churn; no attachment or pinning; CONFIG_BPF_JIT=n retained.",
    }
    (ROOT / "reports/kernel-bpf-object-probe.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Built static ARM64 probe; no execution or deployment:", binary)


if __name__ == "__main__":
    main()
