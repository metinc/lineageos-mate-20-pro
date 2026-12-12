#!/usr/bin/env python3
"""Stage one private device snapshot into a fresh diagnostic ramfs overlay."""
import os
from pathlib import Path
import stat
import struct

from capture_ack_wifi_nv_reference import ITEMS

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "work/wifi-nv-reference/reference-nv-records.bin"
TARGET = ROOT / "work/wifi-private-ramfs"
RELATIVE = Path("lib/firmware/huawei/lya/hi1103-nve.bin")


def main():
    if TARGET.exists():
        raise SystemExit(f"Refusing to overwrite {TARGET}")
    info = SOURCE.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
        raise SystemExit("Snapshot must be a private regular file")
    data = SOURCE.read_bytes()
    if len(data) != len(ITEMS) * 128:
        raise SystemExit("Unexpected snapshot length")
    for i, (number, name, size) in enumerate(ITEMS):
        status, operation, actual, raw_name, actual_size = struct.unpack_from("<iII8sI", data, i * 128)
        if (status, operation, actual, raw_name.split(b"\0", 1)[0], actual_size) != (
            0, 1, number, name.encode(), size
        ):
            raise SystemExit(f"Snapshot metadata mismatch for record {number}")
    TARGET.mkdir(mode=0o700, parents=True)
    output = TARGET / RELATIVE
    output.parent.mkdir(parents=True, mode=0o700)
    fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(data)
    print(f"Staged {len(ITEMS)} private NVE records at {output}")


if __name__ == "__main__":
    main()
