#!/usr/bin/env python3
"""Stage the selected Balong and TrustedCore sources for the unified ACK build."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

from ack_unified_battery_overlay import KERNEL, ROOT, digest, restore
from build_ack_modem_rnic_check import ARCHIVE_SHA, CONFIG_SHA, MODEM, MOUNT_HEADER, TEEK_AUTH_FLAG, sha
from build_ack_modem_teek_check import NATIVE_SOURCES, SOURCES, STARTUP_SOURCES
from prepare_ack_tee_kernel import cfc_linker_script

DEVICE = ROOT / "device/huawei/lya/ack"
DT_DIR = Path("arch/arm64/boot/dts/hisilicon")
KCONFIG = """config HUAWEI_LYA_CELLULAR
	bool "Mate 20 Pro native diagnostic cellular"
	depends on ARM64 && OF && COMMON_CLK && HAS_IOMEM
	depends on HUAWEI_LYA_PMIC_POWERKEY && SECURITY_SELINUX && CRYPTO_SHA256
	select HUAWEI_LYA_TC_CFC
	select HUAWEI_LYA_TC_BOOTSTRAP

config HUAWEI_LYA_TC_CFC
	bool

config HUAWEI_LYA_TC_BOOTSTRAP
	bool
"""


def stage_sources(report_path, destination):
    report = json.loads(report_path.read_text())
    patches = {str(path.relative_to(ROOT)): sha(path)
               for path in sorted((ROOT / "patches/ack-modem").glob("*.patch"))}
    if (report["status"] != "selected_modem_objects_compile_passed" or
            report["archive_sha256"] != ARCHIVE_SHA or
            report["reference_config_sha256"] != CONFIG_SHA or report["patches"] != patches):
        raise ValueError("Generate a full modem source probe using the current patches")

    source = report_path.parent / "source"
    mount_paths_sha = sha(MOUNT_HEADER)
    if (report["mount_paths_sha256"] != mount_paths_sha or
            sha(source / "include/linux" / MOUNT_HEADER.name) != mount_paths_sha):
        raise ValueError("Modem source probe must use the current Android mount paths")
    modem = []
    for row in report["objects"]:
        path = Path(row["source"])
        if path.is_relative_to(MODEM):
            selected = (source / path).resolve()
            if not selected.is_relative_to(source / MODEM) or sha(selected) != row["patched_sha256"]:
                raise ValueError(f"Modem source changed after preparation: {path}")
            modem.append(selected.relative_to(source / MODEM).with_suffix(".o"))
    if not modem or len(set(modem)) != len(modem):
        raise ValueError("Expected a unique ordered list of Balong objects")

    flags = report["vendor_cflags"]
    if TEEK_AUTH_FLAG not in flags:
        raise ValueError("The modem source probe must use the authenticated TEEK session layout")
    # Generated flags are passed through both make and the shell.
    if not flags or any(not re.fullmatch(r"-[A-Za-z0-9_./=+,\-]+", flag) for flag in flags):
        raise ValueError("Unexpected syntax in the selected modem compiler flags")
    for flag in flags:
        if flag.startswith("-I") and not Path(flag[2:]).is_relative_to(source):
            raise ValueError(f"Modem includes must come from its pinned source tree: {flag}")

    rules_report = ROOT / "reports/kernel-ack-trustedcore-rules.json"
    rules = json.loads(rules_report.read_text())
    rules_path = ROOT / rules["relocatable_object"]
    if sha(rules_path) != rules["inputs"][rules["relocatable_object"]]:
        raise ValueError("Installed CFC rules do not match the recorded hash")

    trustedcore = source / "drivers/hisi/tzdriver"
    native = DEVICE / "tee"
    for name, target in (("modem", source / MODEM), ("native", native)):
        (destination / name).symlink_to(target, target_is_directory=True)
    staged_trustedcore = destination / "trustedcore"
    shutil.copytree(trustedcore, staged_trustedcore)
    notify_patch = native / "notify-state.patch"
    subprocess.run(["patch", "--batch", "--fuzz=0", "-p1", "-i", str(notify_patch)],
                   cwd=staged_trustedcore, check=True, stdout=subprocess.PIPE)
    shutil.copyfile(rules_path, destination / "lya-trustedcore-rules.o_shipped")
    (destination / "Kconfig").write_text(KCONFIG)

    tc_flags = ["-I" + str(trustedcore / name)
                for name in ("core", "auth", "agent_rpmb/core", "ion", "tlogger", "tui")]
    tc_flags += ["-I" + str(native), "-DCONFIG_CLIENT_AUTH", "-DCONFIG_TEECD_AUTH"]
    tc_objects = [Path("trustedcore") / path.with_suffix(".o") for path in SOURCES]
    tc_objects += [Path("native") / path.with_suffix(".o").name
                   for path in NATIVE_SOURCES + STARTUP_SOURCES]
    makefile = [
        "obj-y := lya_trustedcore.o balong_modem.o lya-trustedcore-rules.o",
        "ccflags-y :=",
    ]
    makefile += [f"ccflags-y += {flag}" for flag in flags]
    makefile += [f"balong_modem-y += modem/{path}" for path in modem]
    makefile += [f"lya_trustedcore-y += {path}\nCFLAGS_{path} += {' '.join(tc_flags)}"
                 for path in tc_objects]
    (destination / "Kbuild").write_text("\n".join(makefile) + "\n")
    return {
        "source_probe": str(report_path.relative_to(ROOT)),
        "source_probe_sha256": sha(report_path),
        "mount_paths_sha256": mount_paths_sha,
        "kbuild_sha256": sha(destination / "Kbuild"),
        "kconfig_sha256": sha(destination / "Kconfig"),
        "rules_sha256": sha(rules_path),
        "balong_sources": len(modem),
        "trustedcore_sources": len(tc_objects),
        "staged_notify_sha256": sha(staged_trustedcore / "core/tz_spi_notify.c"),
        "trustedcore_inputs": {str(path.relative_to(ROOT)): sha(path)
                              for path in (*[trustedcore / part for part in SOURCES],
                                           *sorted(native.glob("*.h")),
                                           *NATIVE_SOURCES, *STARTUP_SOURCES, notify_patch)},
    }


def stage(backup, report_path):
    report_path = report_path.resolve()
    if backup.exists() or not report_path.is_relative_to(ROOT / "work"):
        raise ValueError("Use an unused backup and a modem source probe in work/")
    arch = Path("arch/arm64/kernel")
    linker = arch / "vmlinux.lds.S"
    dt_board = DT_DIR / "kirin980-lya-ufs-native.dts"
    edits = {
        linker: cfc_linker_script((KERNEL / linker).read_text()).encode(),
        dt_board: (KERNEL / dt_board).read_bytes() + b'\n/include/ "kirin980-lya-modem.dtsi"\n',
    }
    parts = sorted((DEVICE / "modem").glob("kirin980-lya-modem*.dtsi"))
    parts.append(DEVICE / "tee/kirin980-lya-cfc.dtsi")
    new_files = {DT_DIR / part.name: part.read_bytes() for part in parts}
    header = DEVICE / "tee/lya-trustedcore-cfc.lds.h"
    new_files[arch / header.name] = header.read_bytes()
    for name in edits.keys() | new_files.keys():
        path = KERNEL / name
        if path.is_symlink() or path.exists() != (name in edits):
            raise ValueError(f"Unexpected cellular staging path: {path}")

    driver = backup / "driver"
    driver.mkdir(mode=0o700, parents=True)
    inputs = stage_sources(report_path, driver)
    manifest = {"files": {}, "inputs": inputs}
    for name, data in (edits | new_files).items():
        before = None
        if name in edits:
            original = (KERNEL / name).read_bytes()
            saved = backup / name
            saved.parent.mkdir(parents=True, exist_ok=True)
            saved.write_bytes(original)
            before = digest(original)
        manifest["files"][str(name)] = {"before": before, "staged": digest(data)}
    (backup / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    for name, data in (edits | new_files).items():
        (KERNEL / name).write_bytes(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("stage", "restore"))
    parser.add_argument("backup", type=Path)
    parser.add_argument("--source-probe", type=Path)
    args = parser.parse_args()
    backup = args.backup.resolve()
    if not backup.is_relative_to(ROOT / "work"):
        parser.error("backup must remain under work/")
    os.umask(0o077)
    if args.action == "stage":
        if args.source_probe is None:
            parser.error("stage requires --source-probe")
        stage(backup, args.source_probe)
    else:
        restore(backup)


if __name__ == "__main__":
    main()
