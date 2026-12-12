#!/usr/bin/env python3
"""Extract and verify LYA HI1103 GPIO assignments from the captured DTB."""
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
DTB = ROOT / "work/touch-battery-reference/live.dtb"
EXPECTED = "c955011da0490d7db54d6840820c9d34ae76ee8a0259582fc336d096183d4088"
LINES = (
    ("/hi110x", "hi110x,gpio_power_on", "/amba/gpio@fff01000", 2),
    ("/hi110x", "hi110x,gpio_wlan_power_on", "/amba/gpio@fff0e000", 0),
    ("/hi110x", "hi110x,gpio_bfgx_power_on", "/amba/gpio@fff0e000", 2),
    ("/hisi_bfgx", "hi110x,gpio_bfgx_wakeup_host", "/amba/gpio@fff0e000", 6),
    ("/hisi_wifi", "hi110x,gpio_host_wakeup_wlan", "/amba/gpio@fff01000", 7),
    ("/hisi_wifi", "hi110x,gpio_wlan_wakeup_host", "/amba/gpio@fff00000", 4),
    ("/hi110x", "hi110x,gpio_ssi_clk", "/amba/gpio@fff02000", 1),
    ("/hi110x", "hi110x,gpio_ssi_data", "/amba/gpio@fff02000", 2),
)


def cells(node, prop):
    result = subprocess.check_output(["fdtget", "-t", "x", str(DTB), node, prop], text=True)
    return [int(value, 16) for value in result.split()]


def main():
    if hashlib.sha256(DTB.read_bytes()).hexdigest() != EXPECTED:
        raise SystemExit("Reference DTB hash mismatch")
    entries = []
    for node, prop, provider, pin in LINES:
        value = cells(node, prop)
        phandle = cells(provider, "phandle")
        if value != [phandle[0], pin, 0] or cells(provider, "#gpio-cells") != [2]:
            raise SystemExit(f"Unexpected GPIO mapping for {node}:{prop}")
        entries.append({"node": node, "property": prop, "provider": provider,
                        "line": pin, "flags": value[2]})
    print(json.dumps({"source_sha256": EXPECTED, "mappings": entries}, indent=2))


if __name__ == "__main__":
    main()
