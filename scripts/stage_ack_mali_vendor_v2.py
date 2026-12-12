#!/usr/bin/env python3
"""Stage the verified V2 vendor image on a verified reference Android boot.

Creates a fresh, unencrypted inode and preserves the selected V1 image. Does
not flash or reboot. The paired kernel preflight separately checks both images.
"""
from lya_local import REFERENCE_SERIAL
import hashlib
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERIAL = REFERENCE_SERIAL
ADB = ['adb', '-s', SERIAL]
VENDOR_SHA = '58b9c23ba0b19ff68c8a7c10555cc731182af9f43ec94fd4a9622e9ee3986055'
OLD_SHA = 'b86801c729e3fe6b2cbca38ca9aa2a67fb2da91eb896f2447b99707724cde526'
SYS_SHA = '39c5b205a2d1c22162f5a8f975ec5200a85ed7df883962a0010dcc52cfeef658'
KERNEL_SHA = '8a541816a60aa78303e3351284b20371c2662b997d2be3dd24ddd6e043248689'
RAMDISK_SHA = '47f221caf4cab1a2dfbe9fd77a22a5545735fd46a0564631eae9cb1a291fbf25'
HELPER_SHA = 'b6209adc9f285104213718b6724f456e3bba1c385036cdb853bdbd1713d4b0ab'


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def root(script, timeout=60):
    result = subprocess.run(ADB + ['shell', '-T', 'su', '-c', 'sh'], input=script,
                            text=True, capture_output=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError((result.returncode, result.stdout, result.stderr))
    return result.stdout.strip()


def main():
    report_path = ROOT / 'reports/ack-mali-vendor-v2-staged.json'
    assert not report_path.exists(), 'Inspect existing staging evidence before retrying'
    report = json.loads((ROOT / 'reports/ack-mali-vendor-v2-verified.json').read_text())
    check = json.loads((ROOT / 'reports/ack-mali-images-v2-final-check.json').read_text())
    assert report['image']['sha256'] == VENDOR_SHA and report['image']['bytes'] == 268435456
    assert check['combined_init_verified'] and check['sphal_dependency_labels_verified']
    for item in (report, check):
        for path, digest in item['inputs'].items():
            assert sha(ROOT / path) == digest, path
    image = ROOT / report['image']['path']
    helper = ROOT / 'work/ack-mesa-host/check-plaintext-file'
    assert sha(image) == VENDOR_SHA and sha(helper) == HELPER_SHA
    preflight = f'''set -eu
[ "$(id -u)" = 0 ]
[ "$(getprop ro.serialno)" = {SERIAL} ]
[ "$(getprop sys.boot_completed)" = 1 ]
[ "$(cat /sys/class/power_supply/Battery/capacity)" -ge 25 ]
[ "$(cat /sys/class/power_supply/Battery/temp)" -le 380 ]
[ "$(sha256sum /dev/block/sdd40 | cut -d ' ' -f 1)" = {KERNEL_SHA} ]
[ "$(sha256sum /dev/block/sdd42 | cut -d ' ' -f 1)" = {RAMDISK_SHA} ]
[ "$(sha256sum /data/unencrypted/lya-ack/system.img | cut -d ' ' -f 1)" = {SYS_SHA} ]
[ "$(sha256sum /data/unencrypted/lya-ack/vendor.img | cut -d ' ' -f 1)" = {OLD_SHA} ]
[ ! -L /data/unencrypted/lya-ack/vendor.img ]
[ ! -e /data/unencrypted/lya-ack/vendor-pre-v2-b868.img ]
[ ! -e /data/unencrypted/lya-ack/vendor-v2-58b9.tmp ]
[ ! -e /data/local/tmp/lya-vendor-v2-upload.img ]
[ "$(df -Pk /data | tail -1 | awk '{{print $4}}')" -gt 600000 ]
cat /proc/sys/kernel/random/boot_id
'''
    boot = root(preflight)
    assert re.fullmatch(r'[0-9a-f-]{36}', boot), boot
    subprocess.run(ADB + ['push', str(helper), '/data/local/tmp/lya-plaintext-check'], check=True, timeout=60)
    subprocess.run(ADB + ['push', str(image), '/data/local/tmp/lya-vendor-v2-upload.img'], check=True, timeout=180)
    stage = f'''set -eu
[ "$(id -u)" = 0 ]
[ "$(cat /proc/sys/kernel/random/boot_id)" = {boot} ]
[ "$(sha256sum /data/local/tmp/lya-plaintext-check | cut -d ' ' -f 1)" = {HELPER_SHA} ]
chmod 0755 /data/local/tmp/lya-plaintext-check
[ "$(sha256sum /data/local/tmp/lya-vendor-v2-upload.img | cut -d ' ' -f 1)" = {VENDOR_SHA} ]
[ "$(sha256sum /data/unencrypted/lya-ack/vendor.img | cut -d ' ' -f 1)" = {OLD_SHA} ]
new=/data/unencrypted/lya-ack/vendor-v2-58b9.tmp
old=/data/unencrypted/lya-ack/vendor-pre-v2-b868.img
active=/data/unencrypted/lya-ack/vendor.img
[ ! -e "$new" ] && [ ! -e "$old" ]
umask 077
cat /data/local/tmp/lya-vendor-v2-upload.img > "$new"
sync
[ "$(sha256sum "$new" | cut -d ' ' -f 1)" = {VENDOR_SHA} ]
/data/local/tmp/lya-plaintext-check "$new"
mv "$active" "$old"
if ! mv "$new" "$active"; then mv "$old" "$active"; exit 1; fi
sync
[ "$(sha256sum "$active" | cut -d ' ' -f 1)" = {VENDOR_SHA} ]
/data/local/tmp/lya-plaintext-check "$active"
[ "$(sha256sum "$old" | cut -d ' ' -f 1)" = {OLD_SHA} ]
rm /data/local/tmp/lya-vendor-v2-upload.img
echo MALI_VENDOR_V2_PLAINTEXT_SELECTED
'''
    result = root(stage, timeout=180)
    assert result == 'MALI_VENDOR_V2_PLAINTEXT_SELECTED', result
    evidence = {'status': 'v2_vendor_selected_plaintext_on_reference_not_booted',
                'serial': SERIAL, 'boot_id': boot, 'vendor_sha256': VENDOR_SHA,
                'previous_vendor_sha256': OLD_SHA,
                'previous_vendor': '/data/unencrypted/lya-ack/vendor-pre-v2-b868.img',
                'fscrypt_policy': 'ENODATA', 'reference_kernel_sha256': KERNEL_SHA,
                'ramdisk_sha256': RAMDISK_SHA, 'system_sha256': SYS_SHA,
                'source_report_sha256': sha(ROOT / 'reports/ack-mali-vendor-v2-verified.json'),
                'image_check_report_sha256': sha(ROOT / 'reports/ack-mali-images-v2-final-check.json')}
    report_path.write_text(json.dumps(evidence, indent=2) + '\n')
    print(result)


if __name__ == '__main__':
    main()
