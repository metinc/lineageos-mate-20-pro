#!/usr/bin/env python3
"""Stage the matched radio vendor on EMUI without allocating image holes."""
import argparse
import base64
import errno
import json
import os
from pathlib import Path
import re
import shlex
import subprocess

from prepare_ack_persistent_data import sha
from prepare_ack_radio_vendor import VENDOR_NAME, verified_radio_vendor
from stage_ack_modem_nv_seeds import DEST, PROBE, PROBE_SHA, REFERENCE, adb, device, reference_guard
from verify_ack_ufs_resources_device import build_id


BLOCK_SIZE = 4096
BUSYBOX = "/data/adb/magisk/busybox"


def data_ranges(image, size):
    with image.open("rb") as file:
        end = 0
        while end < size:
            try:
                start = os.lseek(file.fileno(), end, os.SEEK_DATA)
            except OSError as error:
                if error.errno == errno.ENXIO:
                    break
                raise
            end = os.lseek(file.fileno(), start, os.SEEK_HOLE)
            if start % BLOCK_SIZE or end % BLOCK_SIZE:
                raise SystemExit("The host vendor extents must be 4 KiB aligned")
            yield start, end - start


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    manifest = args.manifest.resolve()
    vendor = verified_radio_vendor(manifest)
    image = manifest.with_name(VENDOR_NAME)
    size, digest = vendor["vendor_bytes"], vendor["vendor_sha256"]
    ranges = list(data_ranges(image, size))
    if not ranges or sha(PROBE) != PROBE_SHA:
        raise SystemExit("Missing vendor data or incorrect fscrypt probe")
    required = sum(length for _, length in ranges) + 128 * 1024**2

    source = json.loads(REFERENCE.read_text())
    boot = device("cat /proc/sys/kernel/random/boot_id\n").strip()
    if not re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", boot):
        raise SystemExit("Invalid reference boot UUID")
    if build_id(base64.b64decode(device("cat /sys/kernel/notes | base64\n"))) != source["kernel_build_id"]:
        raise SystemExit("Wrong EMUI reference build")
    target = f"{DEST}/{VENDOR_NAME}"
    guard = reference_guard(boot, source) + f"[ ! -e {target} ] && [ ! -L {target} ]\n"
    parent = device(guard + f"""
[ -x {BUSYBOX} ]
set -- $(stat -f -c '%a %S' {DEST})
[ "$(($1 * $2))" -gt {required} ]
umask 077
mktemp -d {DEST}/.radio-vendor.XXXXXX
""").strip()
    if not re.fullmatch(re.escape(DEST) + r"/\.radio-vendor\.[a-zA-Z0-9]+", parent):
        raise SystemExit("Unexpected vendor staging directory")
    partial = parent + "/vendor.img"
    probe = None
    try:
        upload = adb("shell", "-T", "mktemp", "/data/local/tmp/lya-vendor-probe.XXXXXX",
                     capture_output=True, text=True, timeout=30).stdout.strip()
        if not re.fullmatch(r"/data/local/tmp/lya-vendor-probe\.[a-zA-Z0-9]+", upload):
            raise SystemExit("Unexpected fscrypt probe path")
        probe = upload
        adb("push", PROBE, probe, timeout=30)
        device(guard + f"umask 077\n: > {partial}\ntruncate -s {size} {partial}\n")
        for offset, length in ranges:
            command = (f'set -eu; [ "$(id -u)" = 0 ]; '
                       f'[ "$(cat /proc/sys/kernel/random/boot_id)" = {boot} ]; '
                       f'{BUSYBOX} dd of={partial} bs={BLOCK_SIZE} seek={offset // BLOCK_SIZE} conv=notrunc')
            with subprocess.Popen(["dd", f"if={image}", "iflag=skip_bytes,count_bytes",
                                   f"skip={offset}", f"count={length}", "bs=1M", "status=none"],
                                  stdout=subprocess.PIPE) as reader:
                try:
                    adb("shell", "-T", f"su -c {shlex.quote(command)}", stdin=reader.stdout,
                        capture_output=True, timeout=180)
                finally:
                    reader.stdout.close()
                if reader.wait(timeout=20):
                    raise SystemExit("Could not read the sparse vendor extent")
        output = device(guard + f"""
[ "$(sha256sum {probe} | cut -d' ' -f1)" = {PROBE_SHA} ]
chmod 0700 {probe}
sync
[ "$(stat -c '%u:%a:%h:%s' {partial})" = '0:600:1:{size}' ]
[ "$(sha256sum {partial} | cut -d' ' -f1)" = {digest} ]
{probe} {partial}
ln {partial} {target}
rm {partial}
sync
[ "$(stat -c '%u:%a:%h:%s' {target})" = '0:600:1:{size}' ]
{probe} {target}
""", timeout=150)
        if output.count("FSCRYPT_POLICY_ENODATA") != 2:
            raise SystemExit("Plaintext policy verification failed for the radio vendor")
    finally:
        try:
            device(f"set -eu\n[ \"$(cat /proc/sys/kernel/random/boot_id)\" = {boot} ]\n"
                   f"rm -f {partial}\nrmdir {parent}\n", timeout=30)
        finally:
            if probe:
                adb("shell", "-T", "rm", "-f", probe, timeout=30)
    print(f"Verified {target} on EMUI with fscrypt policy ENODATA")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        detail = error.stderr.decode() if isinstance(error.stderr, bytes) else error.stderr
        raise SystemExit(detail.strip() if detail and detail.strip() else str(error)) from error
