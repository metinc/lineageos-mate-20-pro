#!/usr/bin/env python3
"""Exercise the maintained reset-mailbox transaction against mock MMIO."""
import argparse
import json
from pathlib import Path
import subprocess

from build_ack_modem_rnic_check import ROOT, sha


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    if not out.is_relative_to(ROOT / "work"):
        parser.error("test outputs must remain in work/")
    rows = json.loads((args.build / "commands.json").read_text())
    compiler = rows[0]["argv"][0]
    source = ROOT / "device/huawei/lya/ack/usb/lya-modem-mailbox-owner.inc"
    end = "static struct platform_device *lya_modem_mailbox_owner("
    core, _ = source.read_text().split(end, 1)
    out.mkdir(parents=True, exist_ok=False)
    (out / "mailbox-core.inc").write_text(core)
    fixture = ROOT / "scripts/tests/ack_modem_reset_mailbox_test.c"
    binary = out / "test"
    subprocess.run([compiler, "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    "-fsanitize=undefined", "-I", str(out), str(fixture),
                    "-o", str(binary)], check=True, timeout=60)
    result = subprocess.run([str(binary)], check=True, text=True, capture_output=True, timeout=30)
    print(json.dumps({
        "result": result.stdout.strip(),
        "source_sha256": sha(source),
        "fixture_sha256": sha(fixture),
    }, indent=2))


if __name__ == "__main__":
    main()
