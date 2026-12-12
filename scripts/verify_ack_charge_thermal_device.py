#!/usr/bin/env python3
"""Verify restrictive diagnostic NTC transitions through actual charger readback."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import time

from verify_ack_ufs_resources_device import build_id

ROOT = Path(__file__).resolve().parents[1]
SERIAL = 'LYA-ACK-ANDROID17'
POWER = '/sys/bus/platform/devices/battery-power'
CHARGER = '/sys/bus/i2c/devices/1-006b/configuration'
HOOK = POWER + '/diagnostic_charge_temperature'


def shell(script):
    return subprocess.run(['adb', '-s', SERIAL, 'shell', '-T', '/system/bin/nsenter',
                           '-t', '1', '-m', '--', '/system/bin/sh'], input=script,
                          capture_output=True, text=True, check=True, timeout=20).stdout


def fields(line):
    return {key: int(value, 0) for key, value in re.findall(r'(\w+)=(0x[0-9a-f]+|-?\d+)', line)}


def state():
    text = shell(f'cat {POWER}/sample {CHARGER}')
    sample, registers = map(fields, text.splitlines())
    assert sample['valid'] == 1 and sample['online'] == 1
    assert sample['control_enabled'] == 1 and sample['control_faulted'] == 0
    assert 120 <= sample['temperature_decic'] <= 380, sample
    assert registers['revision'] == 0x200 and registers['input_code'] == 2
    return {'sample': sample, 'registers': registers}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--device-report', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    trial = json.loads(args.device_report.read_text())
    assert trial['status'] == 'handoff_and_diagnostic_profile_verified'
    assert shell('id -u').strip() == '0'
    assert shell('cat /proc/sys/kernel/random/boot_id').strip() == trial['boot_id']
    notes = subprocess.run(['adb', '-s', SERIAL, 'exec-out', 'cat', '/sys/kernel/notes'],
                           capture_output=True, check=True, timeout=20).stdout
    assert build_id(notes) == trial['kernel_build_id']
    assert shell('cat /proc/sys/kernel/tainted').strip() == '0'
    assert shell(f'cat {HOOK}').strip() == 'off'
    # Never increase USB allowance or emulate the real sensor. This hook only
    # restricts the actual sampled NTC policy; other thermal guards stay active.
    results = []
    cleanup = None
    try:
        wake = shell('cmd power set-wakelock acquire PARTIAL_WAKE_LOCK')
        assert 'held=true' in wake
        for temperature, current, voltage in (
                (250, 400, 4400), (400, 100, 4200), (450, 0, 4200),
                (440, 0, 4200), (430, 100, 4200), (390, 100, 4200),
                (380, 400, 4400), (0, 0, 4200), (10, 0, 4200),
                (20, 100, 4200), (110, 100, 4200), (120, 400, 4400)):
            before = state()['sample']['sequence']
            shell(f'echo {temperature} > {HOOK}')
            deadline = time.monotonic() + 8
            while True:
                observed = state()
                if observed['sample']['sequence'] > before:
                    break
                assert time.monotonic() < deadline, observed
                time.sleep(0.2)
            sample, registers = observed['sample'], observed['registers']
            assert sample['control_current_ma'] == current, observed
            assert registers['voltage_mv'] == voltage, observed
            assert registers['charge_enabled'] == int(current > 0), observed
            assert registers['watchdog_code'] == (2 if current else 0), observed
            if current:
                assert registers['charge_ma'] == current, observed
            assert registers['hiz'] == 0
            results.append({'diagnostic_temperature_decic': temperature,
                            'expected_current_ma': current,
                            'expected_voltage_mv': voltage, **observed})
            print(json.dumps(results[-1]), flush=True)
    finally:
        try:
            shell(f'echo off > {HOOK}')
        finally:
            cleanup = shell('cmd power set-wakelock release PARTIAL_WAKE_LOCK')
            assert 'held=false' in cleanup and 'refCount=0' in cleanup
    assert shell(f'cat {HOOK}').strip() == 'off'
    deadline = time.monotonic() + 8
    while True:
        restored = state()
        if restored['sample']['control_current_ma'] == 400:
            break
        assert time.monotonic() < deadline, restored
        time.sleep(0.2)
    assert restored['registers']['voltage_mv'] == 4400
    assert restored['registers']['charge_enabled'] == 1
    assert shell('cat /proc/sys/kernel/tainted').strip() == '0'
    assert shell('cat /proc/sys/kernel/random/boot_id').strip() == trial['boot_id']
    report = {key: trial[key] for key in ('boot_id', 'kernel_build_id', 'kernel_sha256')}
    report.update(status='restrictive_diagnostic_ntc_charger_limits_hysteresis_and_recovery_verified',
                  real_temperature_telemetry_preserved=True, real_ntc_and_fault_guards_active=True,
                  diagnostic_hook_disabled_after_test=True, temporary_wakelock_released=True,
                  physical_ntc_heating_tested=False, taint=0, transitions=results,
                  restored=restored, cleanup_stdout=cleanup,
                  probe_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  device_report_sha256=hashlib.sha256(args.device_report.read_bytes()).hexdigest())
    args.output.write_text(json.dumps(report, indent=2) + '\n')
    print('CHARGER_NTC_HARDWARE_TRANSITIONS_VERIFIED', len(results))


if __name__ == '__main__':
    main()
