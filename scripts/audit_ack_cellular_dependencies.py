#!/usr/bin/env python3
"""Summarize captured RIL and pinned source dependencies without publishing binaries."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
PREFIX = Path("drivers/hisi/modem")
REFERENCE = ROOT / "work/reference/huawei-lya-harmony4"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    capture = json.loads(args.capture.read_text())
    old = ROOT / "work/kernel/source"
    new = REFERENCE / "modem-reference/Code_Opensource/kernel"
    prior = json.loads((ROOT / "work/kernel-module-review/modem-source-audit.json").read_text())
    comparison = {}
    for value in prior["object_sources"].values():
        path = Path(value["path"])
        comparison[str(path)] = {
            "emui9_sha256": sha(old / path),
            "harmony4_sha256": sha(new / path) if (new / path).is_file() else None,
        }
    selected = ["drv/loadm/load_image.c", "drv/icc/icc_core.c",
                "drv/ipc/ipc_balong.c", "include/drv/acore/mdrv_module_init_soc_modem.h",
                "tafnew/acore/appvcom/src/AppVcomDev.c",
                "tafnew/acore/rnic/driver/rnic_dev_main.c"]
    pinned = {}
    for name in selected:
        path = PREFIX / name
        pinned[str(path)] = {
            "emui9_sha256": sha(old / path),
            "harmony4_sha256": sha(new / path),
        }
    module = ROOT / "artifacts/kernel-modem-phy-20261108/modules/balong_modem.ko"
    imports = sorted({line.split()[-1] for line in subprocess.check_output(
        ["nm", "-u", str(module)], text=True).splitlines()})
    system_map = ROOT / "work/lya-wifi-private-build/System.map"
    symbols = {line.split()[-1] for line in system_map.read_text().splitlines()}
    missing = sorted(set(imports) - symbols)
    report = {key: capture[key] for key in (
        "status", "root_uid", "boot_id", "kernel_release", "kernel_build_id",
        "sim_states", "data_registration", "baseband", "ril_device_fds", "radio_hal",
        "modem_fstab", "modem_init", "ril_init", "limitations")}
    report["private_capture"] = str(args.capture)
    report["private_capture_sha256"] = sha(args.capture)
    report["libraries"] = {
        key: {field: value[field] for field in ("sha256", "bytes", "needed", "device_paths")}
        for key, value in capture["libraries"].items()}
    report["sources"] = {
        "harmony4_archive_sha256": json.loads((REFERENCE / "download-manifest.json").read_text())["sha256"],
        "method": "Compare the prior 346-object EMUI9 Kirin980 selection; not a Harmony4 build selection or compile test.",
        "selected_old_objects": len(comparison),
        "newer_missing_old_paths": [key for key, value in comparison.items() if value["harmony4_sha256"] is None],
        "identical_sources": sum(value["emui9_sha256"] == value["harmony4_sha256"] for value in comparison.values()),
        "pinned_transport_sources": pinned,
        "phy_load_decision": "Both public load_image.c versions omit the installed firmware's standalone DSP load. Preserve patch 0025's verified PHY-before-modem sequence when porting; newer source alone does not resolve it.",
    }
    report["kernel_abi"] = {
        "emui9_module_sha256": sha(module), "ack_system_map_sha256": sha(system_map),
        "undefined_symbol_count": len(imports), "symbols_absent_from_ack": missing,
        "limitation": "Symbol name presence does not establish exports, CRC, type/layout or runtime ABI compatibility. This is not permission to load a 4.9 module into ACK.",
    }
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(f"Compared {len(comparison)} selected sources; {len(missing)} reference module imports absent from ACK")


if __name__ == "__main__":
    main()
