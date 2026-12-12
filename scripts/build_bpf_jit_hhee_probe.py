#!/usr/bin/env python3
"""Build ARM64 JIT execution/object probes; never deploy or run them."""
import hashlib
import json
from pathlib import Path
import struct
import subprocess

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "work/kernel-bpf-jit-hhee/probe-generated/bpf_jit_instrumented_v2.c"
KERNEL = ROOT / "work/kernel-screen-log/kernel/source"
CLANG = ROOT / "work/android/prebuilts/clang/host/linux-x86/clang-r596125/bin/clang"
UAPI = ROOT / "work/android/bionic/libc/kernel/uapi"
OUTPUT = ROOT / "artifacts/kernel-bpf-jit-hhee-probe-v2"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    original = (ROOT / "tests/kernel/bpf_jit_probe.c").read_text()
    instrumented = original.replace('static int results=-1;', 'static int results=-1;\nstatic int trace_first=1;')
    instrumented = instrumented.replace('    long fd=bpf(BPF_PROG_LOAD,&a);', '    if(trace_first){print("JIT_PHASE LOAD_BEGIN name=");print(name);print("\\n");}\n    long fd=bpf(BPF_PROG_LOAD,&a);')
    instrumented = instrumented.replace('    memset(verifier_log,0,sizeof(verifier_log));*info=information(fd);', '    if(trace_first)print("JIT_PHASE LOAD_RETURNED\\n");\n    memset(verifier_log,0,sizeof(verifier_log));*info=information(fd);')
    for token, phase in [('    require("attach owned socket filter"', 'ATTACH_BEGIN'),
                         ('    require("nonblocking receive"', 'ATTACH_RETURNED'),
                         ('    require("send private test packet"', 'SEND_BEGIN'),
                         ('    require("receive entire test packet"', 'SEND_RETURNED'),
                         ('    if(after)*after=boot_clock();', 'RECEIVE_RETURNED')]:
        assert instrumented.count(token)==1
        instrumented = instrumented.replace(token, '    if(trace_first)print("JIT_PHASE '+phase+'\\n");\n'+token)
    instrumented = instrumented.replace('    close_fd(pair[0]);close_fd(pair[1]);', '    close_fd(pair[0]);close_fd(pair[1]);trace_first=0;')
    instrumented = instrumented.replace('    if(trace_first){print("JIT_PHASE LOAD_BEGIN', '    trace_first=show;\n    if(trace_first){print("JIT_PHASE LOAD_BEGIN')
    smoke = r'''
static void simple_execution_smoke(void)
{
    count=0;
    emit(BPF_ALU64|BPF_MOV|BPF_K,0,0,0,64);
    emit(BPF_JMP|BPF_EXIT,0,0,0,0);
    struct program_info info;
    int fd=load_program("simple_return64",&info,1);
    __u64 values[32];execute(fd,values,0,0);close_fd(fd);
    print("PASS two-instruction execution without helpers\n");
}
'''
    instrumented = instrumented.replace('__attribute__((noreturn)) void _start(void)', smoke+'\n__attribute__((noreturn)) void _start(void)')
    instrumented = instrumented.replace('    arithmetic();packet_and_helpers();', '    simple_execution_smoke();arithmetic();packet_and_helpers();')
    for old, new in [('i<1200', 'i<600'), ('large_1200_adds', 'large_600_adds'), ('values[0],1200', 'values[0],600')]:
        assert instrumented.count(old) == 1
        instrumented = instrumented.replace(old, new)
    SOURCE.parent.mkdir(parents=True, exist_ok=True)
    SOURCE.write_text(instrumented)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    include = ROOT / "work/kernel-bpf-jit-hhee/probe-include"
    (include / "linux").mkdir(parents=True, exist_ok=True)
    (include / "linux/bpf.h").write_bytes((KERNEL / "include/uapi/linux/bpf.h").read_bytes())
    original_object = ROOT / "tests/kernel/bpf_object_probe.c"
    original_text = original_object.read_text()
    old_check = 'require("JIT disabled in retained config",p.jited_prog_len,0);'
    assert original_text.count(old_check) == 1
    assert original_text.count('require("unprivileged JIT length hidden",pi.jited_prog_len,0);') == 1
    generated = ROOT / "work/kernel-bpf-jit-hhee/probe-generated/bpf_object_probe_jit.c"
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
        "original_jit_probe_sha256": sha(ROOT / "tests/kernel/bpf_jit_probe.c"),
        "large_program_adds": 600,
        "socket_optmem_max_observed": 20480,
        "prior_large_vector": "1200 ADDs passed normal JIT; hardened 29008-byte translated program exceeded the real socket optmem limit. Preserved in attempt1. Current vector retains >4096-byte JIT and32cycles.",
        "instrumentation": "Unbuffered load/attach/send/receive milestones; adds a two-instruction no-helper execution smoke test before unchanged prior vectors.",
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
    (ROOT / "reports/kernel-bpf-jit-hhee-probe.json").write_text(json.dumps(report, indent=2) + "\n")
    for name, entry in variants.items():
        print(name, entry["binary_sha256"], entry["binary_bytes"])


if __name__ == "__main__":
    main()
