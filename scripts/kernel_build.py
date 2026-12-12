#!/usr/bin/env python3
"""Run a diagnostic baseline build with signatures, CFI and RANDSTRUCT enabled.

No packaging, installation, module signing, phone access, or host package changes.
An output image is not an assertion of compatibility with stock vendor modules.
Kconfig may remove unavailable runtime options; all such losses are reported.
"""
import argparse
import datetime
import gzip
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

from kernel_prepare import ROOT, BASE, SOURCE_REV, TOOLCHAIN_REV, USB_FILE, USB_PATCHED


def config(text):
    values = {}
    for line in text.splitlines():
        if line.startswith("CONFIG_") and "=" in line:
            key, value = line.split("=", 1)
            values[key] = value
        else:
            match = re.fullmatch(r"# (CONFIG_\w+) is not set", line)
            if match:
                values[match[1]] = "n"
    return values


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, default=8)
    parser.add_argument("--configure-only", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.jobs <= 32:
        parser.error("--jobs must be between 1 and 32")
    source = BASE / "source"
    toolchain = BASE / "toolchains/aarch64-linux-android-4.9"
    for path, expected in [(source, SOURCE_REV), (toolchain, TOOLCHAIN_REV)]:
        actual = subprocess.check_output(["git", "-C", str(path), "rev-parse", "HEAD"], text=True).strip()
        if actual != expected:
            raise SystemExit(f"Unexpected revision in {path}: {actual}")
    changed = subprocess.check_output(["git", "-C", str(source), "diff", "HEAD", "--name-only"], text=True).splitlines()
    if set(changed) != {USB_FILE} or sha(source / USB_FILE) != USB_PATCHED:
        raise SystemExit("Source must contain exactly the reviewed USB change; run kernel_prepare.py first")
    captured = ROOT / "evidence/device-20261107T144108Z/kernel-config.gz"
    if sha(captured) != "9c315e9752ed7452a03ba1ec2cff6007b8b5962126e03e0d981cc9d70ab07fba":
        raise SystemExit("Captured runtime configuration checksum changed")
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    run_dir = BASE / "runs" / stamp
    out = run_dir / "out"
    out.mkdir(parents=True)
    raw = gzip.decompress(captured.read_bytes())
    (run_dir / "runtime.config").write_bytes(raw)
    (out / ".config").write_bytes(raw)
    prefix = str(toolchain / "bin/aarch64-linux-android-")
    command = ["make", "-C", str(source), f"O={out}", "ARCH=arm64", f"CROSS_COMPILE={prefix}"]
    report = {"source_revision": SOURCE_REV, "toolchain_revision": TOOLCHAIN_REV,
              "usb_source_sha256": USB_PATCHED, "runtime_config_sha256": sha(captured),
              "run_directory": str(run_dir), "phone_ready": False, "steps": []}

    def step(name, argv):
        with (run_dir / f"{name}.log").open("w") as log:
            log.write(json.dumps(argv) + "\n")
            log.flush()
            code = subprocess.run(argv, stdout=log, stderr=subprocess.STDOUT).returncode
        report["steps"].append({"name": name, "command": argv, "exit_code": code})
        return code

    code = step("configure", command + ["olddefconfig"])
    if not code:
        before, after = config(raw.decode()), config((out / ".config").read_text())
        delta = {key: {"runtime": before.get(key), "normalized": after.get(key)}
                 for key in sorted(before.keys() | after.keys()) if before.get(key) != after.get(key)}
        (run_dir / "config-normalization.json").write_text(json.dumps(delta, indent=2) + "\n")
        report["normalization_differences"] = len(delta)
        report["runtime_configuration_equivalent"] = not delta
        report["enabled_runtime_symbols_removed"] = [key for key, value in delta.items()
                                                     if value["runtime"] in ("y", "m") and value["normalized"] is None]
        protected = ["CONFIG_MODULE_SIG", "CONFIG_MODULE_SIG_FORCE", "CONFIG_MODULE_SIG_ALL",
                     "CONFIG_MODVERSIONS", "CONFIG_HUAWEI_CFI", "CONFIG_GCC_PLUGIN_RANDSTRUCT",
                     "CONFIG_GCC_PLUGIN_RANDSTRUCT_PERFORMANCE", "CONFIG_GCC_PLUGIN_RANDSTRUCT_OPERATIONS",
                     "CONFIG_GCC_PLUGIN_STRUCTLEAK", "CONFIG_SECURITY_SELINUX", "CONFIG_HISI_HHEE",
                     "CONFIG_HISI_HHEE_TOKEN", "CONFIG_DM_VERITY", "CONFIG_DM_VERITY_AVB"]
        report["protected_options_preserved"] = all(after.get(key) == before.get(key) for key in protected)
        if not report["protected_options_preserved"]:
            report["error"] = "Normalization removed a protected option; build not started"
            code = 2
        elif not args.configure_only:
            code = step("build", command + [f"-j{args.jobs}", "Image.gz", "modules"])
    report["exit_code"] = code
    report["image_exists"] = (out / "arch/arm64/boot/Image.gz").is_file()
    report["module_symvers_exists"] = (out / "Module.symvers").is_file()
    report["stock_module_abi_validated"] = False
    (run_dir / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
