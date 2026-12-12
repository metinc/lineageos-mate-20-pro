#!/usr/bin/env python3
"""Stage EMUI 12's read-only super and separate userdata from rooted EMUI 9."""
import argparse
import base64
import json
from pathlib import Path
import re
import shlex
import subprocess

from prepare_ack_persistent_data import sha
from stage_ack_modem_nv_seeds import DEST, PROBE, PROBE_SHA, REFERENCE, adb, device, reference_guard
from verify_ack_ufs_resources_device import build_id

SUPER_SIZE = 7876902912
SUPER_SHA = "07e99b82805c57a68ba545e56dd2c0bcb968282328311c195bf1b92a6117feb4"
DATA_SIZE = 4 * 1024**3
TARGET = DEST + "/emui12-142"
PENDING = DEST + "/.emui12-142.pending"
RESERVE = 512 * 1024**2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("super_image", type=Path)
    parser.add_argument("userdata_image", type=Path, help="fresh 4 GiB ext4 seed")
    args = parser.parse_args()

    if args.super_image.stat().st_size != SUPER_SIZE or args.userdata_image.stat().st_size != DATA_SIZE:
        raise ValueError("Unexpected image size")
    source = json.loads(REFERENCE.read_text())
    boot = device("cat /proc/sys/kernel/random/boot_id\n").strip()
    if not re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", boot):
        raise ValueError("Invalid reference boot UUID")
    notes = base64.b64decode(device("cat /sys/kernel/notes | base64\n"))
    if build_id(notes) != source["kernel_build_id"]:
        raise ValueError("Wrong EMUI 9 reference build")
    guard = reference_guard(boot, source)
    destination_guard = f"""
[ ! -e '{TARGET}' ]
[ ! -L '{TARGET}' ]
"""
    blocks, block_size = map(int, device(
        guard + destination_guard + f"stat -f -c '%a %S' '{DEST}'\n").split())
    # EMUI 9's shell arithmetic wraps above the signed 32-bit range.
    free = blocks * block_size
    required = SUPER_SIZE + DATA_SIZE + RESERVE
    if free < required:
        raise ValueError(f"EMUI 9 userdata has {free} bytes free, need at least {required}")

    if sha(args.super_image) != SUPER_SHA or sha(PROBE) != PROBE_SHA:
        raise ValueError("EMUI 12 super image or fscrypt probe hash mismatch")
    label = subprocess.check_output(["blkid", "-p", "-s", "LABEL", "-o", "value", args.userdata_image],
                                    text=True, timeout=30).strip()
    if label != "lya-emui12":
        raise ValueError("Expected a dedicated lya-emui12 data filesystem")
    subprocess.run(["e2fsck", "-fn", args.userdata_image], check=True, timeout=90)
    data_sha = sha(args.userdata_image)
    device(guard + destination_guard + f"mkdir -m 0700 '{PENDING}'\n")

    try:
        probe = PENDING + "/fscrypt-policy-probe"
        upload = adb("shell", "-T", "mktemp", "/data/local/tmp/lya-emui12-probe.XXXXXX",
                     capture_output=True, text=True, timeout=30).stdout.strip()
        if not re.fullmatch(r"/data/local/tmp/lya-emui12-probe\.[a-zA-Z0-9]+", upload):
            raise ValueError("Unexpected temporary probe path")
        try:
            adb("push", PROBE, upload, timeout=30, capture_output=True)
            device(guard + f"""
umask 077
cat '{upload}' > '{probe}'
[ "$(sha256sum '{probe}' | cut -d' ' -f1)" = {PROBE_SHA} ]
chmod 0700 '{probe}'
""")
        finally:
            adb("shell", "-T", "rm", "-f", upload, timeout=30)

        for path, name, size, digest, mode in (
            (args.super_image, "super.img", SUPER_SIZE, SUPER_SHA, "400"),
            (args.userdata_image, "userdata.img", DATA_SIZE, data_sha, "600"),
        ):
            remote = f"{PENDING}/{name}"
            # Use a root shell command argument to leave standard input for the image.
            script = guard + f"umask 077\nexec gzip -dc > '{remote}'"
            command = "su -c " + shlex.quote(script)
            print(f"Streaming {name} to a fresh inode", flush=True)
            with subprocess.Popen(["gzip", "-1", "-c", "--", path], stdout=subprocess.PIPE) as packed:
                with packed.stdout as stream:
                    adb("shell", "-T", command, stdin=stream, timeout=900)
                if packed.wait():
                    raise ValueError(f"Compression failed for {name}")
            output = device(guard + f"""
sync
[ "$(stat -c '%u:%a:%h:%s' '{remote}')" = '0:600:1:{size}' ]
[ "$(sha256sum '{remote}' | cut -d' ' -f1)" = '{digest}' ]
chmod {mode} '{remote}'
'{probe}' '{remote}'
""", timeout=240)
            if output.strip() != "FSCRYPT_POLICY_ENODATA":
                raise ValueError(f"Plaintext policy verification failed for {name}")
            print(f"Verified {name} on EMUI 9", flush=True)

        device(guard + destination_guard + f"""
rm '{probe}'
mv '{PENDING}' '{TARGET}'
[ ! -e '{TARGET}/.emui12-142.pending' ]
sync
""")
    except BaseException as error:
        try:
            device(f"""set -eu
[ "$(id -u)" = 0 ]
[ "$(cat /proc/sys/kernel/random/boot_id)" = {boot} ]
rm -rf '{PENDING}'
""", timeout=90)
        except (OSError, subprocess.SubprocessError) as cleanup_error:
            error.add_note(f"Could not remove {PENDING}: {cleanup_error}")
        raise
    print(json.dumps({"reference_boot_id": boot, "directory": TARGET, "super_sha256": SUPER_SHA,
                      "userdata_seed_sha256": data_sha}, indent=2))


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.stderr or str(error)) from error
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        raise SystemExit(str(error)) from error
