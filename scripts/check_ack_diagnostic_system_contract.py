#!/usr/bin/env python3
"""Inspect the specific V131 diagnostic handoff contract in a raw system image.

This is not a generic Android compatibility check. It neither modifies the
image nor proves that the kernel, vendor image, policy, GApps or UI work.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile

from check_image import Ext4, image_info

ROOT = Path(__file__).resolve().parents[1]
RAMDATA_RC = ROOT / 'device/huawei/lya/ack/keymint-test/init.lya-ack-ramdata-platform.rc'
KEYMINT_RC = ROOT / 'device/huawei/lya/ack/keymint-test/init.lya-ack-keymint-test.rc'
KEYMINT_XML = ROOT / 'device/huawei/lya/ack/keymint-test/manifest.lya-ack-keymint-test.xml'


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def inspect(fs):
    def data(path):
        return fs.read(path) if fs.stat(path) else b''

    fstab = data('/system/etc/fstab.lya').decode().splitlines()
    mounts = [line.strip() for line in fstab if line.strip() and not line.lstrip().startswith('#')]
    entry = data('/system/etc/init/hw/init.lya-ack.rc').decode().splitlines()
    checks = {
        'two_readonly_loop_mounts': mounts == [
            '/dev/block/loop0 /system ext4 ro,noload wait,first_stage_mount',
            '/dev/block/loop1 /vendor ext4 ro,noload wait,first_stage_mount'],
        'vendor_init_import': entry.count('import /vendor/etc/init') == 1,
        'ramdata_platform_rc_exact': data('/system/etc/init/hw/init.lya-ack-platform.rc') == RAMDATA_RC.read_bytes(),
        'keymint_rc_exact': data('/system/system_ext/etc/init/init.lya-ack-keymint-test.rc') == KEYMINT_RC.read_bytes(),
        'keymint_manifest_exact': data('/system/system_ext/etc/vintf/manifest/manifest.lya-ack-keymint-test.xml') == KEYMINT_XML.read_bytes(),
        'keymint_binary_present': bool(fs.stat('/system/system_ext/bin/hw/lya-ack-keymint-software-test')),
        'mke2fs_present': bool(fs.stat('/system/bin/mke2fs')),
        'early_adbd_apex_present': bool(fs.stat('/system/apex/com.android.adbd.lya_early.apex')),
    }
    return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image', type=Path)
    parser.add_argument('--output', type=Path, help='write the inspection report below work/')
    args = parser.parse_args()
    image = args.image.resolve(strict=True)
    if image_info(image)['format'] != 'raw_ext4':
        raise ValueError('Expected a raw ext4 system image')
    with tempfile.TemporaryDirectory(prefix='ack-system-contract-', dir=ROOT / 'work') as temp:
        checks = inspect(Ext4(image, Path(temp)))
    report = {'status': 'diagnostic_system_contract_inspected_not_boot_verified',
              'image': {'path': str(image), 'sha256': sha(image), 'bytes': image.stat().st_size},
              'checks': checks, 'all_checks_passed': all(checks.values()),
              'limitations': ['Presence is not an ELF, policy, init compatibility or device test.',
                              'This contract is for the volatile-data V131 diagnostic path.']}
    result = json.dumps(report, indent=2) + '\n'
    if args.output:
        output = args.output.resolve()
        if not output.is_relative_to(ROOT / 'work'):
            raise ValueError('Output must be under work/')
        output.write_text(result)
    print(result, end='')
    return 0 if report['all_checks_passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
