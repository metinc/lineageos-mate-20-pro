#!/usr/bin/env python3
"""Build ARM64 JIT execution/object probes; never deploy or run them."""
import hashlib
import json
from pathlib import Path
import struct
import subprocess

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "tests/kernel/bpf_jit_probe.c"
KERNEL = ROOT / "work/kernel-screen-log/kernel/source"
CLANG = ROOT / "work/android/prebuilts/clang/host/linux-x86/clang-r596125/bin/clang"
UAPI = ROOT / "work/android/bionic/libc/kernel/uapi"
OUTPUT = ROOT / "artifacts/kernel-bpf-jit-probe"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    include = ROOT / "work/kernel-bpf-jit/probe-include"
    (include / "linux").mkdir(parents=True, exist_ok=True)
    (include / "linux/bpf.h").write_bytes((KERNEL / "include/uapi/linux/bpf.h").read_bytes())
    original_object = ROOT / "tests/kernel/bpf_object_probe.c"
    original_text = original_object.read_text()
    old_check = 'require("JIT disabled in retained config",p.jited_prog_len,0);'
    assert original_text.count(old_check) == 1
    assert original_text.count('require("unprivileged JIT length hidden",pi.jited_prog_len,0);') == 1
    generated = ROOT / "work/kernel-bpf-jit/probe-generated/bpf_object_probe_jit.c"
    generated.parent.mkdir(parents=True, exist_ok=True)
    generated.write_text(original_text.replace(old_check,
        'require("JIT enabled for this regression",p.jited_prog_len>0,1);').replace(
        'this device deliberately retains CONFIG_BPF_JIT=n.',
        'this generated regression expects JIT enabled.'))
    base = [str(CLANG), "--target=aarch64-linux-android", "-fuse-ld=lld",
            "-std=gnu11", "-Oz", "-Wall", "-Wextra", "-Werror", "-static",
            "-nostdlib", "-nostdinc", "-ffreestanding", "-fno-builtin",
            "-fno-stack-protector", "-fno-pie", "-Wl,-no-pie,-e,_start,--build-id=none",
            "-I" + str(include), "-I" + str(UAPI / "asm-arm64"), "-I" + str(UAPI),
            "-I" + str(ROOT / "tests/kernel")]
    variants = {}
    for name, expected, hold, source in [("interpreter", 0, 0, SOURCE),
            ("jit", 1, 0, SOURCE), ("jit-hold", 1, 10, SOURCE), ("object-jit", 1, 0, generated)]:
        binary = OUTPUT / ("bpf-" + name + "-probe-arm64")
        cmd = base + [f"-DEXPECT_JIT={expected}", f"-DJIT_HOLD_SECONDS={hold}", str(source), "-o", str(binary)]
        subprocess.run(cmd, check=True)
        binary.chmod(0o755)
        data = binary.read_bytes()
        assert data[:6] == b"\x7fELF\x02\x01" and struct.unpack_from("<HH", data, 16) == (2, 183)
        phoff = struct.unpack_from("<Q", data, 32)[0]
        entsize, count = struct.unpack_from("<HH", data, 54)
        types = [struct.unpack_from("<I", data, phoff + i * entsize)[0] for i in range(count)]
        assert 2 not in types and 3 not in types
        symbols = subprocess.check_output([str(CLANG.with_name("llvm-readelf")), "--symbols", str(binary)], text=True)
        assert not any("UND" in line and line.split()[-1] != "UND" for line in symbols.splitlines())
        variants[name] = {"path": str(binary.relative_to(ROOT)), "argv": cmd,
                          "expect_jit": expected, "hold_seconds": hold,
                          "source": str(source.relative_to(ROOT)), "source_sha256": sha(source),
                          "mode": "0755",
                          "binary_sha256": sha(binary), "binary_bytes": len(data)}
    report = {
        "status": "cross_compiled_not_executed",
        "source_sha256": sha(SOURCE),
        "included_source_sha256": sha(ROOT / "tests/kernel/bpf_runtime_probe.c"),
        "kernel_bpf_uapi_sha256": sha(KERNEL / "include/uapi/linux/bpf.h"),
        "compiler_sha256": sha(CLANG), "variants": variants,
        "object_regression": {"original_source": str(original_object.relative_to(ROOT)),
                              "original_source_sha256": sha(original_object),
                              "generated_source": str(generated.relative_to(ROOT)),
                              "change": "Only privileged JIT length expectation and explanatory comment; unprivileged length remains zero.",
                              "original_source_and_artifacts_modified": False},
        "elf": "ELF64 little-endian AArch64 ET_EXEC; no interpreter/dynamic section/undefined imports",
        "phone_operations": 0, "executed_on_host": False, "executed_on_device": False,
        "scope": "Private AF_UNIX packets; arithmetic, packet loads, helpers, fixed tail-call boundaries and depth, 32 multi-page program lifecycles. Sysctls controlled externally; no interface/cgroup attachment or pinned object.",
        "limitations": ["Tail-call boundary vectors require the fixed ARM64 emitter before execution.",
                        "Legacy depth is 34 program entries (33 successful tail calls), matching existing interpreter semantics.",
                        "Repeated allocation exercises cleanup; does not independently prove kernel memlock accounting balance.",
                        "Only the explicit jit-hold variant pauses, once for 10 seconds while the first program FD is live."],
    }
    (ROOT / "reports/kernel-bpf-jit-probe.json").write_text(json.dumps(report, indent=2) + "\n")
    for name, entry in variants.items():
        print(name, entry["binary_sha256"], entry["binary_bytes"])


if __name__ == "__main__":
    main()
