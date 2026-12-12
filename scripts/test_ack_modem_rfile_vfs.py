#!/usr/bin/env python3
"""Test the ARM64-compiled RFILE mount policy and worker reset functions."""
import argparse
import json
from pathlib import Path
import subprocess

from build_ack_modem_rnic_check import ROOT, sha
from test_ack_appvcom_startup import function

BASE = Path("drivers/hisi/modem/drv/rfile")


def checked_source(build, rows, name):
    relative = BASE / name
    row = rows[str(relative)]
    source = build / "source" / relative
    obj = build / "objects" / relative.with_suffix(".o")
    if row["exit_code"] or sha(source) != row["patched_sha256"] or sha(obj) != row["object_sha256"]:
        raise SystemExit(f"Requires the unchanged, successfully compiled {name}")
    return source.read_text(encoding="latin1"), {"source_sha256": sha(source), "arm64_sha256": sha(obj)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    if not out.is_relative_to(ROOT / "work"):
        parser.error("test outputs must remain in work/")
    rows = {row["source"]: row for row in json.loads((args.build / "commands.json").read_text())}
    vfs, vfs_report = checked_source(args.build, rows, "rfile_vfs.c")
    worker, worker_report = checked_source(args.build, rows, "rfile_balong.c")
    out.mkdir(parents=True, exist_ok=False)
    roots = vfs[vfs.index("enum rfile_root_id"):vfs.index("static DEFINE_XARRAY")]
    aliases = vfs[vfs.index("struct rfile_name {"):vfs.index("static bool rfile_regular(")]
    (out / "rfile-roots.inc").write_text(roots + aliases)
    state = worker[worker.index("static DEFINE_MUTEX(rfile_worker_lock)"):
                   worker.index("static void rfile_ResetProc(")]
    callbacks = "".join(function(worker, declaration) for declaration in
                        ("static void rfile_ResetProc(", "s32 bsp_rfile_reset_cb(",
                         "s32 bsp_fs_ok(", "s32 bsp_rfile_init("))
    (out / "rfile-lifecycle.inc").write_text(state + callbacks)
    fixture = ROOT / "scripts/tests/ack_modem_rfile_vfs_test.c"
    binary = out / "test"
    compiler = rows[str(BASE / "rfile_vfs.c")]["argv"][0]
    subprocess.run([compiler, "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    "-Wno-unused-parameter", "-fsanitize=undefined", "-I", str(out), str(fixture),
                    "-o", str(binary)], check=True, timeout=60)
    result = subprocess.run([str(binary)], check=True, text=True, capture_output=True, timeout=30)
    print(json.dumps({
        "result": result.stdout.strip(), "vfs": vfs_report, "worker": worker_report,
        "fixture_sha256": sha(fixture),
    }, indent=2))


if __name__ == "__main__":
    main()
