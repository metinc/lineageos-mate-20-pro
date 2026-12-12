#!/usr/bin/env python3
"""Stage a matched MTP-derived profile in fresh unencrypted inodes from EMUI 9."""
import argparse
import base64
import json
from pathlib import Path
import re
import shlex
import subprocess

from prepare_ack_mtp_system import SYSTEM_NAME, VENDOR_NAME
from prepare_ack_gnss_vendor import MTP_VENDOR_SHA, VENDOR_NAME as GNSS_VENDOR
from stage_ack_charging_system import KERNEL_SHA, PROBE_SHA, RAMDISK_SHA, ROOT, adb, root, sha
from verify_ack_ufs_resources_device import build_id


REMOTE_PROBE = '/data/local/tmp/lya-mtp-fscrypt-probe'


def profile_image_names(manifest):
    from prepare_ack_bluetooth_profile import (
        GNSS_VENDOR_SHA, SYSTEM_NAME as BT_SYSTEM, VENDOR_NAME as BT_VENDOR,
    )
    from prepare_ack_nfc_profile import (
        BT_VENDOR_SHA, SYSTEM_NAME as NFC_SYSTEM, VENDOR_NAME as NFC_VENDOR,
    )

    names = manifest['system_name'], manifest['vendor_name']
    if names == (SYSTEM_NAME, VENDOR_NAME):
        return names
    if manifest.get('gnss_base_vendor_sha256') == MTP_VENDOR_SHA:
        if names == (SYSTEM_NAME, GNSS_VENDOR):
            return names
        if names == (BT_SYSTEM, BT_VENDOR) and manifest.get('bluetooth_base_vendor_sha256') == GNSS_VENDOR_SHA:
            return names
        if names == (NFC_SYSTEM, NFC_VENDOR) and manifest.get('nfc_base_vendor_sha256') == BT_VENDOR_SHA:
            return names
    raise ValueError('Unknown MTP-derived image set')


def stage_image(image, digest, check):
    stage = '/data/unencrypted/lya-ack'
    target = f'{stage}/{image.name}'
    verify = f'''
[ "$(sha256sum {REMOTE_PROBE} | cut -d' ' -f1)" = {PROBE_SHA} ]
chmod 0700 {REMOTE_PROBE}
verify() {{
    [ -f "$1" ] && [ ! -L "$1" ] &&
        [ "$(sha256sum "$1" | cut -d' ' -f1)" = {digest} ] &&
        {REMOTE_PROBE} "$1"
}}
'''
    if root(check + f'[ ! -L {target} ]\nif [ -e {target} ]; then echo present; fi\n') != 'present':
        blocks, unit = map(int, root("stat -f -c '%a %S' /data\n").split())
        if blocks * unit < image.stat().st_size + 512 * 1024**2:
            raise RuntimeError('Insufficient phone storage for the MTP system')
        script = check + verify + f'''
umask 077
temp=$(mktemp {stage}/.system-mtp.XXXXXXXX)
trap 'rm -f "$temp"' EXIT
gzip -dc > "$temp"
verify "$temp"
sync
ln "$temp" {target}
sync
'''
        # Stream directly into the fresh inode. A copy from /data/local/tmp
        # would otherwise require space for a second complete system image.
        with subprocess.Popen(['gzip', '-1c', image], stdout=subprocess.PIPE) as compressor:
            try:
                adb('shell', '-T', 'su -c ' + shlex.quote(script), stdin=compressor.stdout, timeout=600)
            finally:
                compressor.stdout.close()
            if compressor.wait(timeout=30):
                raise RuntimeError(f'Compression failed for {image.name}')
    result = root(check + verify + f'verify {target}\n')
    print(f'Staged {target} with SHA-256 {digest}')
    return {'path': target, 'sha256': digest, 'fscrypt_probe': result}


def stage_reference_images(images, probe):
    if sha(probe) != PROBE_SHA:
        raise ValueError('fscrypt policy probe identity mismatch')
    identity = '''set -eu
[ "$(id -u)" = 0 ]
[ "$(getprop ro.build.version.sdk)" = 28 ]
[ "$(getprop sys.boot_completed)" = 1 ]
'''
    boot = root(identity + 'cat /proc/sys/kernel/random/boot_id\n')
    if not re.fullmatch(r'[0-9a-f-]{36}', boot):
        raise RuntimeError('Invalid reference boot ID')
    kernel_id = build_id(base64.b64decode(root('cat /sys/kernel/notes | base64\n')))
    if not kernel_id:
        raise RuntimeError('Missing reference kernel build ID')
    check = identity + f'''
[ "$(cat /proc/sys/kernel/random/boot_id)" = {boot} ]
[ "$(sha256sum /dev/block/sdd40 | cut -d' ' -f1)" = {KERNEL_SHA} ]
[ "$(sha256sum /dev/block/sdd42 | cut -d' ' -f1)" = {RAMDISK_SHA} ]
'''
    root(check)
    adb('push', probe, REMOTE_PROBE, timeout=30)
    records = [stage_image(image, digest, check) for image, digest in images.items()]
    return {'boot_id': boot, 'kernel_build_id': kernel_id, 'images': records}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    args = parser.parse_args()
    out = args.manifest.resolve().parent
    manifest = json.loads(args.manifest.read_text())
    probe = ROOT / 'work/ack-persistent-data-v1/fscrypt-policy-probe'
    images = {}
    system, vendor = profile_image_names(manifest)
    for name, key in ((system, 'system'), (vendor, 'vendor')):
        image, digest = out / name, manifest[key + '_sha256']
        if (manifest[key + '_name'] != name or not re.fullmatch(r'[a-f0-9]{64}', digest)
                or sha(image) != digest or image.stat().st_size != manifest[key + '_bytes']):
            raise ValueError(f'MTP {key} image identity mismatch')
        images[image] = digest
    report = stage_reference_images(images, probe)
    (out / 'stage.json').write_text(json.dumps(report, indent=2) + '\n')


if __name__ == '__main__':
    main()
