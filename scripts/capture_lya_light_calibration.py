#!/usr/bin/env python3
"""Keep a sensor calibration record from the prototype's Huawei NVME."""
from lya_local import NATIVE_SERIAL
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import uuid

from capture_lya_motion_calibration import ROOT

BOOT_NOTES_SHA = '2310bd386ac17a6cc24ddc98f291d8dfdcd743d29aea5bb0ade8208ce2df29ce'
SLOT_SIZE = 128 * 1024
ENTRY_SIZE = 128
RECORD_NUMBER = 339
OFFSET_SIZE = 14
PROXIMITY_RECORD = 334
PROXIMITY_SIZE = 47
PRESSURE_RECORD = 332
PRESSURE_SIZE = 4
MAGNETOMETER_RECORD = 233
MAGNETOMETER_SIZE = 12
SAR_RECORD = 310
SAR_SIZE = 28


def crc32c_table():
    table = []
    for byte in range(256):
        value = byte
        for _ in range(8):
            value = (value >> 1) ^ (0x82f63b78 if value & 1 else 0)
        table.append(value)
    return table


def crc32c(data, table):
    crc = 0xffffffff
    for byte in data:
        crc = (crc >> 8) ^ table[(crc ^ byte) & 0xff]
    return crc ^ 0xffffffff


def latest_nvme_slot(nvme):
    if len(nvme) != 8 * SLOT_SIZE:
        raise ValueError('Expected the eight Huawei NVME slots')
    table = crc32c_table()
    latest = None
    # Slot 0 is an update image. EMUI scans runtime slots 1 through 7.
    for index in range(1, 8):
        slot = memoryview(nvme)[index * SLOT_SIZE:(index + 1) * SLOT_SIZE]
        header = slot[-ENTRY_SIZE:]
        count, _, crc_version = struct.unpack_from('<III', header, 44)
        age, = struct.unpack_from('<I', header, 124)
        if (bytes(header[:32]).split(b'\0', 1)[0] != b'Hisi-NV-Partition' or
                not RECORD_NUMBER < count <= 1023 or crc_version != 2 or not age):
            continue
        for number in range(count):
            entry = slot[number * ENTRY_SIZE:(number + 1) * ENTRY_SIZE]
            stored_number, = struct.unpack_from('<I', entry)
            stored_crc, = struct.unpack_from('<I', entry, 20)
            if (stored_number != number or
                    crc32c(bytes(entry[:20]) + bytes(entry[24:]), table) != stored_crc):
                break
        else:
            if latest is None or age > latest[0]:
                latest = (age, slot)
    if latest is None:
        raise ValueError('No CRC-valid runtime NVME slot')
    return latest


def sensor_record_from_slot(slot, number, name, size):
    count, = struct.unpack_from('<I', slot[-ENTRY_SIZE:], 44)
    if not 0 <= number < count:
        raise ValueError(f'Factory {name} is outside the validated NVME records')
    start = number * ENTRY_SIZE
    entry = bytes(slot[start:start + ENTRY_SIZE])
    stored_number, label, stored_size = struct.unpack_from('<I8s4xI', entry)
    if (stored_number != number or label.rstrip(b'\0') != name.encode() or
            not size <= stored_size <= 104):
        raise ValueError(f'Unexpected factory {name} name or size')
    return entry[24:24 + size]


def sensor_record(nvme, number, name, size):
    age, slot = latest_nvme_slot(nvme)
    return age, sensor_record_from_slot(slot, number, name, size)


def light_record(nvme):
    return sensor_record(nvme, RECORD_NUMBER, 'LSENSOR', OFFSET_SIZE)


def proximity_record(nvme):
    return sensor_record(nvme, PROXIMITY_RECORD, 'PSENSOR', PROXIMITY_SIZE)


