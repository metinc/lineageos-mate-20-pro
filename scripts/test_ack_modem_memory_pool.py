#!/usr/bin/env python3
"""Exercise the compiled modem shared allocator with emulated DDR and IPC."""
import argparse
import json
from pathlib import Path
import subprocess

from build_ack_modem_rnic_check import ROOT, sha


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    if not out.is_relative_to(ROOT / "work"):
        parser.error("test outputs must remain in work/")
    rows = json.loads((args.build / "commands.json").read_text())
    row = next(row for row in rows if row["source"].endswith("/mem/mem_balong.c"))
    source = args.build / "source" / row["source"]
    if row["exit_code"] or sha(source) != row["patched_sha256"]:
        raise SystemExit("Requires the unchanged, successfully compiled modem memory provider")
    out.mkdir(parents=True, exist_ok=False)
    body = source.read_text(encoding="latin1").split("#ifndef __BSP_MEM_DEBUG__", 1)[1]
    (out / "memory-provider.inc").write_text("#ifndef __BSP_MEM_DEBUG__" + body)
    fixture = ROOT / "scripts/tests/ack_modem_memory_pool_test.c"
    binary = out / "test"
    subprocess.run([row["argv"][0], "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    "-Wno-unused-parameter", "-fsanitize=undefined", "-I", str(out), str(fixture),
                    "-o", str(binary)], check=True, timeout=60)
    result = subprocess.run([str(binary)], check=True, text=True, capture_output=True, timeout=30)
    print(json.dumps({
        "result": result.stdout.strip(),
        "patched_source_sha256": sha(source),
        "arm64_object_sha256": row["object_sha256"],
        "fixture_sha256": sha(fixture),
    }, indent=2))


if __name__ == "__main__":
    main()
