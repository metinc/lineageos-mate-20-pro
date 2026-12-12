#!/usr/bin/env python3
"""Validate and stage the installed LYA HISP200 firmware for the ACK port."""
import argparse
import hashlib
import json
from pathlib import Path
import struct

ROOT = Path(__file__).resolve().parents[1]
IMAGE_SIZE = 0xE00000
TABLE_OFFSET = 0x3000
TABLE_SIZE = 0x1000
INSTALLED_SHA = "596ae1c9dc09abc532fc52eb8187fa7d9a62b8021f0baabc59f614d313a048b3"
FIRMWARE_NAME = "isp_firmware.bin"
# The installed driver copies 6 MiB of initialized data into the 8 MiB mapping.
SEGMENTS = {
    "text": {"image_offset": 0, "device_address": 0xC0200000,
             "file_bytes": 0x600000, "memory_bytes": 0x600000},
    "data": {"image_offset": 0x600000, "device_address": 0xC0800000,
             "file_bytes": 0x600000, "memory_bytes": 0x800000},
    "bootware": {"image_offset": 0, "device_address": 0xFFFF0000,
                 "file_bytes": 0xF000, "memory_bytes": 0xF000},
}
COMMON_RESOURCES = {
    "ISP_MEM_TEXT": (6, 0xC0200000, 0x600000, 0x205),
    "ISP_MEM_DATA": (6, 0xC0800000, 0x800000, 0x7),
    "ISP_MEM_RDR": (5, 0xC1800000, 0x40000, 0x7),
}


def read_image(path):
    with path.open("rb") as stream:
        image = stream.read(IMAGE_SIZE + 1)
    if len(image) != IMAGE_SIZE:
        raise ValueError(f"{path} must contain the complete {IMAGE_SIZE:#x}-byte partition")
    return image


def parse_vrings(entry):
    fields = struct.unpack_from("<6IBB2s", entry)
    kind, device, notify, features, guest_features, config_len, status, count, reserved = fields
    if ((kind, device, notify, features, guest_features, config_len, status, count, reserved)
            != (3, 7, 0, 1, 0, 0, 0, 2, b"\0\0")):
        raise ValueError("Unexpected HISP200 virtio RPMsg resource")
    rings = []
    for index, expected_da in enumerate((0xC2060000, 0xC2063000)):
        da, align, size, notify_id, pa = struct.unpack_from("<5I", entry, 28 + index * 20)
        if (da, align, size, notify_id, pa) != (expected_da, 0x1000, 256, index + 1, 0):
            raise ValueError(f"Unexpected HISP200 vring {index} geometry")
        rings.append({"device_address": da, "alignment": align, "descriptors": size,
                      "notify_id": notify_id})
    return rings


def describe(image, *, installed):
    if len(image) != IMAGE_SIZE:
        raise ValueError("Invalid ISP partition size")
    table = image[TABLE_OFFSET:TABLE_OFFSET + TABLE_SIZE]
    version, count, reserved_a, reserved_b = struct.unpack_from("<4I", table)
    expected_count = 8 if installed else 6
    if (version, count, reserved_a, reserved_b) != (1, expected_count, 0, 0):
        raise ValueError("Unexpected HISP200 resource table header")

    # The version and vdev layouts are independent of the Huawei memory resource IDs.
    sizes = (60, 68) + (56,) * (count - 2)
    offsets = struct.unpack_from(f"<{count}I", table, 16)
    previous_end = 16 + count * 4
    entries = []
    for offset, size in zip(offsets, sizes, strict=True):
        if offset % 4 or offset < previous_end or offset + size > TABLE_SIZE:
            raise ValueError("Misaligned, overlapping or truncated HISP200 resource")
        entries.append(table[offset:offset + size])
        previous_end = offset + size

    kind, magic, module, revision = struct.unpack_from("<II8s8s", entries[0])
    if (kind, magic, module.rstrip(b"\0"), revision.rstrip(b"\0")) != (4, 0xABCDEF, b"isp", b"v200"):
        raise ValueError("Unexpected HISP200 firmware version")
    rings = parse_vrings(entries[1])

    expected = dict(COMMON_RESOURCES)
    expected["ISP_SHARED_MEM"] = (9 if installed else 8, 0xC2000000, 0x1000, 3)
    if installed:
        expected["ISP_MEM_BOOTWARE"] = (7, 0xFFFF0000, 0xF000, 0x205)
        expected["ISP_MDH_MEM"] = (7, 0xC1400000, 0x100000, 7)
    resources = {}
    for entry in entries[2:]:
        kind, da, pa, size, flags, reserved, raw_name = struct.unpack("<6I32s", entry)
        name = raw_name.split(b"\0", 1)[0].decode("ascii")
        if reserved or name in resources or expected.get(name) != (kind, da, size, flags):
            raise ValueError(f"Unexpected HISP200 memory resource {name!r}")
        resources[name] = {"type": kind, "device_address": da, "reference_physical_address": pa,
                           "bytes": size, "flags": flags}
    if expected.keys() != resources.keys():
        raise ValueError("Missing HISP200 memory resource")

    return {"sha256": hashlib.sha256(image).hexdigest(), "bytes": len(image),
            "firmware_version": "v200", "resource_table_offset": TABLE_OFFSET,
            "resource_table_bytes": TABLE_SIZE, "resource_table_sha256": hashlib.sha256(table).hexdigest(),
            "vrings": rings, "memory_resources": resources}


def prepare(image_path, out, newer_path=None):
    image = read_image(image_path)
    report = {"installed": describe(image, installed=True), "load_segments": SEGMENTS}
    if report["installed"]["sha256"] != INSTALLED_SHA:
        raise ValueError("The image differs from the live, read-only LYA ISP firmware readback")
    if newer_path:
        report["emui12_reference"] = describe(read_image(newer_path), installed=False)
    out.mkdir(parents=True, mode=0o700)
    with (out / FIRMWARE_NAME).open("xb") as stream:
        stream.write(image)
    if hashlib.sha256((out / FIRMWARE_NAME).read_bytes()).hexdigest() != INSTALLED_SHA:
        raise ValueError("ISP firmware staging readback failed")
    (out / "manifest.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("installed_image", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--emui12-reference", type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    if not out.is_relative_to(ROOT / "work"):
        parser.error("output must be a fresh directory under work/")
    prepare(args.installed_image, out, args.emui12_reference)
    print(out / "manifest.json")


if __name__ == "__main__":
    main()
