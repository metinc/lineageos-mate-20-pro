#!/usr/bin/env python3
"""Verify that an Android 17 process mapped the expected Mesa driver file."""

import argparse
import hashlib
import os
from pathlib import Path
import shlex
import subprocess


REMOTE = r"""set -eu
[ "$(id -u)" = 0 ]
[ "$(getprop ro.build.version.release)" = 17 ]
[ "$(cat /proc/sys/kernel/random/boot_id)" = "$1" ]
[ "$(sha256sum /sys/kernel/notes | cut -d ' ' -f1)" = "$2" ]
pids=$(pidof "$3")
for pid in $pids; do
    driver=/proc/$pid/root$4
    printf 'PROCESS %s\n' "$pid"
    stat -c 'FILE %d %i' "$driver"
    sha256sum "$driver" | cut -d ' ' -f1 | sed 's/^/HASH /'
    awk '$2 ~ /x/ && $0 ~ /\/libgallium_dri\.so( |$)/ { print "MAP", $4, $5 }' \
        /proc/"$pid"/maps
done
"""


def verify_mapping(output, expected_hash):
    processes = 0
    for record in output.split("PROCESS ")[1:]:
        pid, file_line, hash_line, *mappings = record.splitlines()
        _, device, inode = file_line.split()
        device = int(device)
        expected = (os.major(device), os.minor(device), int(inode))
        if hash_line != f"HASH {expected_hash}":
            raise ValueError(f"PID {pid} sees an unexpected driver SHA-256")
        mapped = set()
        for line in mappings:
            _, dev, mapped_inode = line.split()
            major, minor = (int(value, 16) for value in dev.split(":"))
            mapped.add((major, minor, int(mapped_inode)))
        if mapped != {expected}:
            raise ValueError(f"PID {pid} expected mapping {expected}, found {sorted(mapped)}")
        print(f"PID {pid} maps {expected[0]:02x}:{expected[1]:02x}/{expected[2]} {expected_hash}")
        processes += 1
    if not processes:
        raise ValueError("No matching process")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--boot-id", required=True)
    parser.add_argument("--notes-sha256", required=True)
    parser.add_argument("--process", required=True)
    parser.add_argument("--abi", choices=("32", "64"), required=True)
    parser.add_argument("--driver", type=Path, required=True)
    args = parser.parse_args()
    libdir = "lib64" if args.abi == "64" else "lib"
    device_path = f"/vendor/{libdir}/libgallium_dri.so"
    command = shlex.join([
        "/system/bin/nsenter", "-t", "1", "-m", "--", "/system/bin/sh", "-s", "--",
        args.boot_id, args.notes_sha256, args.process, device_path,
    ])
    with args.driver.open("rb") as stream:
        expected_hash = hashlib.file_digest(stream, "sha256").hexdigest()
    result = subprocess.run(
        ["adb", "-s", "LYA-ACK-ANDROID17", "shell", "-T", command],
        input=REMOTE, text=True, capture_output=True, check=True, timeout=15,
    )
    verify_mapping(result.stdout, expected_hash)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise SystemExit(f"Driver mapping verification failed: {exc}") from exc