def calibration_record(proximity=False, pressure=False, magnetometer=False, sar=False):
    if sar:
        return SAR_RECORD, 'Csensor', SAR_SIZE, 'csensor.bin'
    if magnetometer:
        return MAGNETOMETER_RECORD, 'msensor', MAGNETOMETER_SIZE, 'msensor.bin'
    if pressure:
        return PRESSURE_RECORD, 'AIRDATA', PRESSURE_SIZE, 'airdata.bin'
    if proximity:
        return PROXIMITY_RECORD, 'PSENSOR', PROXIMITY_SIZE, 'psensor.bin'
    return RECORD_NUMBER, 'LSENSOR', OFFSET_SIZE, 'lsensor.bin'


def calibration_data(path, proximity=False, *, pressure=False, magnetometer=False, sar=False):
    path = path.resolve()
    if not path.is_relative_to(ROOT / 'work'):
        raise ValueError('Keep private sensor calibration under work/')
    report = json.loads(path.read_text())
    number, _, size, filename = calibration_record(proximity, pressure, magnetometer, sar)
    data = path.with_name(filename).read_bytes()
    if (report['record'] != number or len(data) != size or
            report['sha256'] != hashlib.sha256(data).hexdigest()):
        raise ValueError(f'Factory calibration capture mismatch for {filename}')
    return data


def read_installed_nvme(boot, notes=BOOT_NOTES_SHA, *, native=False):
    if len(notes) != 64 or any(char not in '0123456789abcdef' for char in notes):
        raise ValueError('Expected the verified kernel notes SHA-256 digest')
    serial = NATIVE_SERIAL if native else 'LYA-ACK-ANDROID17'
    device = '/dev/sdd4' if native else '/dev/block/sdd4'
    command = f'''set -eu
tb() {{ /system/bin/toybox "$@"; }}
[ "$(tb id -u)" = 0 ]
[ "$(tb cat /proc/sys/kernel/random/boot_id)" = {uuid.UUID(str(boot))} ]
[ "$(tb sha256sum /sys/kernel/notes | tb cut -d ' ' -f 1)" = {notes} ]
[ "$(tb sed -n 's/^PARTNAME=//p' /sys/class/block/sdd4/uevent)" = nvme ]
[ "$(tb cat /sys/class/block/sdd4/ro)" = 1 ]
tb dd if={device} bs=131072 count=8 2>/dev/null
'''
    return subprocess.run(['adb', '-s', serial, 'shell', '-T', '/system/bin/sh', '-s'],
                          input=command.encode(), capture_output=True, check=True, timeout=20).stdout


def capture(out, boot, notes=BOOT_NOTES_SHA, proximity=False, *,
            pressure=False, magnetometer=False, sar=False, native=False):
    if not out.is_relative_to(ROOT / 'work') or out.exists():
        raise ValueError('Use a new private capture directory under work/')
    nvme = read_installed_nvme(boot, notes, native=native)
    number, name, size, filename = calibration_record(proximity, pressure, magnetometer, sar)
    age, record = sensor_record(nvme, number, name, size)
    out.mkdir(mode=0o700, parents=True)
    (out / filename).write_bytes(record)
    report = out / 'capture.json'
    report.write_text(json.dumps({'record': number, 'slot_age': age, 'boot_id': str(boot),
                                  'sha256': hashlib.sha256(record).hexdigest()}, indent=2) + '\n')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--boot-id', type=uuid.UUID, required=True)
    parser.add_argument('--kernel-notes-sha', default=BOOT_NOTES_SHA)
    sensor = parser.add_mutually_exclusive_group()
    sensor.add_argument('--proximity', action='store_true')
    sensor.add_argument('--pressure', action='store_true')
    sensor.add_argument('--magnetometer', action='store_true')
    sensor.add_argument('--sar', action='store_true', help='Capture the SX9323 Csensor record')
    parser.add_argument('--native', action='store_true', help='Read from verified native recovery ADB')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(capture(args.output.resolve(), args.boot_id, args.kernel_notes_sha,
                  args.proximity, pressure=args.pressure, magnetometer=args.magnetometer,
                  sar=args.sar, native=args.native))
