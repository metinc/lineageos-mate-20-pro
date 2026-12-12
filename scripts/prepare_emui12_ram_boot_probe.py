#!/usr/bin/env python3
"""Create a temporary Fastboot boot image for the archived EMUI 12 kernel."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import stat
import struct
import subprocess

from prepare_ack_usb_initramfs import CLANG, archive

ROOT = Path(__file__).resolve().parents[1]
PAGE = 2048
KERNEL_SHA = "cd09aca2c90340daf2b45dc0085479c6b9186fea5ff6451bcbb3b699fdaeab54"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock_kernel", type=Path)
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args()
    output = args.output_dir.resolve()
    if not output.is_relative_to(ROOT / "work"):
        parser.error("output must be inside work/")

    stock = args.stock_kernel.read_bytes()
    if hashlib.sha256(stock).hexdigest() != KERNEL_SHA:
        raise SystemExit("Unexpected EMUI 12 kernel partition digest")
    kernel_size, _, ramdisk_size, _, second_size, _, _, page, version, _ = struct.unpack_from(
        "<10I", stock, 8)
    if stock[:8] != b"ANDROID!" or (ramdisk_size, second_size, page, version) != (0, 0, PAGE, 1):
        raise SystemExit("Unexpected stock boot image layout")
    kernel = stock[PAGE:PAGE + kernel_size]
    kernel_raw = gzip.decompress(kernel)
    if kernel_raw[56:60] != b"ARM\x64":
        raise SystemExit("Unexpected kernel payload")

    output.mkdir(mode=0o700, exist_ok=False)
    binary = output / "init"
    subprocess.run([CLANG / "bin/clang", "--target=aarch64-linux-gnu", "-fuse-ld=lld",
                    "-static", "-nostdlib", "-fno-stack-protector", "-fno-builtin",
                    "-Wall", "-Wextra", "-Werror", "-Os", "-Wl,-e,_start",
                    ROOT / "scripts/emui12_ram_boot_probe.c", "-o", binary], check=True)
    entries = [(name, stat.S_IFDIR | 0o755, b"", 0, 0) for name in ("dev", "proc", "sys")]
    entries += [("init", stat.S_IFREG | 0o755, binary.read_bytes(), 0, 0),
                ("dev/console", stat.S_IFCHR | 0o600, b"", 5, 1),
                ("dev/kmsg", stat.S_IFCHR | 0o600, b"", 1, 11)]
    ramdisk = gzip.compress(archive(entries), mtime=0)
    header = bytearray(stock[:PAGE])
    struct.pack_into("<II", header, 16, len(ramdisk), 0x11000000)
    cmdline = header[64:576].split(b"\0", 1)[0] + b" rdinit=/init panic=10 ignore_loglevel"
    header[64:576] = cmdline.ljust(512, b"\0")
    parts = (kernel, ramdisk, b"", b"")
    image_id = hashlib.sha1(b"".join(part + struct.pack("<I", len(part)) for part in parts)).digest()
    header[576:608] = image_id.ljust(32, b"\0")
    image = bytes(header) + b"".join(part + bytes(-len(part) % PAGE) for part in parts)
    (output / "boot.img").write_bytes(image)
    manifest = {"purpose": "temporary Fastboot boot only", "image_bytes": len(image),
                "stock_kernel_sha256": KERNEL_SHA, "image_sha256": hashlib.sha256(image).hexdigest()}
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(output / "boot.img")


if __name__ == "__main__":
    main()
