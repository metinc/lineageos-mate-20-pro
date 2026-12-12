#!/usr/bin/env python3
"""Bounded CPU thermal policy test using explicit diagnostic emulation.

Real sensor guards are never bypassed. Emulation does not test sensor accuracy,
real overheating, charger NTC policy or GPU frequency cooling.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shlex
import subprocess
import time

from verify_ack_ufs_resources_device import build_id

ROOT = Path(__file__).resolve().parents[1]
SERIAL = 'LYA-ACK-ANDROID17'


def shell(command):
    return subprocess.run(['adb', '-s', SERIAL, 'shell', '-T', command],
                          check=True, capture_output=True, text=True, timeout=20).stdout.strip()


def framework(command):
    return subprocess.run(['adb', '-s', SERIAL, 'shell', '-T', '/system/bin/nsenter',
                           '-t', '1', '-m', '--', '/system/bin/sh'],
                          input=command+'\n', check=True, capture_output=True,
                          text=True, timeout=20).stdout.strip()


def read(path):
    return shell('cat '+shlex.quote(path))


def write(path, value):
    shell('printf %s '+shlex.quote(str(value))+' > '+shlex.quote(path))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--device-report', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    expected = json.loads(args.device_report.read_text())
    assert shell('id -u') == '0'
    assert read('/proc/sys/kernel/random/boot_id') == expected['boot_id']
    notes = subprocess.run(['adb', '-s', SERIAL, 'exec-out', 'cat', '/sys/kernel/notes'],
                           capture_output=True, check=True, timeout=20).stdout
    assert build_id(notes) == expected['kernel_build_id']
    assert read('/proc/sys/kernel/tainted') == '0'
    zones = {}
    for path in shell('echo /sys/class/thermal/thermal_zone*').split():
        name = read(path+'/type')
        assert name not in zones
        zones[name] = path
    # POWER_SUPPLY_THERMAL also exposes its own observation-only battery zone.
    assert set(zones) == {'lya-battery', 'cluster0', 'cluster1', 'gpu', 'battery'}, zones
    del zones['lya-battery']
    for name, path in zones.items():
        temperature = int(read(path+'/temp'))
        assert 0 < temperature < (38000 if name == 'battery' else 60000)
    cpus = ['/sys/devices/system/cpu/cpufreq/policy'+str(i) for i in (0, 4, 6)]
    governors = {p: read(p+'/scaling_governor') for p in cpus}
    awake = framework('settings get global stay_on_while_plugged_in')
    events = []

    def snapshot(label):
        data = {'label': label, 'policies': {}, 'cooling': {}}
        for p in cpus:
            data['policies'][p.rsplit('/', 1)[1]] = {
                f: int(read(p+'/'+f)) for f in ('scaling_max_freq', 'cpuinfo_cur_freq')}
        for path in shell('echo /sys/class/thermal/cooling_device*').split():
            data['cooling'][read(path+'/type')] = {
                f: int(read(path+'/'+f)) for f in ('cur_state', 'max_state')}
        assert len(data['cooling']) == 3, data
        data['real_battery'] = read('/sys/bus/platform/devices/battery-power/sample')
        assert 'valid=1 ' in data['real_battery'] and 'control_faulted=0 ' in data['real_battery']
        assert read('/proc/sys/kernel/tainted') == '0'
        events.append(data)
        args.output.write_text(json.dumps({'status': 'in_progress', 'events': events}, indent=2)+'\n')
        return data['policies']

    def loaded_snapshot(label):
        # One bounded worker per frequency policy; do not heat the phone to
        # cross a real trip. Capture vote readback while these workers run.
        command = "for mask in 01 10 40; do timeout 8 taskset $mask sh -c 'while :; do :; done' & done; wait; true"
        worker = subprocess.Popen(['adb', '-s', SERIAL, 'shell', '-T', command],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            time.sleep(1)
            result = snapshot(label)
        finally:
            stdout, stderr = worker.communicate(timeout=15)
        assert worker.returncode == 0 and not stderr, (stdout, stderr)
        return result

    try:
        framework('settings put global stay_on_while_plugged_in 7\ncmd input keyevent 224')
        for p in cpus:
            write(p+'/scaling_governor', 'performance')
        baseline = loaded_snapshot('baseline_under_bounded_cpu_load')
        for name, high, hold, low in (('cluster0', 72000, 68000, 64000),
                                      ('cluster1', 72000, 68000, 64000),
                                      ('battery', 43000, 41000, 39000)):
            path = zones[name]+'/emul_temp'
            write(path, high)
            time.sleep(3)
            capped = loaded_snapshot(name+'_emulated_hot_under_bounded_cpu_load')
            assert all(capped[p]['scaling_max_freq'] < baseline[p]['scaling_max_freq'] for p in capped)
            assert all(capped[p]['cpuinfo_cur_freq'] <= capped[p]['scaling_max_freq'] for p in capped)
            write(path, hold)
            time.sleep(2)
            held = snapshot(name+'_inside_hysteresis')
            assert all(held[p]['scaling_max_freq'] < baseline[p]['scaling_max_freq'] for p in held)
            write(path, low)
            time.sleep(2)
            recovered = snapshot(name+'_below_release')
            assert all(recovered[p]['scaling_max_freq'] == baseline[p]['scaling_max_freq'] for p in recovered)
            write(path, 0)
    finally:
        # Verify this is still the same trial before restoring its settings.
        if read('/proc/sys/kernel/random/boot_id') == expected['boot_id']:
            for path in zones.values():
                write(path+'/emul_temp', 0)
            for p, governor in governors.items():
                write(p+'/scaling_governor', governor)
            framework('settings put global stay_on_while_plugged_in '+shlex.quote(awake))
    result = {'status': 'cpu_caps_vote_readback_and_hysteresis_verified_with_emulated_temperatures',
              'boot_id': expected['boot_id'], 'kernel_build_id': expected['kernel_build_id'],
              'root_verified': True, 'taint': 0, 'real_overtemperature_tested': False,
              'charger_temperature_policy_tested': False, 'gpu_frequency_cooling_tested': False,
              'clock_readback_is_firmware_vote_not_physical_frequency': True,
              'emulation_and_settings_restored': True, 'events': events,
              'script_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    args.output.write_text(json.dumps(result, indent=2)+'\n')
    print('CPU_THERMAL_EMULATION_CAPS_HYSTERESIS_AND_RECOVERY_PASS')


if __name__ == '__main__':
    main()
