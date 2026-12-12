#!/usr/bin/env python3
"""Capture or recheck the signed LYA build inputs in one native recovery read."""

from lya_local import NATIVE_SERIAL
import argparse
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from uuid import UUID

import capture_lya_battery_power_state as battery
import capture_lya_light_calibration as sensors
import capture_lya_motion_calibration as motion
from capture_ack_wifi_nv_reference import ITEMS as WLAN_RECORDS


ROOT = battery.ROOT
RECOVERY_SERIAL = NATIVE_SERIAL
SENSORS = {'light': {}, 'proximity': {'proximity': True}, 'pressure': {'pressure': True},
           'magnetometer': {'magnetometer': True}}
MOTION_FILE = 'motion-nv-records.bin'
BATTERY_FILE = 'battery-nv-records.bin'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def verify_device_records(nvme, features):
    """Check that the installed NVME can supply the device-calibrated kernel."""
    _, slot = sensors.latest_nvme_slot(nvme)
    state = sensors.sensor_record_from_slot(slot, 316, 'HICOUL', 24)
    coefficients = sensors.sensor_record_from_slot(slot, 317, 'BATCALI', 16)
    cycles, v_gain, v_offset, i_gain, i_offset, full = struct.unpack('<IiiiiI', state)
    if (state[4:20] != coefficients or (full and not 100000 <= full <= 10000000) or cycles > 100000000
            or not all(500000 <= gain <= 2000000 for gain in (v_gain, i_gain))
            or not all(abs(offset) <= 1000000 for offset in (v_offset, i_offset))):
        raise ValueError('Battery NV calibration is inconsistent or out of range')
    count, = struct.unpack_from('<I', slot[-sensors.ENTRY_SIZE:], 44)
    for number, _, size in WLAN_RECORDS:
        if number >= count:
            raise ValueError(f'WLAN calibration record {number} is absent')
        stored_size, = struct.unpack_from('<I', slot, number * sensors.ENTRY_SIZE + 16)
        if not size <= stored_size <= 104:
            raise ValueError(f'WLAN calibration record {number} has an unexpected size')
    if features.get('sensors'):
        for number, label, size, _ in motion.RECORDS:
            sensors.sensor_record_from_slot(slot, number, label.decode(), size)
        for name, options in SENSORS.items():
            if name in ('light', 'proximity') or features.get(name):
                number, label, size, _ = sensors.calibration_record(**options)
                sensors.sensor_record_from_slot(slot, number, label, size)


def record_set(nvme, sar=False):
    age, slot = sensors.latest_nvme_slot(nvme)
    profiles = SENSORS | ({'sar': {'sar': True}} if sar else {})
    battery_records = []
    for number, name in battery.RECORDS:
        value = sensors.sensor_record_from_slot(slot, number, name.decode(), 104)
        battery_records.append(struct.pack('<iII8sI', 0, 1, number, name, 104) + value)
    records = {'battery': b''.join(battery_records)}
    for name, options in profiles.items():
        number, label, size, _ = sensors.calibration_record(**options)
        records[name] = sensors.sensor_record_from_slot(slot, number, label, size)
    motion_values = {name: sensors.sensor_record_from_slot(slot, number, label.decode(), size)
                     for number, label, size, name in motion.RECORDS}
    return age, profiles, records, motion_values


def write_report(path, data):
    path.write_text(json.dumps(data, indent=2) + '\n')


