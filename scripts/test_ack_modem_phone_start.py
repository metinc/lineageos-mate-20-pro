#!/usr/bin/env python3
"""Fault-inject the actual ARM64-compiled phone modem startup functions."""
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
    commands = args.build / "commands.json"
    rows = json.loads(commands.read_text())
    row = next(item for item in rows if item["source"].endswith("/loadm/loadm_phone.c"))
    path = Path(row["source"])
    source = args.build / "source" / path
    obj = args.build / "objects" / path.with_suffix(".o")
    if row["exit_code"] or sha(source) != row["patched_sha256"] or sha(obj) != row["object_sha256"]:
        raise SystemExit("Requires the unchanged, successfully compiled phone modem loader")
    firmware_row = next(item for item in rows if item["source"].endswith("/loadm/load_image.c"))
    firmware = args.build / "source" / firmware_row["source"]
    if firmware_row["exit_code"] or sha(firmware) != firmware_row["patched_sha256"]:
        raise SystemExit("Requires the unchanged, successfully compiled firmware mount check")
    text = source.read_text(encoding="latin1")
    extracted = "".join(function(text, name) for name in (
        "static bool modem_boot_args_allow(",
        "static bool modem_boot_mode_allowed(",
        "static int modem_sysboot_start(",
        "static int modem_sysboot_thread(",
        "static bool modem_working_tree_ready(",
        "static ssize_t modem_sysboot_start_store(",
    ))
    work_type = text[text.index("struct modem_start_work {"):text.index("static int modem_sysboot_thread(")]
    extracted = work_type + extracted
    extracted = function(firmware.read_text(encoding="latin1"), "int modem_dir_init(") + extracted
    out.mkdir(parents=True, exist_ok=False)
    (out / "modem-phone-start.inc").write_text(extracted, encoding="latin1")
    fixture = ROOT / "scripts/tests/ack_modem_phone_start_test.c"
    binary = out / "test"
    subprocess.run([row["argv"][0], "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    "-Wno-unused-parameter", "-fsanitize=address,undefined", "-I", str(out),
                    str(fixture), "-o", str(binary)], check=True, timeout=60)
    result = subprocess.run([str(binary)], check=True, capture_output=True, text=True, timeout=30)
    print(json.dumps({
        "result": result.stdout.strip(),
        "source_sha256": sha(source),
        "arm64_object_sha256": sha(obj),
        "compile_commands_sha256": sha(commands),
        "test_fixture_sha256": sha(fixture),
        "full_compile_passed_objects": sum(item["exit_code"] == 0 for item in rows),
        "full_compile_failed_objects": sum(item["exit_code"] != 0 for item in rows),
        "device_tested": False,
    }, indent=2))


if __name__ == "__main__":
    main()
