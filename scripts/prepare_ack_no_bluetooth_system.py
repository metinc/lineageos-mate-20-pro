#!/usr/bin/env python3
"""Apply the product's unsupported-Bluetooth feature policy to a test image."""
import hashlib
import json
from pathlib import Path
import subprocess

from check_image import Ext4, debug_quote

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'work/ack-setup-audiofx-system-v1/system.img'
BASE_SHA = '8383edaa2ac72b46d00b8beaf45b89b6cacfdc05edf9dcf7740605d8ffbd07f1'
OUT = ROOT / 'work/ack-setup-no-bluetooth-v2'
OVERRIDE = ROOT / 'device/huawei/lya_ack/permissions/lya-unavailable-features.xml'
OVERRIDE_TARGET = '/system/etc/permissions/lya-unavailable-features.xml'
TARGETS = ('/system/etc/permissions/android.hardware.bluetooth.xml',
           '/system/etc/permissions/android.hardware.bluetooth_le.xml')


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    if OUT.exists() or sha(BASE) != BASE_SHA:
        raise SystemExit('Output already exists or base image hash is unexpected')
    OUT.mkdir(mode=0o700, parents=True)
    original = Ext4(BASE, OUT)
    removed = {p: hashlib.sha256(original.read(p)).hexdigest() for p in TARGETS}
    label = OUT / 'label'
    original.command('ea_get -f ' + debug_quote(str(label)) + ' ' +
                     debug_quote(TARGETS[0]) + ' security.selinux')
    image = OUT / 'system.img'
    subprocess.run(['cp', '--reflink=auto', '--sparse=always', str(BASE), str(image)], check=True)
    batch = OUT / 'debugfs-commands'
    commands = ['rm ' + debug_quote(p) for p in TARGETS]
    commands += ['write ' + debug_quote(str(OVERRIDE)) + ' ' + debug_quote(OVERRIDE_TARGET),
                 'set_inode_field ' + debug_quote(OVERRIDE_TARGET) + ' mode 0100644',
                 'set_inode_field ' + debug_quote(OVERRIDE_TARGET) + ' uid 0',
                 'set_inode_field ' + debug_quote(OVERRIDE_TARGET) + ' gid 0',
                 'ea_set -f ' + debug_quote(str(label)) + ' ' +
                 debug_quote(OVERRIDE_TARGET) + ' security.selinux']
    batch.write_text('\n'.join(commands) + '\n')
    with (OUT / 'debugfs.log').open('w') as log:
        subprocess.run(['debugfs', '-w', '-f', str(batch), str(image)],
                       stdout=log, stderr=subprocess.STDOUT, check=True)
    result = Ext4(image, OUT)
    if any(result.stat(p) is not None for p in TARGETS):
        raise SystemExit('Unsupported Bluetooth feature files remain')
    assert result.read(OVERRIDE_TARGET) == OVERRIDE.read_bytes()
    assert result.stat(OVERRIDE_TARGET)['mode'] == 0o644
    check_label = OUT / 'label-check'
    result.command('ea_get -f ' + debug_quote(str(check_label)) + ' ' +
                   debug_quote(OVERRIDE_TARGET) + ' security.selinux')
    assert check_label.read_bytes() == label.read_bytes()
    with (OUT / 'e2fsck.log').open('w') as log:
        subprocess.run(['e2fsck', '-fn', str(image)], stdout=log,
                       stderr=subprocess.STDOUT, check=True)
    manifest = {'status': 'host_prepared_not_device_tested', 'base_sha256': BASE_SHA,
                'image_sha256': sha(image), 'bytes': image.stat().st_size,
                'removed_sha256': removed, 'unavailable_features_sha256': sha(OVERRIDE),
                'limitation': 'Bluetooth HCI and Huawei UART are not implemented.'}
    (OUT / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print('NO_BLUETOOTH_SYSTEM_PREPARED', manifest['image_sha256'])


if __name__ == '__main__':
    main()
