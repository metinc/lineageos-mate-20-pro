#!/usr/bin/env python3
"""Install or restore staged LYA release images through verified native recovery."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
from uuid import UUID

from capture_lya_light_calibration import read_installed_nvme
from capture_lya_release_calibration import verify as verify_calibration, verify_device_records
from capture_lya_release_calibration import verify_kernel_inputs
from stage_ack_signed_user import (
    NATIVE_SERIAL, PARTITIONS, ROOT, VARIANTS, adb, file_hash, read_rollback_inventory, shell,
    verify_bundle,
)
from verify_ack_ufs_resources_device import build_id


INSTALLER = ROOT / 'scripts/templates/ack-signed-user-install.sh'


def verify_recovery(path):
    recovery = json.loads(path.read_text())
    kernel = (ROOT / recovery['kernel']).resolve()
    if (recovery['expected_native_serial'] != NATIVE_SERIAL
            or not kernel.is_relative_to(ROOT / 'work')
            or kernel.stat().st_size != PARTITIONS['sdd40'][1]
            or file_hash(kernel) != recovery['kernel_sha256']
            or not re.fullmatch(r'[0-9a-f]{40}', recovery['kernel_build_id'])):
        raise ValueError('The retained native recovery kernel differs from its manifest')
    return recovery


def recovery_identity(recovery):
    uid, boot = shell('set -eu\nid -u\ncat /proc/sys/kernel/random/boot_id\n',
                      serial=NATIVE_SERIAL).splitlines()
    if uid != '0':
        raise ValueError('Native recovery must provide a root shell')
    boot = UUID(boot)
    notes = adb('exec-out', '/system/bin/toybox', 'cat', '/sys/kernel/notes',
                serial=NATIVE_SERIAL, stdout=subprocess.PIPE, timeout=15)
    if build_id(notes) != recovery['kernel_build_id']:
        raise ValueError('The connected kernel is not the selected native recovery build')
    return boot, hashlib.sha256(notes).hexdigest()


def apply(action, variant, previous, replacement_hashes, recovery, calibration=None,
          *, device_features=None):
    ramdisk = previous['untouched_recovery_ramdisk']
    if ramdisk['bytes'] != 33554432 or not re.fullmatch(r'[0-9a-f]{64}', ramdisk['sha256']):
        raise ValueError('Invalid recovery ramdisk readback')
    boot, notes_hash = recovery_identity(recovery)
    if calibration is not None:
        verify_calibration(calibration, read_installed_nvme(boot, notes_hash, native=True))
    if device_features is not None:
        verify_device_records(read_installed_nvme(boot, notes_hash, native=True), device_features)
    old_hashes = [previous[partition]['sha256'] for partition in PARTITIONS]
    try:
        output = adb(
            'shell', '-T', '/system/bin/sh', '-s', '--', action, str(boot),
            notes_hash, f'signed-user-{variant}', recovery['kernel_sha256'],
            *old_hashes, *replacement_hashes, ramdisk['sha256'],
            serial=NATIVE_SERIAL, input=INSTALLER.read_text(), text=True, stdout=subprocess.PIPE,
        )
    except subprocess.CalledProcessError as error:
        print(error.stdout or '', end='')
        raise
    print(output, end='')
    if output.splitlines()[-1:] != [f'SIGNED_USER_IMAGES_VERIFIED {action}']:
        raise ValueError('Native recovery did not confirm all partition writes')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('recovery', type=Path, help='Verified native recovery manifest')
    parser.add_argument('rollback', type=Path, help='Inventory for the staged rollback images')
    actions = parser.add_subparsers(dest='action', required=True)
    install = actions.add_parser('install', help='Install the selected staged signed release')
    install.add_argument('handoff', type=Path)
    install.add_argument('kernel', type=Path)
    install.add_argument('kernel_manifest', type=Path)
    install.add_argument('--calibration', type=Path, help='Recheck the bundled kernel inputs before writing')
    restore = actions.add_parser('restore', help='Restore the staged previous images')
    restore.add_argument('variant', choices=tuple(VARIANTS.values()))
    args = parser.parse_args()
    recovery = verify_recovery(args.recovery)
    calibration = None
    device_features = None
    if args.action == 'install':
        variant, images, previous = verify_bundle(args.handoff.resolve(), args.kernel.resolve(),
                                                  args.kernel_manifest, args.rollback)
        report = json.loads(args.kernel_manifest.read_text())
        if report.get('calibration_source') == 'nvme':
            device_features = report['signed_user_handoff']
            if args.calibration is not None:
                parser.error('This kernel reads calibration from the device')
        if args.calibration is not None:
            calibration = args.calibration.resolve()
            if not calibration.is_relative_to(ROOT / 'work'):
                parser.error('Keep private captures under work/')
            verify_kernel_inputs(calibration, report)
        replacement_hashes = [images[name][1] for name, _ in PARTITIONS.values()]
    else:
        variant, previous = args.variant, read_rollback_inventory(args.rollback)
        replacement_hashes = [previous[partition]['sha256'] for partition in PARTITIONS]
    apply(args.action, variant, previous, replacement_hashes, recovery, calibration,
          device_features=device_features)


if __name__ == '__main__':
    main()
