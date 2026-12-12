#!/usr/bin/env python3
"""Prepare a diagnostic system image with the corrected persistent AudioFX app."""
import hashlib
import json
from pathlib import Path
import re
import subprocess

from check_image import Ext4, debug_quote

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'work/ack-setup-no-virtual-fingerprint-v1/system.img'
APK = ROOT / 'work/ack-setup-no-virtual-fingerprint-v1/audiofx-package/AudioFX.apk'
OUT = ROOT / 'work/ack-setup-audiofx-system-v1'
BASE_SHA = '14cb49b453b3e17505b92c7a8d9dfdfb984d5deceb04c196b32fda358b5518be'
APK_SHA = '2018f567400da2f7fb18cb4e489c4e1e9d9276113647b6ed5811b10444e132b6'
OLD_APK_SHA = 'c20b8a939e20947586107e2ce0cabd79430553e3b7adf11b8417697cdda46eee'
TARGET = '/system/system_ext/priv-app/AudioFX/AudioFX.apk'
OAT = ('/system/system_ext/priv-app/AudioFX/oat/arm64/AudioFX.odex',
       '/system/system_ext/priv-app/AudioFX/oat/arm64/AudioFX.vdex')


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    if OUT.exists() or sha(BASE) != BASE_SHA or sha(APK) != APK_SHA:
        raise SystemExit('Unexpected inputs or existing output')
    OUT.mkdir(mode=0o700, parents=True)
    old = Ext4(BASE, OUT)
    assert hashlib.sha256(old.read(TARGET)).hexdigest() == OLD_APK_SHA
    info = old.stat(TARGET)
    assert info and info['type'] == 'regular'
    assert re.search(r'User:\s+0\s+Group:\s+0\b',
                     old.command('stat ' + debug_quote(TARGET)).stdout.decode())
    label = OUT / 'label'
    old.command('ea_get -f ' + debug_quote(str(label)) + ' ' + debug_quote(TARGET) + ' security.selinux')
    image = OUT / 'system.img'
    subprocess.run(['cp', '--reflink=auto', '--sparse=always', str(BASE), str(image)], check=True)
    commands = ['rm ' + debug_quote(TARGET),
                'write ' + debug_quote(str(APK)) + ' ' + debug_quote(TARGET),
                'set_inode_field ' + debug_quote(TARGET) + ' mode 0' + format(0o100000 | info['mode'], 'o'),
                'set_inode_field ' + debug_quote(TARGET) + ' uid 0',
                'set_inode_field ' + debug_quote(TARGET) + ' gid 0',
                'ea_set -f ' + debug_quote(str(label)) + ' ' + debug_quote(TARGET) + ' security.selinux']
    commands += ['rm ' + debug_quote(p) for p in OAT]
    batch = OUT / 'debugfs-commands'
    batch.write_text('\n'.join(commands) + '\n')
    result = subprocess.run(['debugfs', '-w', '-f', str(batch), str(image)],
                            text=True, capture_output=True, check=True)
    (OUT / 'debugfs.log').write_text(result.stdout + result.stderr)
    assert not any(s in result.stdout + result.stderr for s in ("Couldn't", 'File not found', 'No space left', 'while writing'))
    fs = Ext4(image, OUT)
    assert hashlib.sha256(fs.read(TARGET)).hexdigest() == APK_SHA
    assert fs.stat(TARGET)['mode'] == info['mode']
    assert all(fs.stat(p) is None for p in OAT)
    checked = OUT / 'label-check'
    fs.command('ea_get -f ' + debug_quote(str(checked)) + ' ' + debug_quote(TARGET) + ' security.selinux')
    assert checked.read_bytes() == label.read_bytes()
    with (OUT / 'e2fsck.log').open('w') as log:
        subprocess.run(['e2fsck', '-fn', str(image)], stdout=log, stderr=subprocess.STDOUT, check=True)
    manifest = {'status': 'host_prepared_not_device_tested', 'base_sha256': BASE_SHA,
                'image_sha256': sha(image), 'apk_sha256': APK_SHA, 'bytes': image.stat().st_size,
                'removed_stale_preopt': list(OAT)}
    (OUT / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print('AUDIOFX_SYSTEM_PREPARED', manifest['image_sha256'])


if __name__ == '__main__':
    main()
