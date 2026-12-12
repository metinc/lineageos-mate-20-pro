#!/usr/bin/env python3
"""Extract PCIe host properties from the pinned LYA reference tree."""
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
DTB = ROOT / "work/touch-battery-reference/live.dtb"
NODE = "/kirin_pcie_rc@0xf4000000"
SHA256 = "c955011da0490d7db54d6840820c9d34ae76ee8a0259582fc336d096183d4088"
OUT = ROOT / "reports/hi1103-pcie-reference.json"
STRINGS = ("compatible", "reg-names", "interrupt-names", "device_type", "status")
CELLS = ("reg", "interrupts", "ranges", "interrupt-map-mask", "interrupt-map",
         "bus-range", "io_driver", "eye_param_nums", "eye_param_details", "reset-gpio",
         "num-viewport", "iatu_base_offset", "pll_source", "ioref_clk_source", "eco")


def get(key, kind):
    return subprocess.check_output(["fdtget", "-t", kind, str(DTB), NODE, key], text=True).split()


def main():
    if hashlib.sha256(DTB.read_bytes()).hexdigest() != SHA256:
        raise SystemExit("Captured device tree hash mismatch")
    strings = {key: get(key, "s") for key in STRINGS}
    cells = {key: [int(value, 16) for value in get(key, "x")] for key in CELLS}
    if strings["compatible"] != ["hisilicon,kirin-pcie"] or cells["eye_param_nums"] != [7]:
        raise SystemExit("Unexpected PCIe reference identity or eye parameters")
    if len(cells["eye_param_details"]) != 3 * cells["eye_param_nums"][0]:
        raise SystemExit("Unexpected PCIe eye parameter length")
    report = {"source_sha256": SHA256, "node": NODE, "strings": strings, "cells": cells,
              "scope": "Reference properties only; not proof of ACK MSI, DMA or resource ownership."}
    OUT.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
