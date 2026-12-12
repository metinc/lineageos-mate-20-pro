#!/usr/bin/env python3
"""Prepare a diagnostic system-image derivative containing the Wi-Fi PNO RRO.

Uses the existing verified persistent-data system image. Does not touch a phone
or alter the base image; a product build remains the release integration path.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

from check_image import Ext4, debug_quote

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'work/ack-persistent-data-v1/system.img'
BASE_SHA = 'bc05701b858f8bcb12cc945bdcadb86469648834ac75febc5d589d7486185e7e'
OUT = ROOT / 'work/ack-pno-system-v1'
ANDROID = ROOT / 'work/android'
HOST = ANDROID / 'out/gapps/host/linux-x86'
PRODUCT = ANDROID / 'out/gapps/target/product/lya_ack'
RRO = ROOT / 'device/huawei/lya_ack/overlay/LyaWifiOverlay'
TARGET = '/product/overlay/LyaWifiOverlay.apk'
EXEMPLAR = '/product/overlay/ApertureFrameworksBaseOverlay.apk'


def sha(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def run(*args, **kwargs):
    return subprocess.run(list(map(str, args)), check=True, **kwargs)


def main():
    os.umask(0o077)
    assert sha(BASE) == BASE_SHA
    assert shutil.disk_usage(ROOT).free > 6 * 1024**3
    OUT.mkdir(mode=0o700)
    res = OUT / 'resources.zip'
    unsigned, apk = OUT / 'unsigned.apk', OUT / 'LyaWifiOverlay.apk'
    run(HOST / 'bin/aapt2', 'compile', '--dir', RRO / 'res', '-o', res)
    run(HOST / 'bin/aapt2', 'link', '--manifest', RRO / 'AndroidManifest.xml',
        '-I', PRODUCT / 'system/framework/framework-res.apk',
        '-I', PRODUCT / 'apex/com.android.wifi/priv-app/ServiceWifiResources@CP2A.260605.016/ServiceWifiResources.apk',
        '--auto-add-overlay', '-o', unsigned, res)
    run('java', '-Djava.library.path=' + str(HOST / 'lib64'), '-jar',
        HOST / 'framework/signapk.jar',
        ANDROID / 'build/target/product/security/platform.x509.pem',
        ANDROID / 'build/target/product/security/platform.pk8', unsigned, apk)
    old = Ext4(BASE, OUT)
    assert old.stat(TARGET) is None
    label = OUT / 'overlay-label'
    old.command('ea_get -f ' + debug_quote(str(label)) + ' ' + debug_quote(EXEMPLAR) + ' security.selinux')
    assert label.stat().st_size
    image = OUT / 'system.img'
    run('cp', '--reflink=auto', '--sparse=always', BASE, image)
    batch = OUT / 'debugfs-commands'
    batch.write_text('\n'.join([
        'write ' + debug_quote(str(apk)) + ' ' + debug_quote(TARGET),
        'set_inode_field ' + debug_quote(TARGET) + ' mode 0100644',
        'set_inode_field ' + debug_quote(TARGET) + ' uid 0',
        'set_inode_field ' + debug_quote(TARGET) + ' gid 0',
        'ea_set -f ' + debug_quote(str(label)) + ' ' + debug_quote(TARGET) + ' security.selinux',
    ]) + '\n')
    r = run('debugfs', '-w', '-f', batch, image, capture_output=True, text=True)
    (OUT / 'debugfs.log').write_text(r.stdout + r.stderr)
    assert not any(e in r.stdout + r.stderr for e in ("Couldn't", 'File not found', 'No space left', 'while writing'))
    new = Ext4(image, OUT)
    assert new.read(TARGET) == apk.read_bytes()
    assert new.stat(TARGET)['mode'] == 0o644
    checklabel = OUT / 'overlay-label-check'
    new.command('ea_get -f ' + debug_quote(str(checklabel)) + ' ' + debug_quote(TARGET) + ' security.selinux')
    assert checklabel.read_bytes() == label.read_bytes()
    with (OUT / 'e2fsck.log').open('w') as log:
        run('e2fsck', '-fn', image, stdout=log, stderr=subprocess.STDOUT)
    info = {'status': 'host_prepared_not_device_tested', 'base_sha256': BASE_SHA,
            'image_sha256': sha(image), 'image_size': image.stat().st_size,
            'apk_sha256': sha(apk), 'source_sha256': {str(p.relative_to(ROOT)): sha(p) for p in
                (Path(__file__).resolve(), RRO / 'AndroidManifest.xml', RRO / 'res/values/config.xml')},
            'limitations': ['DeviceConfig must be enabled separately in diagnostic data.',
                            'No device boot or automatic reconnect is established.']}
    (OUT / 'manifest.json').write_text(json.dumps(info, indent=2) + '\n')
    print('ACK_PNO_SYSTEM_PREPARED', info['image_sha256'])


if __name__ == '__main__':
    main()
