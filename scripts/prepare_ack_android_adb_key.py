#!/usr/bin/env python3
"""Provision only the already trusted public key through PRODUCT_ADB_KEYS."""
import argparse
import hashlib
import json
from pathlib import Path
import stat

from prepare_ack_usb_startup_initramfs import read_archive
from prepare_ack_usb_initramfs import public_key

ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--from-initramfs', type=Path, required=True,
                        help='Pinned report for the authenticated Android-handoff initramfs')
    args = parser.parse_args()
    report = args.from_initramfs.resolve()
    data = json.loads(report.read_text())
    assert data['unchanged_public_key_and_static_pid1_bridge']
    archive = ROOT / data['cpio']
    assert sha(archive) == data['cpio_sha256']
    mode, content, major, minor = read_archive(archive.read_bytes())['adb_keys']
    expected = data['entries']['adb_keys']
    assert stat.S_ISREG(mode) and not mode & 0o222 and major == minor == 0
    assert len(content) == expected['bytes']
    assert hashlib.sha256(content).hexdigest() == expected['sha256']
    local = ROOT / 'work/android-adb-key-preparation/trusted.pub'
    local.parent.mkdir(parents=True, exist_ok=True)
    local.write_bytes(content)
    validated, validation = public_key(local)
    assert validated == content
    destination = ROOT / 'work/android/device/huawei/lya/ack/android-init/adb_keys.local.pub'
    assert destination.parent.is_dir(), 'Stage the maintained device definitions first'
    destination.write_bytes(content)
    destination.chmod(0o644)
    output = {
        'status': 'existing_trusted_public_key_prepared_not_device_tested',
        'source_report': {'path': str(report.relative_to(ROOT)), 'sha256': sha(report)},
        'source_archive': {'path': str(archive.relative_to(ROOT)), 'sha256': sha(archive)},
        'public_key_sha256': sha(destination), 'bytes': len(content),
        'validated_rsa_payload_sha256': validation['android_rsa_payload_sha256'],
        'destination': str(destination.relative_to(ROOT)),
        'mechanism': 'PRODUCT_ADB_KEYS -> /product/etc/security/adb_keys -> /adb_keys',
        'private_keys_read': False, 'new_key_generated': False,
        'source_sha256': sha(Path(__file__)),
        'limits': ['A new system image and an authenticated Android ADB device test remain required.'],
    }
    (ROOT / 'reports/kernel-ack-android-adb-key.json').write_text(json.dumps(output, indent=2) + '\n')
    print('EXISTING_ANDROID_ADB_PUBLIC_KEY_PREPARED', sha(destination))


if __name__ == '__main__':
    main()
