#!/usr/bin/env python3
"""Check compiled LYA diagnostic outputs and preserve them; never flashes."""
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess

from sync_ack_build import ROOT, WORK, git


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def main():
    pin = json.loads((ROOT / "config/kernel-ack.json").read_text())
    require(git(WORK / "common", "rev-parse", "HEAD") == pin["commit"], "Wrong ACK HEAD")
    require(not git(WORK / "common", "status", "--porcelain"), "ACK source modified")
    baseline = json.loads((ROOT / "reports/kernel-ack-baseline-build.json").read_text())
    require(baseline["kernel_commit"] == pin["commit"] and baseline["exit_code"] == 0,
            "No successful matching baseline")
    out = WORK / "bazel-bin/devices/huawei/lya"
    image = out / "lya_early/Image"
    packed = out / "lya_early/Image.gz"
    raw = image.read_bytes()
    require(gzip.decompress(packed.read_bytes()) == raw, "gzip/Image mismatch")
    require(raw[56:60] == b"ARM\x64", "Invalid arm64 Image header")
    offset, image_size, flags = struct.unpack_from("<3Q", raw, 8)
    require(image_size >= len(raw), "Invalid Image memory requirement")
    require(flags & 7 == 2, "Expected little-endian 4 KiB kernel")
    elf = (out / "lya_early/vmlinux").read_bytes()
    require(elf[:6] == b"\x7fELF\x02\x01" and struct.unpack_from("<H", elf, 18)[0] == 183,
            "Expected AArch64 ELF64 vmlinux")
    start = raw.index(b"IKCFG_ST") + 8
    end = raw.index(b"IKCFG_ED", start)
    embedded = gzip.decompress(raw[start:end])
    actual_config = out / "lya_early_config/out_dir/.config"
    require(embedded == actual_config.read_bytes(), "Embedded config differs from build config")
    device = ROOT / "device/huawei/lya/ack"
    for line in (device / "lya_early_defconfig").read_text().splitlines():
        if line.startswith(("CONFIG_", "# CONFIG_")):
            require(line in embedded.decode().splitlines(), f"Current defconfig differs from image: {line}")
    required = ["CONFIG_CFI=y", "CONFIG_SHADOW_CALL_STACK=y", "CONFIG_ARM64_4K_PAGES=y",
                "CONFIG_NR_CPUS=8", "# CONFIG_MODULES is not set", "# CONFIG_USB_SUPPORT is not set"]
    for line in required:
        require(line in embedded.decode().splitlines(), f"Missing embedded config: {line}")
    dtb = out / "lya_diag_dtb.dtb"
    dt_report = json.loads((ROOT / "reports/kernel-ack-diag-dt.json").read_text())
    require(sha(device / "kirin980-lya-diag.dts") == dt_report["dts_sha256"],
            "DTS differs from the reservation audit")
    checked = 0
    for region in dt_report["reservations"]:
        if not region["included"]:
            continue
        for prop, expected in region["properties"].items():
            actual = subprocess.check_output(["fdtget", "-t", "x", str(dtb),
                                              region["target_node"], prop], text=True).strip()
            require(actual == expected, f"Kleaf DT changed reservation: {region['target_node']}")
        checked += 1
    log = WORK / "early-build.log"
    require("Build completed successfully" in log.read_text(), "No successful early build log")
    payload_limit = 0xf27000 - 2048
    require(packed.stat().st_size <= payload_limit, "Diagnostic gzip exceeds old Huawei payload window")
    artifact_dir = ROOT / "artifacts" / ("kernel-ack-early-" + sha(packed)[:12])
    artifact_dir.mkdir(exist_ok=True)
    files = {"Image": image, "Image.gz": packed, "vmlinux": out / "lya_early/vmlinux",
             "System.map": out / "lya_early/System.map", "lya-diag.dtb": dtb,
             "kernel.config": actual_config}
    outputs = {}
    for name, source in files.items():
        destination = artifact_dir / name
        if destination.exists():
            require(sha(destination) == sha(source), f"Refusing to overwrite different artifact: {destination}")
        else:
            shutil.copyfile(source, destination)
        outputs[name] = {"path": str(destination.relative_to(ROOT)), "bytes": destination.stat().st_size,
                         "sha256": sha(destination)}
    report = {"status": "early_kernel_and_dt_built_host_verified_not_flash_ready",
              "kernel_commit": pin["commit"], "baseline_report": "reports/kernel-ack-baseline-build.json",
              "targets": ["//devices/huawei/lya:lya_early", "//devices/huawei/lya:lya_diag_dtb"],
              "build_log_sha256": sha(log), "device_inputs": {p.name: sha(p) for p in device.iterdir() if p.is_file()},
              "artifacts": outputs, "arm64_header": {"text_offset": offset, "image_size": image_size, "flags": flags},
              "gzip_matches_raw_image": True, "embedded_config_matches_build_config": True,
              "embedded_config_checks": required, "kleaf_dt_reservations_verified": checked,
              "legacy_payload_limit_bytes": payload_limit, "fits_legacy_payload_window": True,
              "flashed": False, "hardware_boot_verified": False,
              "limitations": ["No Huawei boot-image packaging or bootloader handoff validation.",
                              "Early screen console and reset path are not implemented for ACK yet.",
                              "No USB/UFS/display device support or Android userspace boot demonstrated.",
                              "Size fit is not proof of boot compatibility."]}
    (ROOT / "reports/kernel-ack-early-build.json").write_text(json.dumps(report, indent=2) + "\n")
    (artifact_dir / "manifest.json").write_text(json.dumps(report, indent=2) + "\n")
    print("EARLY_KERNEL_HOST_VERIFIED", packed.stat().st_size, "compressed bytes;", checked, "DT reservations")
    print(artifact_dir)


if __name__ == "__main__":
    main()
