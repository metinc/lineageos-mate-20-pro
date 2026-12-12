#!/usr/bin/env python3
"""Read the three LSM6DSM calibration records from hash-verified EMUI."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import uuid

from capture_lya_battery_power_state import KERNEL_SHA, RAMDISK_SHA, ROOT, SERIAL

MOTION = ROOT / 'device/huawei/lya/ack/motion'
RECORDS = (
    (307, b'gsensor', 60, 'accel-offset'),
    (341, b'GYRO', 72, 'gyro-offset'),
    (377, b'GYTMP', 56, 'gyro-temp-offset'),
)


def decode(raw):
    if len(raw) != len(RECORDS) * 124:
        raise ValueError('Invalid LSM6DSM NV capture length')
    calibration = {}
    for index, (number, name, size, prop) in enumerate(RECORDS):
        record = raw[index * 124:(index + 1) * 124]
        op, found, label, count = struct.unpack_from('<II8sI', record)
        if (op, found, label.rstrip(b'\0'), count) != (1, number, name, size):
            raise ValueError(f'Invalid motion NV record {number}')
        calibration[prop] = record[20:20 + size]
    return calibration


def calibration_data(capture):
    if not capture.is_relative_to(ROOT / 'work'):
        raise ValueError('Keep private motion calibration under work/')
    metadata = json.loads(capture.read_text())
    raw = capture.with_name('motion-nv-records.bin').read_bytes()
    if (metadata['serial'] != SERIAL or metadata['reference_kernel_sha256'] != KERNEL_SHA or
            metadata['reference_ramdisk_sha256'] != RAMDISK_SHA or
            metadata['raw_sha256'] != hashlib.sha256(raw).hexdigest()):
        raise ValueError('Motion calibration identity mismatch')
    return decode(raw)


def capture(out):
    if not out.is_relative_to(ROOT / 'work') or out.exists():
        raise ValueError('Use a fresh output directory under work/')
    out.mkdir(mode=0o700, parents=True)
    reader = out / 'lya-motion-calibration'
    clang = ROOT / 'work/android/prebuilts/clang/host/linux-x86/clang-r584948b/bin/clang'
    sysroot = ROOT / 'work/out-vanilla/soong/ndk/sysroot'
    subprocess.run([
        clang, '--target=aarch64-linux-android28', '--sysroot=' + str(sysroot),
        '-B' + str(ROOT / 'work/ack-mesa-host/crt64'), '-Wall', '-Wextra', '-Werror',
        MOTION / 'read-calibration.c', '-o', reader,
    ], check=True)
    transport = ['adb', '-s', SERIAL]
    remote = '/data/local/tmp/lya-motion-calibration'
    digest = hashlib.sha256(reader.read_bytes()).hexdigest()
    subprocess.run([*transport, 'push', reader, remote], check=True, timeout=30)
    command = f'''set -e
set -o pipefail
[ "$(id -u)" = 0 ]
[ "$(getprop ro.serialno)" = {SERIAL} ]
[ "$(getprop ro.build.version.sdk)" = 28 ]
[ "$(getprop sys.boot_completed)" = 1 ]
[ "$(sha256sum /dev/block/sdd40 | cut -d ' ' -f 1)" = {KERNEL_SHA} ]
[ "$(sha256sum /dev/block/sdd42 | cut -d ' ' -f 1)" = {RAMDISK_SHA} ]
[ "$(sha256sum {remote} | cut -d ' ' -f 1)" = {digest} ]
cat /proc/sys/kernel/random/boot_id
{remote} | base64
rm {remote}
'''
    result = subprocess.run([*transport, 'shell', '-T', 'su', '-c', 'sh'],
                            input=command, capture_output=True, text=True, timeout=75, check=True)
    boot, *lines = result.stdout.splitlines()
    uuid.UUID(boot)
    raw = base64.b64decode(''.join(lines), validate=True)
    decode(raw)
    (out / 'motion-nv-records.bin').write_bytes(raw)
    report = out / 'capture.json'
    report.write_text(json.dumps({
        'serial': SERIAL,
        'boot_id': boot,
        'reference_kernel_sha256': KERNEL_SHA,
        'reference_ramdisk_sha256': RAMDISK_SHA,
        'raw_sha256': hashlib.sha256(raw).hexdigest(),
        'records': [item[0] for item in RECORDS],
    }, indent=2) + '\n')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(capture(args.output.resolve()))
