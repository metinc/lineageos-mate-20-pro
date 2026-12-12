#!/usr/bin/env python3
"""Stage the compact Android 17 radio extension from the guarded EMUI boot."""
import argparse
import base64
import json
from pathlib import Path
import re
import subprocess

from prepare_ack_persistent_data import sha
from prepare_ack_radio_extension import extension_filename
from prepare_ack_radio_system import BASE_SHA
from stage_ack_modem_nv_seeds import DEST, PROBE, PROBE_SHA, REFERENCE, adb, device, reference_guard
from verify_ack_ufs_resources_device import build_id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text())
    name = extension_filename(manifest["files"])
    image = args.manifest.with_name(name)
    size = image.stat().st_size
    digest = sha(image)
    if (manifest["extension_name"] != name or manifest["extension_bytes"] != size
            or manifest["extension_sha256"] != digest or manifest["base_system_sha256"] != BASE_SHA
            or sha(PROBE) != PROBE_SHA):
        raise SystemExit("Invalid radio extension or fscrypt probe inputs")

    source = json.loads(REFERENCE.read_text())
    boot = device("cat /proc/sys/kernel/random/boot_id\n").strip()
    if not re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", boot):
        raise SystemExit("Invalid reference boot UUID")
    notes = base64.b64decode(device("cat /sys/kernel/notes | base64\n"))
    if build_id(notes) != source["kernel_build_id"]:
        raise SystemExit("Wrong EMUI reference build")
    target = f"{DEST}/{name}"
    guard = reference_guard(boot, source) + f"""
[ "$(sha256sum '{DEST}/system.img' | cut -d' ' -f1)" = '{BASE_SHA}' ]
[ ! -e '{target}' ]
[ ! -L '{target}' ]
"""
    device(guard + f"""
set -- $(stat -f -c '%a %S' '{DEST}')
# Compare block counts because stock sh uses 32-bit arithmetic.
[ "$1" -gt "$(({2 * size + 64 * 1024**2} / $2))" ]
""", timeout=90)
    upload = adb("shell", "-T", "mktemp", "-d", "/data/local/tmp/lya-radio.XXXXXX",
                 capture_output=True, text=True, timeout=30).stdout.strip()
    if not re.fullmatch(r"/data/local/tmp/lya-radio\.[a-zA-Z0-9]+", upload):
        raise SystemExit("Unexpected upload directory")

    try:
        adb("push", image, f"{upload}/extension.img", timeout=300)
        adb("push", PROBE, f"{upload}/fscrypt-probe", timeout=30)
        output = device(guard + f"""
probe='{upload}/fscrypt-probe'
upload='{upload}/extension.img'
[ "$(sha256sum "$probe" | cut -d' ' -f1)" = '{PROBE_SHA}' ]
[ "$(sha256sum "$upload" | cut -d' ' -f1)" = '{digest}' ]
chmod 0700 "$probe"
umask 077
tmp=$(mktemp '{DEST}/.radio-extension.XXXXXX')
trap 'rm -f "$tmp"' EXIT
cat "$upload" >| "$tmp"
sync
[ "$(stat -c '%u:%a:%h:%s' "$tmp")" = '0:600:1:{size}' ]
[ "$(sha256sum "$tmp" | cut -d' ' -f1)" = '{digest}' ]
"$probe" "$tmp"
ln "$tmp" '{target}'
rm "$tmp"
sync
[ "$(stat -c '%u:%a:%h:%s' '{target}')" = '0:600:1:{size}' ]
"$probe" '{target}'
""", timeout=180)
        if output.count("FSCRYPT_POLICY_ENODATA") != 2:
            raise SystemExit("Plaintext policy verification failed for the radio extension")
    finally:
        adb("shell", "-T", "rm", "-rf", upload, timeout=30)
    print(f"Verified {target} on reference boot {boot} with fscrypt policy ENODATA")


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.SubprocessError) as error:
        raise SystemExit(str(error)) from error
