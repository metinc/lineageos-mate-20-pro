#!/usr/bin/env python3
"""Check the extracted ICC initialization guard and wakeup publication ordering."""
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
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    build, out = args.build.resolve(), args.output.resolve()
    if not out.is_relative_to(ROOT / "work"):
        parser.error("test outputs must remain in work/")
    commands = json.loads((build / "commands.json").read_text())
    extracted = ""
    sources = {}
    for name, prefix in (("icc_linux.c", "int icc_wake_lock_init("),
                         ("icc_core.c", "bool bsp_icc_ready("),
                         ("icc_core.c", "s32 bsp_icc_init(")):
        row = next(r for r in commands if r["source"].endswith("/" + name))
        source = build / "source" / row["source"]
        if row["exit_code"] or sha(source) != row["patched_sha256"]:
            raise SystemExit("Requires unchanged, successfully compiled ICC sources")
        sources[row["source"]] = sha(source)
        extracted += function(source.read_text(encoding="latin1"), prefix)
    out.mkdir(parents=True, exist_ok=False)
    unit = out / "icc-functions.inc"
    unit.write_bytes(extracted.encode("latin1"))
    test = ROOT / "scripts/tests/ack_icc_startup_test.c"
    compiler = ROOT / "work/kernel-ack-6.18/prebuilts/clang/host/linux-x86/clang-r584948c/bin/clang"
    binary = out / "startup"
    subprocess.run([str(compiler), "-std=gnu11", "-O1", "-g", "-Wall", "-Wextra",
                    "-Werror", "-fsanitize=address,undefined", "-I", str(out),
                    str(test), "-o", str(binary)], check=True)
    results = []
    for case in range(7):
        result = subprocess.run([str(binary), str(case)], capture_output=True,
                                text=True, timeout=10)
        (out / f"case-{case}.log").write_text(result.stdout + result.stderr)
        if result.returncode:
            raise SystemExit(result.stdout + result.stderr)
        results.append(result.stdout.strip())
    report = {
        "status": "icc_wakeup_publication_and_reentry_checks_passed",
        "sources": sources, "extracted_sha256": sha(unit), "test_sha256": sha(test),
        "compiler_sha256": sha(compiler), "binary_sha256": sha(binary),
        "results": results,
        "coverage": ["Wakeup registration failure returns before channel/task/IRQ publication.",
                     "Missing shared DDR leaves startup retryable. Readiness follows successful IRQ enable.",
                     "Registered wakeup source and shared semaphore precede channel startup.",
                     "Retry is rejected without changing live control state after success or any injected failure.",
                     "Channel, debug, shared-task, IRQ-connect and IRQ-enable failures propagate.",
                     "Extracted production C with host stand-ins and ASan/UBSan."],
        "limitations": ["No live kernel, IRQ concurrency, firmware exchange or device boot.",
                        "Legacy partial channel/task/IRQ teardown remains unqualified; wakeup source has boot lifetime."]}
    args.report.write_text(json.dumps(report, indent=2) + "\n")
    print(report["status"])


if __name__ == "__main__":
    main()
