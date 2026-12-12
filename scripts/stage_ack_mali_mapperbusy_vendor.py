#!/usr/bin/env python3
"""Select the frozen built vendor on a verified reference boot while retaining the tested vendor."""
from lya_local import REFERENCE_SERIAL
import hashlib
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADB = ['adb', '-s', REFERENCE_SERIAL]
OLD = '055274e990fcf6f1f7b0c0cf8163c75e3f908c570a4b3724c335eaee2fe223a1'
SYSTEM = '2d8c1a6b5f585c4826ec46f1fa1065467508fe0a1aaba0233cb1625a59d4e60c'
KERNEL = '8a541816a60aa78303e3351284b20371c2662b997d2be3dd24ddd6e043248689'
RAMDISK = '47f221caf4cab1a2dfbe9fd77a22a5545735fd46a0564631eae9cb1a291fbf25'
HELPER = 'b6209adc9f285104213718b6724f456e3bba1c385036cdb853bdbd1713d4b0ab'

def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()

def root(script, timeout=90):
    p = subprocess.run(ADB + ['shell', '-T', 'su', '-c', 'sh'], input=script,
                       text=True, capture_output=True, timeout=timeout)
    if p.returncode:
        raise RuntimeError((p.returncode, p.stdout, p.stderr))
    return p.stdout.strip()

def main():
    report_path = ROOT / 'reports/ack-mali-mapperbusy-vendor-staged.json'
    assert not report_path.exists(), 'inspect prior staging evidence before retrying'
    report_path_host = ROOT / 'reports/ack-mali-mapperbusy-paired.json'
    check_path = ROOT / 'reports/ack-mali-mapperbusy-combined.json'
    report, check = [json.loads(x.read_text()) for x in (report_path_host, check_path)]
    assert check['combined_init_verified'] and check['sphal_dependency_labels_verified']
    assert check['inputs'][str(report_path_host.relative_to(ROOT))] == sha(report_path_host)
    for item in (report, check):
        for path, digest in item['inputs'].items():
            assert sha(ROOT / path) == digest, path
    image = ROOT / report['image']['path']
    new = report['image']['sha256']
    assert re.fullmatch(r'[0-9a-f]{64}', new) and sha(image) == new
    helper = ROOT / 'work/ack-mesa-host/check-plaintext-file'
    assert sha(helper) == HELPER
    boot = root(f'''set -eu
[ "$(id -u)" = 0 ]
[ "$(getprop ro.serialno)" = {REFERENCE_SERIAL} ]
[ "$(getprop sys.boot_completed)" = 1 ]
[ "$(cat /sys/class/power_supply/Battery/capacity)" -ge 25 ]
[ "$(cat /sys/class/power_supply/Battery/temp)" -le 380 ]
[ "$(sha256sum /dev/block/sdd40 | cut -d ' ' -f 1)" = {KERNEL} ]
[ "$(sha256sum /dev/block/sdd42 | cut -d ' ' -f 1)" = {RAMDISK} ]
[ "$(sha256sum /data/unencrypted/lya-ack/system.img | cut -d ' ' -f 1)" = {SYSTEM} ]
[ "$(sha256sum /data/unencrypted/lya-ack/vendor.img | cut -d ' ' -f 1)" = {OLD} ]
[ ! -L /data/unencrypted/lya-ack/vendor.img ]
[ ! -e /data/unencrypted/lya-ack/vendor-pre-mapperbusy-0552.img ]
[ ! -e /data/unencrypted/lya-ack/vendor-mapperbusy.tmp ]
[ ! -e /data/local/tmp/lya-vendor-mapperbusy-upload.img ]
[ "$(df -Pk /data | tail -1 | awk '{{print $4}}')" -gt 3000000 ]
cat /proc/sys/kernel/random/boot_id
''')
    assert re.fullmatch(r'[0-9a-f-]{36}', boot), boot
    report_path.write_text(json.dumps({'status': 'staging_started', 'boot_id': boot, 'vendor_sha256': new, 'previous_vendor_sha256': OLD}, indent=2) + '\n')
    subprocess.run(ADB + ['push', str(helper), '/data/local/tmp/lya-plaintext-check'], check=True, timeout=60)
    subprocess.run(ADB + ['push', str(image), '/data/local/tmp/lya-vendor-mapperbusy-upload.img'], check=True, timeout=180)
    output = root(f'''set -eu
[ "$(id -u)" = 0 ]
[ "$(cat /proc/sys/kernel/random/boot_id)" = {boot} ]
[ "$(sha256sum /data/local/tmp/lya-plaintext-check | cut -d ' ' -f 1)" = {HELPER} ]
chmod 0755 /data/local/tmp/lya-plaintext-check
[ "$(sha256sum /data/local/tmp/lya-vendor-mapperbusy-upload.img | cut -d ' ' -f 1)" = {new} ]
[ "$(sha256sum /data/unencrypted/lya-ack/vendor.img | cut -d ' ' -f 1)" = {OLD} ]
new=/data/unencrypted/lya-ack/vendor-mapperbusy.tmp
old=/data/unencrypted/lya-ack/vendor-pre-mapperbusy-0552.img
active=/data/unencrypted/lya-ack/vendor.img
[ ! -e "$new" ] && [ ! -e "$old" ]
umask 077
cat /data/local/tmp/lya-vendor-mapperbusy-upload.img > "$new"
sync
[ "$(sha256sum "$new" | cut -d ' ' -f 1)" = {new} ]
/data/local/tmp/lya-plaintext-check "$new"
ln "$active" "$old"
[ "$(sha256sum "$old" | cut -d ' ' -f 1)" = {OLD} ]
mv -f "$new" "$active"
sync
[ "$(sha256sum "$active" | cut -d ' ' -f 1)" = {new} ]
/data/local/tmp/lya-plaintext-check "$active"
[ "$(sha256sum "$old" | cut -d ' ' -f 1)" = {OLD} ]
rm /data/local/tmp/lya-vendor-mapperbusy-upload.img
echo MALI_MAPPERBUSY_VENDOR_PLAINTEXT_SELECTED
''', timeout=180)
    assert output == 'MALI_MAPPERBUSY_VENDOR_PLAINTEXT_SELECTED', output
    report_path.write_text(json.dumps({'status': 'mapperbusy_vendor_selected_plaintext_on_reference_not_booted',
        'boot_id': boot, 'vendor_sha256': new, 'previous_vendor_sha256': OLD,
        'previous_vendor': '/data/unencrypted/lya-ack/vendor-pre-mapperbusy-0552.img', 'fscrypt_policy': 'ENODATA',
        'source_report_sha256': sha(report_path_host), 'image_check_report_sha256': sha(check_path)}, indent=2) + '\n')
    print(output)

if __name__ == '__main__':
    main()
