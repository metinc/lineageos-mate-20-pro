#!/usr/bin/env python3
"""Run the real LPM map implementation with host allocation/RCU/lock stubs."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    source = args.source / "kernel/bpf/lpm_trie.c"
    header = (args.source / "include/uapi/linux/bpf.h").read_text()
    text = source.read_text()
    uapi = "typedef uint32_t __u32; typedef uint8_t __u8;\n"
    for pattern in [r"enum bpf_map_type\s*\{.*?\};", r"struct bpf_lpm_trie_key\s*\{.*?\};"]:
        uapi += re.search(pattern, header, re.S)[0] + "\n"
    for name in ["BPF_ANY", "BPF_EXIST", "BPF_NOEXIST", "BPF_F_NO_PREALLOC", "BPF_F_RDONLY", "BPF_F_WRONLY"]:
        uapi += re.search(r"^#define\s+" + name + r"\s+[^\n]+", header, re.M)[0] + "\n"
    tests = Path(__file__).resolve().parent / "tests"
    rows = []
    flags = ["-std=gnu11", "-O1", "-g", "-Wall", "-Wextra", "-Werror",
             "-Wno-unused-function", "-fno-strict-aliasing", "-fsanitize=address,undefined",
             "-fno-omit-frame-pointer"]
    with tempfile.TemporaryDirectory(prefix="lya-bpf-lpm-") as tmp:
        base = Path(tmp)
        (base / "lpm_uapi.h").write_text(uapi)
        (base / "lpm_under_test.c").write_text(re.sub(r"^#include[^\n]*\n", "", text, flags=re.M))
        for mode, extra in [("generic", []), ("efficient_unaligned_64bit", ["-DCONFIG_64BIT=1", "-DCONFIG_HAVE_EFFICIENT_UNALIGNED_ACCESS=1"])]:
            binary = base / mode
            cmd = ["cc", *flags, *extra, "-I" + str(base), "-I" + str(tests),
                   str(tests / "lpm_host.c"), "-o", str(binary)]
            subprocess.run(cmd, check=True)
            result = subprocess.run([str(binary)], text=True, capture_output=True)
            print(mode, result.stdout, end="", flush=True)
            if result.returncode: print(result.stderr, flush=True)
            result.check_returncode()
            rows.append({"mode": mode, "exit_code": result.returncode, "output": result.stdout.strip()})
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    args.report.write_text(json.dumps({
        "status": "passed", "runs": rows, "compiler_flags": flags,
        "asan_options": os.environ.get("ASAN_OPTIONS", ""),
        "implementation_sha256": sha(source),
        "harness_sha256": {p.name: sha(p) for p in [Path(__file__), tests / "lpm_host.c", tests / "lpm_host_shim.h"]},
        "scope": "Actual map implementation and registration; host stubs for allocation, memlock, locks, queued RCU callbacks. Sequential model comparison, not a kernel concurrency or syscall test.",
        "target_runtime_tested": False, "flash_ready": False,
    }, indent=2) + "\n")


if __name__ == "__main__":
    main()
