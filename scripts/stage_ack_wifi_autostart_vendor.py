#!/usr/bin/env python3
"""Select the checked WLAN vendor image on reference Android, retaining rollback."""
from lya_local import REFERENCE_SERIAL
import hashlib
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
ADB = ['adb', '-s', REFERENCE_SERIAL]
IMAGE = ROOT / 'work/android/out/gapps/target/product/lya_ack/vendor.img'
NEW = 'f2f63b379da6fb427533f138682c542db41e59a92ab80aec2fae2c5d56d11b77'
OLD = 'c808c3f99f9ff6c2272bebbfa3ce7025c654112fe1a28f439ed1f2be205c3287'
SYSTEM = '29b7df04fc46d9fb04665eda0dc32ed27bf55bc1992393267927e1bd3f3845f2'
KERNEL = '8a541816a60aa78303e3351284b20371c2662b997d2be3dd24ddd6e043248689'
RAMDISK = '47f221caf4cab1a2dfbe9fd77a22a5545735fd46a0564631eae9cb1a291fbf25'
HELPER = 'b6209adc9f285104213718b6724f456e3bba1c385036cdb853bdbd1713d4b0ab'


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def root(script, timeout=90):
    p = subprocess.run(ADB + ['shell', '-T', 'su', '-c', 'sh'], input=script,
                       text=True, capture_output=True, timeout=timeout)
    if p.returncode:
        raise RuntimeError((p.returncode, p.stdout, p.stderr))
    return p.stdout.strip()


def main():
    handoff = json.loads((ROOT / 'work/lya-wifi-private-build/handoff/manifest.json').read_text())
    check = json.loads((ROOT / 'reports/hi1103-vendorimage-check.json').read_text())
    assert sha(IMAGE) == NEW == handoff['vendor_sha256'] == check['image_sha256']
    assert handoff['system_sha256'] == SYSTEM and check['services_checked']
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
[ ! -e /data/unencrypted/lya-ack/vendor-pre-aspm-c808.img ]
[ ! -e /data/unencrypted/lya-ack/vendor-aspm.tmp ]
[ ! -e /data/local/tmp/lya-vendor-aspm-upload.img ]
[ "$(df -Pk /data | tail -1 | awk '{{print $4}}')" -gt 3000000 ]
cat /proc/sys/kernel/random/boot_id
''')
    assert re.fullmatch(r'[0-9a-f-]{36}', boot), boot
    subprocess.run(ADB + ['push', str(helper), '/data/local/tmp/lya-plaintext-check'], check=True, timeout=60)
    subprocess.run(ADB + ['push', str(IMAGE), '/data/local/tmp/lya-vendor-aspm-upload.img'], check=True, timeout=180)
    result = root(f'''set -eu
[ "$(id -u)" = 0 ]
[ "$(cat /proc/sys/kernel/random/boot_id)" = {boot} ]
[ "$(sha256sum /data/local/tmp/lya-plaintext-check | cut -d ' ' -f 1)" = {HELPER} ]
chmod 0755 /data/local/tmp/lya-plaintext-check
[ "$(sha256sum /data/local/tmp/lya-vendor-aspm-upload.img | cut -d ' ' -f 1)" = {NEW} ]
[ "$(sha256sum /data/unencrypted/lya-ack/vendor.img | cut -d ' ' -f 1)" = {OLD} ]
new=/data/unencrypted/lya-ack/vendor-aspm.tmp
old=/data/unencrypted/lya-ack/vendor-pre-aspm-c808.img
active=/data/unencrypted/lya-ack/vendor.img
[ ! -e "$new" ] && [ ! -e "$old" ]
umask 077
cat /data/local/tmp/lya-vendor-aspm-upload.img > "$new"
sync
[ "$(sha256sum "$new" | cut -d ' ' -f 1)" = {NEW} ]
/data/local/tmp/lya-plaintext-check "$new"
mv "$active" "$old"
if ! mv "$new" "$active"; then mv "$old" "$active"; exit 1; fi
sync
[ "$(sha256sum "$active" | cut -d ' ' -f 1)" = {NEW} ]
/data/local/tmp/lya-plaintext-check "$active"
[ "$(sha256sum "$old" | cut -d ' ' -f 1)" = {OLD} ]
rm /data/local/tmp/lya-vendor-aspm-upload.img
echo WIFI_VENDOR_SELECTED
''', timeout=180)
    assert result == 'WIFI_VENDOR_SELECTED', result
    report = {'status': 'wifi_vendor_plaintext_selected_not_booted', 'boot_id': boot,
              'vendor_sha256': NEW, 'previous_vendor_sha256': OLD, 'system_sha256': SYSTEM,
              'previous_vendor': '/data/unencrypted/lya-ack/vendor-pre-aspm-c808.img',
              'fscrypt_policy': 'ENODATA'}
    (ROOT / 'work/lya-wifi-private-build/vendor-aspm-staged.json').write_text(json.dumps(report, indent=2) + '\n')
    print(result)


if __name__ == '__main__':
    main()
