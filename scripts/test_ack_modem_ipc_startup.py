#!/usr/bin/env python3
"""Exercise modem registration and reset synchronization with fault-injected providers."""
import argparse
import json
from pathlib import Path
import subprocess

from build_ack_modem_rnic_check import ROOT, sha
from test_ack_appvcom_startup import function


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    if not out.is_relative_to(ROOT / "work"):
        parser.error("test outputs must remain in work/")
    rows = json.loads((args.build / "commands.json").read_text())
    selected = (
        ("/drv/ipc/ipc_balong.c", "int hi_ipc_init("),
        ("/drv/sysboot/sysboot_balong.c", "static int modem_prerequisites_init("),
        ("/drv/sysctrl/sysctrl.c", "void __iomem *bsp_sysctrl_word_byindex("),
        ("/drv/reset/reset_balong.c", "int __init reset_of_node_init("),
        ("/drv/reset/reset_balong.c", "static int reset_connect_ipc("),
        ("/drv/sync/sync_balong.c", "static u8 __iomem *sync_slot("),
        ("/drv/sync/sync_balong.c", "static bool sync_expired("),
        ("/drv/sync/sync_balong.c", "s32 mdrv_sync_lock("),
        ("/drv/sync/sync_balong.c", "s32 mdrv_sync_unlock("),
        ("/drv/sync/sync_balong.c", "s32 mdrv_sync_wait("),
        ("/drv/sync/sync_balong.c", "static int sync_set_state("),
        ("/drv/sync/sync_balong.c", "s32 mdrv_sync_give("),
        ("/drv/sync/sync_balong.c", "int bsp_sync_reset("),
    )
    extracted = "static struct platform_device *balong_ipc_device;\n"
    sources = {}
    for suffix, declaration in selected:
        row = next(row for row in rows if row["source"].endswith(suffix))
        src = args.build / "source" / row["source"]
        if row["exit_code"] or sha(src) != row["patched_sha256"]:
            raise SystemExit(f"Expected successfully compiled and unchanged {src}")
        sources[row["source"]] = sha(src)
        source = src.read_text(encoding="latin1")
        if declaration == "static u8 __iomem *sync_slot(":
            for constant in ("SYNC_STATE_OFFSET", "SYNC_POLL_MS"):
                extracted += next(line for line in source.splitlines(keepends=True)
                                  if line.startswith(f"#define {constant} "))
        extracted += function(source, declaration)
    out.mkdir(parents=True, exist_ok=False)
    (out / "ipc-startup.inc").write_text(extracted)
    binary = out / "ipc-startup"
    fixture = ROOT / "scripts/tests/ack_modem_ipc_startup_test.c"
    subprocess.run([rows[0]["argv"][0], "-std=c11", "-Wall", "-Wextra", "-Werror",
                    "-fsanitize=undefined", "-I", str(out), str(fixture),
                    "-o", str(binary)], check=True, timeout=60)
    result = subprocess.run([str(binary)], check=True, text=True, capture_output=True, timeout=30)
    print(json.dumps({
        "result": result.stdout.strip(),
        "sources": sources,
        "fixture_sha256": sha(fixture),
        "test_binary_sha256": sha(binary),
    }, indent=2))


if __name__ == "__main__":
    main()
