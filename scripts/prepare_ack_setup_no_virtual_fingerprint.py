#!/usr/bin/env python3
"""Prepare a setup image without a falsely advertised virtual fingerprint."""
import hashlib
import json
from pathlib import Path
import subprocess

from check_image import Ext4, debug_quote

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'work/ack-webview-system-v1/system.img'
OUT = ROOT / 'work/ack-setup-no-virtual-fingerprint-v1'
BASE_SHA = 'ba3444850c327c0309064c0685a322cee686530e60522a48da23a7bd78046ab7'
TARGETS = ('/system/etc/permissions/android.hardware.fingerprint.xml',
           '/system/system_ext/apex/com.android.hardware.biometrics.fingerprint.virtual.apex')


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    if OUT.exists() or sha(BASE) != BASE_SHA:
        raise SystemExit('Output already exists or base image hash is unexpected')
    OUT.mkdir(mode=0o700, parents=True)
    original = Ext4(BASE, OUT)
    removed = {p: hashlib.sha256(original.read(p)).hexdigest() for p in TARGETS}
    image = OUT / 'system.img'
    subprocess.run(['cp', '--reflink=auto', '--sparse=always', str(BASE), str(image)], check=True)
    batch = OUT / 'debugfs-commands'
    batch.write_text(''.join('rm ' + debug_quote(p) + '\n' for p in TARGETS))
    with (OUT / 'debugfs.log').open('w') as log:
        subprocess.run(['debugfs', '-w', '-f', str(batch), str(image)],
                       stdout=log, stderr=subprocess.STDOUT, check=True)
    result = Ext4(image, OUT)
    if any(result.stat(p) is not None for p in TARGETS):
        raise SystemExit('Expected fingerprint files still present')
    with (OUT / 'e2fsck.log').open('w') as log:
        subprocess.run(['e2fsck', '-fn', str(image)], stdout=log,
                       stderr=subprocess.STDOUT, check=True)
    manifest = {'status': 'host_prepared_not_device_tested', 'base_sha256': BASE_SHA,
                'image_sha256': sha(image), 'bytes': image.stat().st_size,
                'removed_sha256': removed}
    (OUT / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print('SETUP_SYSTEM_PREPARED', manifest['image_sha256'])


if __name__ == '__main__':
    main()
