#!/usr/bin/env python3
"""Fault-inject the real patched appvcom startup/open C functions on the host."""
import argparse
import json
from pathlib import Path
import subprocess

from build_ack_modem_rnic_check import ROOT, sha


def function(text, prefix):
    start = text.index(prefix)
    brace = text.index("{", start)
    depth = 1
    end = brace + 1
    while depth:
        if text[end] == "{":
            depth += 1
        elif text[end] == "}":
            depth -= 1
        end += 1
    return text[start:end] + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    build = args.build.resolve()
    out = args.output.resolve()
    if not out.is_relative_to(ROOT / "work"):
        parser.error("test outputs must remain in work/")
    commands = json.loads((build / "commands.json").read_text())
    row = next(row for row in commands if row["source"].endswith("/AppVcomDev.c"))
    source = build / "source" / row["source"]
    if sha(source) != row["patched_sha256"] or row["exit_code"] != 0:
        raise SystemExit("Requires an unchanged, successfully compiled appvcom source")
    text = source.read_text(encoding="latin1")
    funcs = "\n".join(function(text, prefix) for prefix in (
        "APP_VCOM_DEV_CTX_STRU* APP_VCOM_GetVcomCtxAddr(",
        "APP_VCOM_DEV_ENTITY_STRU* APP_VCOM_GetAppVcomDevEntity(",
        "VOS_UINT8 APP_VCOM_GetIndexFromMajorDevId(",
    ))
    start = text.index("/* ACK appvcom registration:")
    funcs += text[start:text.index("\nint APP_VCOM_Release(", start)]
    funcs += function(text, "int APP_VCOM_Open(")
    out.mkdir(parents=True, exist_ok=False)
    extracted = out / "appvcom-functions.inc"
    extracted.write_bytes(funcs.encode("latin1"))
    test = ROOT / "scripts/tests/ack_appvcom_startup_test.c"
    compiler = ROOT / "work/kernel-ack-6.18/prebuilts/clang/host/linux-x86/clang-r584948c/bin/clang"
    results = []
    for debug in (0, 1):
        binary = out / f"startup-debug-{debug}"
        cmd = [str(compiler), "-std=gnu11", "-O1", "-g", "-Wall", "-Wextra", "-Werror",
               "-fsanitize=address,undefined", "-fno-omit-frame-pointer",
               f"-DFEATURE_DEBUG_APP_PORT={debug}", "-I", str(out), str(test), "-o", str(binary)]
        compile_result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        (out / f"compile-{debug}.log").write_text(compile_result.stdout + compile_result.stderr)
        if compile_result.returncode:
            raise SystemExit(compile_result.stderr)
        result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
        (out / f"run-{debug}.log").write_text(result.stdout + result.stderr)
        results.append({"debug_ports": debug, "exit_code": result.returncode,
                        "output": result.stdout.strip(), "binary_sha256": sha(binary)})
        if result.returncode:
            raise SystemExit(result.stdout + result.stderr)
    report = {
        "status": "appvcom_startup_fault_injection_passed",
        "patched_source_sha256": sha(source), "test_sha256": sha(test),
        "extracted_functions_sha256": sha(extracted), "compiler_sha256": sha(compiler),
        "results": results,
        "coverage": ["Every fail-able allocation/registration at every enabled port, with fixed and fallback majors.",
                     "Semaphores, mutex, queues and wakeup source initialized before cdev publication.",
                     "Opens rejected before readiness and after failure, including delayed cdev lookup refs.",
                     "Failure cleanup releases all resources; failed startup cannot be retried; success is idempotent.",
                     "ASan/UBSan and default leak detection on the host."],
        "limitations": ["Kernel API and VFS stand-ins; no live kernel concurrency, appvcom traffic or modem boot.",
                        "Successful registration intentionally has boot lifetime; test-only teardown does not provide hot unload.",
                        "Native structure alignment is checked separately by the ACK compiler."],
    }
    args.report.write_text(json.dumps(report, indent=2) + "\n")
    for result in results:
        print(result["output"])


if __name__ == "__main__":
    main()
