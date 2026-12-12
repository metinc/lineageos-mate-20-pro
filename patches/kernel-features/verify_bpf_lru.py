#!/usr/bin/env python3
"""Exercise actual LRU/map/list sources with host allocator, CPU and RCU stubs."""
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
    tests = Path(__file__).resolve().parent / "tests"
    sources = {
        "lru_list_under_test.c": "kernel/bpf/bpf_lru_list.c",
        "lru_list_under_test.h": "kernel/bpf/bpf_lru_list.h",
        "lru_map_under_test.c": "kernel/bpf/hashtab_lru.c",
        "kernel_list.h": "include/linux/list.h",
        "kernel_list_nulls.h": "include/linux/list_nulls.h",
        "kernel_rculist_nulls.h": "include/linux/rculist_nulls.h",
    }
    header = (args.source / "include/uapi/linux/bpf.h").read_text()
    uapi = re.search(r"enum bpf_map_type\s*\{.*?\};", header, re.S)[0] + "\n"
    for name in ["BPF_ANY", "BPF_EXIST", "BPF_NOEXIST", "BPF_F_NO_PREALLOC", "BPF_F_RDONLY", "BPF_F_WRONLY"]:
        uapi += re.search(r"^#define\s+" + name + r"\s+[^\n]+", header, re.M)[0] + "\n"
    uapi += "union bpf_attr { struct {u32 map_type,key_size,value_size,max_entries,map_flags;}; };\n"
    flags = ["-std=gnu11", "-O1", "-g", "-Wall", "-Wextra", "-Werror",
             "-Wno-unused-function", "-Wno-unused-parameter", "-Wno-sign-compare",
             "-fno-strict-aliasing", "-fsanitize=address,undefined", "-pthread",
             "-fno-omit-frame-pointer"]
    with tempfile.TemporaryDirectory(prefix="lya-lru-") as tmp:
        base = Path(tmp)
        (base / "lru_uapi.h").write_text(uapi)
        for output, name in sources.items():
            text = (args.source / name).read_text()
            (base / output).write_text(re.sub(r"^#include[^\n]*\n", "", text, flags=re.M))
        cmd = ["cc", *flags, "-I" + str(base), "-I" + str(tests),
               str(tests / "lru_host.c"), "-o", str(base / "test")]
        subprocess.run(cmd, check=True)
        result = subprocess.run([str(base / "test")], text=True, capture_output=True, timeout=90)
        print(result.stdout, end="")
        if result.returncode:
            print(result.stderr)
        result.check_returncode()
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    args.report.write_text(json.dumps({
        "status": "host_lru_checks_passed", "output": result.stdout,
        "source_sha256": {name: sha(args.source / name) for name in sources.values()},
        "test_sha256": {p.name: sha(p) for p in [tests / "lru_host.c", tests / "lru_host_shim.h", Path(__file__)]},
        "compiler_flags": flags, "asan_options": os.environ.get("ASAN_OPTIONS", ""),
        "limitations": ["Allocator, CPU, hash and RCU operations are host stubs.",
                        "pthread bucket/list lock stress does not prove Linux RCU memory-order correctness.",
                        "LRU eviction is approximate and inherits pinned stable Linux semantics.",
                        "No phone or Android loader operations."],
    }, indent=2) + "\n")


if __name__ == "__main__":
    main()
