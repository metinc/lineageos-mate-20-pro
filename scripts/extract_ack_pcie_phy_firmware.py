#!/usr/bin/env python3
"""Generate the Kirin 980 PHY firmware C array from the pinned EMUI 12 kernel."""

import argparse
import hashlib
from pathlib import Path
import struct

from prepare_lya_stock import PCIE, PREPARED

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_IMAGE = ROOT / "work/reference/huawei-emui12-142/kernel.raw"
IMAGE_SHA256 = "5882bf506cddf951a45e38bff513dcd71bc23971923948525c4995e028b3de2c"
FIRMWARE_OFFSET = 54292560
FIRMWARE_SIZE = 8560
FIRMWARE_SHA256 = "4f33011baf50feb8b71eb3ba99fbb37695c493d9260a8ab44eff57e50d078e08"


def make_header(image=None):
    if image is None and (PREPARED / PCIE).is_file():
        data = (PREPARED / PCIE).read_bytes()
    else:
        raw = (image or DEFAULT_IMAGE).read_bytes()
        if hashlib.sha256(raw).hexdigest() != IMAGE_SHA256:
            raise ValueError("EMUI 12 kernel hash does not match the pinned image")
        data = raw[FIRMWARE_OFFSET:FIRMWARE_OFFSET + FIRMWARE_SIZE]
    if hashlib.sha256(data).hexdigest() != FIRMWARE_SHA256:
        raise ValueError("PCIe PHY firmware hash mismatch")
    values = struct.unpack(f"<{len(data) // 2}H", data)
    rows = ["\t" + ", ".join(f"0x{x:04x}" for x in values[i:i + 8]) + ","
            for i in range(0, len(values), 8)]
    return ("/* Generated from the pinned EMUI 12 kernel. Do not edit. */\n"
            "#include <linux/types.h>\n"
            "static const u16 lya_pcie_phy_firmware[] = {\n" +
            "\n".join(rows) + "\n};\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--image", type=Path)
    args = parser.parse_args()
    header = make_header(args.image)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(header)
    print(f"Verified {FIRMWARE_SIZE} firmware bytes and wrote {args.output}")


if __name__ == "__main__":
    main()