def capture(out, boot, notes, nvme, motion_reference, sar=False):
    age, profiles, records, motion_values = record_set(nvme, sar)
    motion_reference = motion_reference.resolve()
    if not motion_reference.is_relative_to(ROOT / 'work'):
        raise ValueError('Keep the motion reference under work/')
    raw = records['battery']
    battery_metadata = battery.decode_records(raw)
    identity = {'boot_id': str(boot), 'kernel_notes_sha256': notes, 'slot_age': age,
                'adb_serial': RECOVERY_SERIAL, 'captured_utc': datetime.now(timezone.utc).isoformat()}

    out.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='.lya-calibration-', dir=out.parent) as temporary:
        stage = Path(temporary) / 'capture'
        stage.mkdir(mode=0o700)
        (stage / 'battery').mkdir()
        (stage / 'battery' / BATTERY_FILE).write_bytes(raw)
        write_report(stage / 'battery/capture.json', {
            **identity, **battery_metadata, 'serial': battery.SERIAL,
            'status': 'fixed_three_battery_records_from_verified_native_recovery',
            'raw_path': str((out / 'battery' / BATTERY_FILE).relative_to(ROOT)),
            'raw_sha256': digest(raw), 'bytes': len(raw), 'nv_writes_requested': False,
        })
        for name, options in profiles.items():
            destination = stage / name
            destination.mkdir()
            number, _, _, filename = sensors.calibration_record(**options)
            (destination / filename).write_bytes(records[name])
            write_report(destination / 'capture.json', {
                **identity, 'record': number, 'sha256': digest(records[name]),
            })
        (stage / 'motion').mkdir()
        (stage / 'motion' / MOTION_FILE).write_bytes(motion_reference.with_name(MOTION_FILE).read_bytes())
        (stage / 'motion/capture.json').write_bytes(motion_reference.read_bytes())
        if motion.calibration_data(stage / 'motion/capture.json') != motion_values:
            raise ValueError('Live motion calibration differs from the verified EMUI capture')
        write_report(stage / 'capture.json', {
            **identity, 'sar': sar,
            'motion_reference': str(motion_reference.relative_to(ROOT)),
        })
        stage.rename(out)


def verify(out, nvme):
    metadata = json.loads((out / 'capture.json').read_text())
    if metadata['adb_serial'] != RECOVERY_SERIAL:
        raise ValueError('The build input was not captured in native LYA recovery')
    _, profiles, records, motion_values = record_set(nvme, metadata['sar'])
    report = json.loads((out / 'battery/capture.json').read_text())
    saved = (out / 'battery' / BATTERY_FILE).read_bytes()
    if report['raw_sha256'] != digest(saved) or saved != records['battery']:
        raise ValueError('Battery NV records changed after calibration capture')
    for name, options in profiles.items():
        if sensors.calibration_data(out / name / 'capture.json', **options) != records[name]:
            raise ValueError(f'{name} calibration changed after capture')
    if motion.calibration_data(out / 'motion/capture.json') != motion_values:
        raise ValueError('Motion calibration changed after capture')


def verify_kernel_inputs(out, kernel):
    metadata = json.loads((out / 'capture.json').read_text())
    if metadata['adb_serial'] != RECOVERY_SERIAL:
        raise ValueError('The build input was not captured in native LYA recovery')
    inputs = kernel.get('unified_inputs', {})
    groups = {'battery': ['battery/capture.json', f'battery/{BATTERY_FILE}'],
              'display': [f'{name}/capture.json' for name in ('motion', *SENSORS)]}
    if metadata['sar']:
        groups['display'].append('sar/capture.json')
    for group, files in groups.items():
        hashes = inputs.get(group, {}).get('inputs', {})
        for filename in files:
            path = (out / filename).resolve()
            if (not path.is_relative_to(ROOT / 'work') or
                    hashes.get(str(path.relative_to(ROOT))) != digest(path.read_bytes())):
                raise ValueError(f'Kernel {group} inputs do not match {filename}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('capture', 'verify'))
    parser.add_argument('directory', type=Path, help='Private capture directory under work/')
    parser.add_argument('--boot-id', type=UUID, required=True)
    parser.add_argument('--kernel-notes-sha', required=True)
    parser.add_argument('--motion-reference', type=Path, help='Verified stock motion capture to match')
    parser.add_argument('--sar', action='store_true', help='Include the SX9323 calibration when capturing')
    args = parser.parse_args()
    out = args.directory.resolve()
    if not out.is_relative_to(ROOT / 'work'):
        parser.error('Keep private captures under work/')
    if args.action == 'capture' and (out.exists() or not args.motion_reference):
        parser.error('Capture requires a new directory and --motion-reference')
    if args.action == 'verify' and (not out.is_dir() or args.motion_reference or args.sar):
        parser.error('Verify uses the existing capture directory and its recorded options')
    os.umask(0o077)
    nvme = sensors.read_installed_nvme(args.boot_id, args.kernel_notes_sha, native=True)
    if args.action == 'capture':
        capture(out, args.boot_id, args.kernel_notes_sha, nvme, args.motion_reference, args.sar)
    else:
        verify(out, nvme)
    print(f'LYA release calibration {args.action} complete: {out.relative_to(ROOT)}')


if __name__ == '__main__':
    main()
