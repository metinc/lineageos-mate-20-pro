#!/usr/bin/env python3
"""Verify live native ACK power-supply values before Android handoff."""
from lya_local import NATIVE_SERIAL
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import time

from verify_ack_ufs_resources_device import build_id

ROOT = Path(__file__).resolve().parents[1]
SERIAL = NATIVE_SERIAL
STATUS = {1: 'Charging', 2: 'Discharging', 3: 'Not charging', 4: 'Full'}
HEALTH = {1: 'Good', 2: 'Overheat', 6: 'Unspecified failure', 7: 'Cold'}


def read(script):
    result = subprocess.run(['adb', '-s', SERIAL, 'shell', '-T', '/system/bin/sh'],
                            input=script, capture_output=True, text=True, timeout=30)
    if result.returncode:
        raise RuntimeError(result.stdout + result.stderr)
    return result.stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--device-report', type=Path, required=True)
    parser.add_argument('--work-dir', type=Path, required=True)
    args = parser.parse_args()
    output = args.work_dir.resolve()
    assert output.is_relative_to(ROOT / 'work')
    report = json.loads(args.device_report.read_text())
    assert report['root_usb_verified'] and report['live_build_id_verified'] and report['live_dtb_verified']
    preparation_path = ROOT / 'reports/kernel-ack-keymint-test-preparation.json'
    assert hashlib.sha256(preparation_path.read_bytes()).hexdigest() == report['preparation_report_sha256']
    preparation = json.loads(preparation_path.read_text())
    manifest_path = ROOT / preparation['source_manifest']['path']
    assert hashlib.sha256(manifest_path.read_bytes()).hexdigest() == preparation['source_manifest']['sha256']
    manifest = json.loads(manifest_path.read_text())
    assert manifest['battery_power_supply_enabled']
    parameters = manifest['battery_power_parameters']
    # The startup verifier already compares the complete live DT and image build ID.
    notes = subprocess.check_output(['adb', '-s', SERIAL, 'exec-out',
                                     '/system/bin/toybox', 'cat', '/sys/kernel/notes'])
    assert build_id(notes) == report['kernel_build_id']
    script = '''set -e
[ "$(/system/bin/toybox id -u)" = 0 ]
/system/bin/toybox cat /proc/sys/kernel/random/boot_id /proc/sys/kernel/tainted
/system/bin/toybox cat /sys/devices/platform/battery-power/sample
/system/bin/toybox cat /sys/class/power_supply/lya-battery/uevent
/system/bin/toybox cat /sys/class/power_supply/lya-usb/uevent
'''
    samples = []
    deadline = time.monotonic() + 100
    while time.monotonic() < deadline and len(samples) < 3:
        text = read(script)
        lines = text.splitlines()
        assert lines[0] == report['boot_id'] and lines[1] == '0', lines[:2]
        fields = dict(item.split('=', 1) for item in lines[2].split())
        if fields['valid'] != '1':
            print('WAITING_FOR_VALID_BATTERY_SAMPLE', fields, flush=True)
            time.sleep(5)
            continue
        frame = {key: int(value) for key, value in fields.items()}
        if samples and frame['sequence'] == samples[-1]['frame']['sequence']:
            time.sleep(5)
            continue
        if samples:
            assert frame['sequence'] > samples[-1]['frame']['sequence']
        # Split uevents at their supply names; both contain overlapping keys.
        start = lines.index('POWER_SUPPLY_NAME=lya-battery')
        split = lines.index('POWER_SUPPLY_NAME=lya-usb')
        battery = dict(line.split('=', 1) for line in lines[start:split])
        usb = dict(line.split('=', 1) for line in lines[split:])
        expected = {
            'TYPE': 'Battery', 'PRESENT': '1', 'TECHNOLOGY': 'Li-poly',
            'CAPACITY': str(frame['capacity']), 'VOLTAGE_NOW': str(frame['voltage_uv']),
            'CURRENT_NOW': str(-frame['current_out_ua']),
            'CURRENT_AVG': str(-frame['average_out_ua']),
            'TEMP': str(frame['temperature_decic']), 'CHARGE_FULL': str(frame['full_uah']),
            'CHARGE_FULL_DESIGN': str(parameters['design_uah']),
            'CYCLE_COUNT': str(parameters['cycle_hundredths'] // 100),
            'CHARGE_COUNTER': str(max(0, min(frame['remaining_uah'], frame['full_uah']))),
            'STATUS': STATUS[frame['status']], 'HEALTH': HEALTH[frame['health']],
        }
        for key, value in expected.items():
            assert battery['POWER_SUPPLY_' + key] == value, (key, battery, frame)
        assert usb['POWER_SUPPLY_TYPE'] == 'USB'
        assert usb['POWER_SUPPLY_ONLINE'] == str(frame['online'])
        assert 0 <= frame['capacity'] <= 100 and 2500000 <= frame['voltage_uv'] <= 5000000
        assert -400 <= frame['temperature_decic'] <= 1250
        path = output / ('battery-power-sample-' + str(len(samples)) + '.txt')
        assert not path.exists(), path
        path.write_text(text)
        samples.append({'frame': frame, 'battery': battery, 'usb': usb,
                        'path': str(path.relative_to(ROOT)),
                        'sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
        print('LIVE_BATTERY_SAMPLE', frame, flush=True)
        if len(samples) < 3:
            time.sleep(5)
    assert len(samples) == 3, 'Three independently refreshed samples required'
    report['native_battery_power'] = {
        'status': 'three_live_worker_updates_match_power_supply_units_and_states',
        'samples': samples, 'android_health_verified': False,
        'cable_transition_verified': False,
        'verifier_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    }
    args.device_report.write_text(json.dumps(report, indent=2) + '\n')


if __name__ == '__main__':
    main()
