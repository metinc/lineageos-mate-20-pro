#!/usr/bin/env python3
"""Stage the matched charging system as a fresh unencrypted inode from EMUI9.

Preserve system-before-charging-v1.img for rollback. Never touch userdata.img,
Huawei system/vendor, recovery or calibration. Does not flash a kernel.
"""
from lya_local import REFERENCE_SERIAL
import base64
import hashlib
import json
from pathlib import Path
import re
import subprocess

from verify_ack_ufs_resources_device import build_id

ROOT = Path(__file__).resolve().parents[1]
SERIAL = REFERENCE_SERIAL
OUT = ROOT/'work/ack-charging-system-v1'
KERNEL_SHA = '8a541816a60aa78303e3351284b20371c2662b997d2be3dd24ddd6e043248689'
RAMDISK_SHA = '47f221caf4cab1a2dfbe9fd77a22a5545735fd46a0564631eae9cb1a291fbf25'
PROBE_SHA = 'fd2ff072ec81974634e5e74057267c5858fd1678178c7f330e0d3413e9a91f66'


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def adb(*args, **kwargs):
    return subprocess.run(['adb', '-s', SERIAL, *map(str, args)], check=True, **kwargs)


def root(script, timeout=60):
    try:
        return adb('shell', '-T', 'su', '-c', 'sh', input=script, capture_output=True,
                   text=True, timeout=timeout).stdout.strip()
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(exc.stdout+exc.stderr) from exc


def main():
    manifest = json.loads((OUT/'manifest.json').read_text())
    image = OUT/'system.img'
    assert sha(image) == manifest['system_sha256']
    assert sha(OUT/'charging-handoff.cpio') == manifest['handoff_sha256']
    probe = ROOT/'work/ack-persistent-data-v1/fscrypt-policy-probe'
    assert sha(probe) == PROBE_SHA
    boot = root('set -e\n[ "$(id -u)" = 0 ]\n[ "$(getprop ro.serialno)" = '+SERIAL+
                ' ]\n[ "$(getprop ro.build.version.sdk)" = 28 ]\n[ "$(getprop sys.boot_completed)" = 1 ]\ncat /proc/sys/kernel/random/boot_id\n')
    assert re.fullmatch(r'[0-9a-f-]{36}', boot)
    notes = base64.b64decode(root('cat /sys/kernel/notes | base64\n'))
    kernel_id = build_id(notes)
    check = f'''set -eu
[ "$(id -u)" = 0 ]
[ "$(cat /proc/sys/kernel/random/boot_id)" = {boot} ]
[ "$(getprop ro.build.version.sdk)" = 28 ]
[ "$(getprop sys.boot_completed)" = 1 ]
[ "$(cat /sys/class/power_supply/Battery/capacity)" -ge 25 ]
[ "$(cat /sys/class/power_supply/Battery/temp)" -le 380 ]
[ "$(sha256sum /dev/block/sdd40 | cut -d' ' -f1)" = {KERNEL_SHA} ]
[ "$(sha256sum /dev/block/sdd42 | cut -d' ' -f1)" = {RAMDISK_SHA} ]
'''
    root(check)
    uploaded = root('if [ -e /data/local/tmp/lya-charging-system.upload ]; then sha256sum /data/local/tmp/lya-charging-system.upload; fi\n')
    if uploaded:
        assert uploaded.split()[0] == manifest['system_sha256'], 'Preserve unexpected upload'
    available, unit = map(int, root("stat -f -c '%a %S' /data\n").split())
    assert available*unit > image.stat().st_size*(1 if uploaded else 2)+1024**3
    adb('push', probe, '/data/local/tmp/lya-charging-fscrypt-probe', timeout=30)
    if not uploaded:
        adb('push', image, '/data/local/tmp/lya-charging-system.upload', timeout=300)
    script = check+f'''
stage=/data/unencrypted/lya-ack/system-charging-v1.img
live=/data/unencrypted/lya-ack/system.img
backup=/data/unencrypted/lya-ack/system-before-charging-v1.img
upload=/data/local/tmp/lya-charging-system.upload
probe=/data/local/tmp/lya-charging-fscrypt-probe
image_digest() {{ sha256sum "$1" | cut -d' ' -f1; }}
[ "$(image_digest "$probe")" = {PROBE_SHA} ]
[ "$(image_digest "$upload")" = {manifest['system_sha256']} ]
chmod 0700 "$probe"
umask 077
[ ! -L "$live" ] && [ ! -L "$backup" ]
if [ -e "$live" ] && [ "$(image_digest "$live")" = {manifest['system_sha256']} ]; then
 [ "$(image_digest "$backup")" = {manifest['system_base_sha256']} ]
else
 if [ -e "$live" ]; then
  [ "$(image_digest "$live")" = {manifest['system_base_sha256']} ]
  [ ! -e "$backup" ]
  "$probe" "$live"
 else
  [ "$(image_digest "$backup")" = {manifest['system_base_sha256']} ]
 fi
 if [ ! -e "$stage" ]; then
  (set -C; cat "$upload" > "$stage")
 fi
 [ ! -L "$stage" ]
 [ "$(image_digest "$stage")" = {manifest['system_sha256']} ]
 "$probe" "$stage"
 sync
 if [ -e "$live" ]; then mv "$live" "$backup"; fi
 mv "$stage" "$live"
fi
sync
[ "$(image_digest "$backup")" = {manifest['system_base_sha256']} ]
[ "$(image_digest "$live")" = {manifest['system_sha256']} ]
"$probe" "$live"
"$probe" "$backup"
[ "$(sha256sum /dev/block/sdd40 | cut -d' ' -f1)" = {KERNEL_SHA} ]
[ "$(sha256sum /dev/block/sdd42 | cut -d' ' -f1)" = {RAMDISK_SHA} ]
rm "$upload"
echo CHARGING_SYSTEM_STAGED_AND_ROLLBACK_PRESERVED
'''
    (OUT/'stage.sh').write_text(script)
    result = root(script, timeout=240)
    assert result.endswith('CHARGING_SYSTEM_STAGED_AND_ROLLBACK_PRESERVED'), result
    (OUT/'stage.log').write_text(result+'\n')
    report = {'status': 'matched_usb_500_system_staged_reference_kernel_unchanged',
              'reference_boot_id': boot, 'reference_kernel_build_id': kernel_id,
              'root_verified': True, 'system_sha256': manifest['system_sha256'],
              'backup_system_sha256': manifest['system_base_sha256'],
              'fresh_unencrypted_inode_verified': True, 'backup_preserved': True,
              'kernel_ramdisk_full_hashes_verified': True, 'userdata_image_modified': False,
              'handoff_boot_tested': False,
              'inputs': {str(p.relative_to(ROOT)): sha(p) for p in
                         (Path(__file__).resolve(), OUT/'manifest.json', OUT/'stage.sh', OUT/'stage.log')}}
    (ROOT/'reports/ack-charging-system-stage.json').write_text(json.dumps(report, indent=2)+'\n')
    print(result)


if __name__ == '__main__':
    main()
