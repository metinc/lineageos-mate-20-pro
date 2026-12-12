#!/usr/bin/env python3
"""Measure screen-off net battery charge through ordinary signed-build ADB."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import time
from uuid import UUID
import zlib

from sign_ack_user_target_files import GAPPS_PRODUCT, ROOT, VANILLA_PRODUCT
from stage_ack_signed_user import SERIAL, adb


SNAPSHOT = '''set -eu
id -u
getprop sys.boot_completed
getprop ro.build.type
getprop ro.build.tags
getprop ro.product.system.name
getprop ro.build.fingerprint
getenforce
cat /proc/sys/kernel/random/boot_id /proc/version
if ! cat /sys/class/power_supply/lya-usb/usb_type 2>/dev/null; then
    printf 'unavailable\\n'
fi
cmd battery get -f current_now
printf '\\n--- Battery ---\\n'
dumpsys battery
printf '\\n--- Power ---\\n'
dumpsys power | sed -n '/^  mWakefulness=/p; /^  mWakefulnessChanging=/p; /^  mHoldingDisplaySuspendBlocker=/p; /^  mLastWakeTime=/p; /^  mLastSleepTime=/p'
'''


def kernel_banner(image, manifest):
    packed = image.read_bytes()
    if packed[:8] != b'ANDROID!' or hashlib.sha256(packed).hexdigest() != manifest['image_sha256']:
        raise ValueError('The selected kernel image differs from the release manifest')
    length, = struct.unpack_from('<I', packed, 8)
    raw = zlib.decompress(packed[2048:2048 + length], wbits=31)
    if hashlib.sha256(raw).hexdigest() != manifest['raw_sha256']:
        raise ValueError('The selected kernel payload differs from the release manifest')
    banners = re.findall(rb'Linux version [ -~]+ #[0-9]+ [ -~]+\n\0', raw)
    if len(banners) != 1:
        raise ValueError('The selected kernel does not have one Linux build banner')
    return banners[0].removesuffix(b'\n\0').decode('ascii')


def parse_snapshot(text, product, banner):
    metadata, battery, power = re.split(r'^--- (?:Battery|Power) ---\n', text, flags=re.MULTILINE)
    uid, booted, kind, tags, name, fingerprint, selinux, boot, version, usb_type, current = (
        metadata.strip().splitlines())
    if (uid, booted, kind, tags, name, selinux, version) != (
            '2000', '1', 'user', 'release-keys', product, 'Enforcing', banner):
        raise ValueError('The connected boot does not match the selected enforcing user build')
    UUID(boot)
    if not fingerprint.endswith(':user/release-keys') or 'UPDATES STOPPED' in battery:
        raise ValueError('Expected live BatteryService values on a release build')
    fields = dict(re.findall(r'^  ([^:\n]+): (.*)$', battery, re.MULTILINE))
    names = ('present', 'AC powered', 'USB powered', 'temperature', 'level', 'status',
             'Charge counter', 'Max charging current', 'Max charging voltage')
    if not all(name in fields for name in names) or fields['present'] != 'true':
        raise ValueError('BatteryService did not report complete battery telemetry')
    wake_state = dict(re.findall(r'^  (\w+)=(.*)$', power, re.MULTILINE))
    if (wake_state.get('mWakefulness') != 'Asleep'
            or wake_state.get('mWakefulnessChanging') != 'false'
            or wake_state.get('mHoldingDisplaySuspendBlocker') != 'false'):
        raise ValueError('The screen must be asleep and settled at both samples')
    active_type = re.search(r'\[([^\]]+)\]', usb_type)
    return {
        'boot_id': boot, 'fingerprint': fingerprint, 'kernel_banner': version,
        'battery_current_ua': int(current), 'charge_counter_uah': int(fields['Charge counter']),
        'temperature_decic': int(fields['temperature']), 'level_percent': int(fields['level']),
        'battery_status': int(fields['status']), 'ac_online': fields['AC powered'] == 'true',
        'usb_online': fields['USB powered'] == 'true',
        'input_limit_ua': int(fields['Max charging current']),
        'input_limit_uv': int(fields['Max charging voltage']),
        'usb_type': active_type[1] if active_type else usb_type,
        'last_wake_ms': int(wake_state['mLastWakeTime'].split()[0]),
        'last_sleep_ms': int(wake_state['mLastSleepTime'].split()[0]),
    }


def assess(before, after, source):
    for field in ('boot_id', 'fingerprint', 'last_wake_ms', 'last_sleep_ms'):
        if before[field] != after[field]:
            raise ValueError(f'The test interval crossed a change in {field}')
    delta = after['charge_counter_uah'] - before['charge_counter_uah']
    samples = (before, after)
    expected = {'DCP'} if source == 'wall' else {'SDP', 'CDP'}
    types = {sample['usb_type'] for sample in samples} - {'unavailable'}
    if types and not types <= expected:
        return 'unexpected_usb_source', delta
    if not all(sample['ac_online'] or sample['usb_online'] for sample in samples):
        return 'external_source_not_online_at_both_samples', delta
    if delta > 0 and all(sample['battery_current_ua'] > 0 for sample in samples):
        return 'net_charge_gain', delta
    if delta < 0 and all(sample['battery_current_ua'] < 0 for sample in samples):
        return 'net_discharge', delta
    return 'charge_gain_not_verified', delta


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kernel', type=Path)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('source', choices=('wall', 'pc-usb'), help='Physically connected charger')
    parser.add_argument('output', type=Path, help='New report path under work/')
    parser.add_argument('--adb-serial', default=SERIAL, help='Authorized transport for this Mate 20 Pro')
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists() or not output.is_relative_to(ROOT / 'work'):
        parser.error('Use a new report path under work/')
    manifest = json.loads(args.manifest.read_text())
    product = manifest['signed_user_handoff']['product']
    if product not in (VANILLA_PRODUCT, GAPPS_PRODUCT):
        raise ValueError('Expected a signed LYA release kernel manifest')
    banner = kernel_banner(args.kernel, manifest)
    samples = []
    sample_times = []
    for index in range(2):
        if index:
            time.sleep(45)
        text = adb('shell', '-T', '/system/bin/sh', '-s', serial=args.adb_serial,
                   input=SNAPSHOT, text=True, capture_output=True, timeout=20)
        sample_times.append(time.monotonic())
        samples.append(parse_snapshot(text, product, banner))
    outcome, delta = assess(*samples, args.source)
    report = {'result': outcome, 'product': product, 'physical_source': args.source,
              'matched_kernel_image_sha256': manifest['image_sha256'],
              'expected_kernel_build_id': manifest['kernel_build_id'],
              'elapsed_seconds': round(sample_times[1] - sample_times[0], 2),
              'net_charge_uah': delta, 'samples': samples}
    with output.open('x') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')
    print(f'{outcome}: {delta:+d} µAh, {samples[0]["battery_current_ua"]:+d} → '
          f'{samples[1]["battery_current_ua"]:+d} µA')
    if outcome != 'net_charge_gain':
        raise SystemExit(1)


if __name__ == '__main__':
    main()
