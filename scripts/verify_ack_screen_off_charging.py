#!/usr/bin/env python3
"""Bounded screen-off USB charging check without a shell wakelock."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import statistics
import subprocess
import time

from verify_ack_ufs_resources_device import build_id

ROOT = Path(__file__).resolve().parents[1]
SERIAL = 'LYA-ACK-ANDROID17'
POWER = '/sys/bus/platform/devices/battery-power'
CHARGER = '/sys/bus/i2c/devices/1-006b/configuration'


def shell(script):
    return subprocess.run(['adb', '-s', SERIAL, 'shell', '-T', '/system/bin/nsenter',
                           '-t', '1', '-m', '--', '/system/bin/sh'], input=script,
                          text=True, capture_output=True, check=True, timeout=20).stdout


def fields(line):
    return {key: int(value, 0) for key, value in re.findall(r'(\w+)=(0x[0-9a-f]+|-?\d+)', line)}


def read_state():
    text = shell(f'cat {POWER}/sample {CHARGER} '
                 '/sys/bus/platform/devices/coul-observer/sample '
                 '/sys/class/backlight/lya-panel/actual_brightness '
                 '/sys/power/suspend_stats/success /sys/power/suspend_stats/fail')
    lines = text.splitlines()
    assert len(lines) == 6, text
    return {'sample': fields(lines[0]), 'registers': fields(lines[1]),
            'coul': fields(lines[2]), 'brightness': int(lines[3]),
            'suspend_success': int(lines[4]), 'suspend_fail': int(lines[5])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--device-report', required=True, type=Path)
    parser.add_argument('--work-dir', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    args.work_dir.mkdir(parents=True, exist_ok=False)
    trial = json.loads(args.device_report.read_text())
    assert trial['status'] == 'handoff_and_diagnostic_profile_verified'
    assert shell('id -u').strip() == '0'
    assert shell('cat /proc/sys/kernel/random/boot_id').strip() == trial['boot_id']
    notes = subprocess.run(['adb', '-s', SERIAL, 'exec-out', 'cat', '/sys/kernel/notes'],
                           capture_output=True, check=True, timeout=20).stdout
    assert build_id(notes) == trial['kernel_build_id']
    assert shell('cat /proc/sys/kernel/tainted').strip() == '0'
    shell(f'test ! -e {POWER}/diagnostic_charge_temperature')
    locks = shell('cmd power set-wakelock list')
    (args.work_dir/'shell-wakelocks-before.txt').write_text(locks)
    assert 'held=true' not in locks, locks
    assert not shell('cat /sys/class/rtc/rtc0/wakealarm').strip()
    before = read_state()
    assert before['sample']['monitor_awake'] == 1
    assert before['sample']['control_faulted'] == 0
    observations = []
    try:
        # Bounded recovery alarm if the monitor unexpectedly permits suspend.
        # This does not acquire a wakelock or force a suspend request.
        shell('echo +15 > /sys/class/rtc/rtc0/wakealarm; input keyevent 223')
        start = time.monotonic()
        with (args.work_dir/'samples.jsonl').open('w') as stream:
            for i in range(46):
                observed = read_state()
                observed['elapsed_seconds'] = time.monotonic()-start
                observations.append(observed)
                stream.write(json.dumps(observed)+'\n')
                stream.flush()
                if i == 20:
                    text = shell('dumpsys power; dumpsys suspend_control_internal; '
                                 'cmd power set-wakelock list')
                    (args.work_dir/'screen-off-power.txt').write_text(text)
                    assert re.search(r'mWakefulness=(Asleep|Dozing)\b', text)
                    assert 'mHalAutoSuspendModeEnabled=true' in text
                    assert 'mHoldingWakeLockSuspendBlocker=false' in text
                    assert 'mHoldingDisplaySuspendBlocker=false' in text
                    assert 'held=true' not in text
                if i < 45:
                    time.sleep(max(0, start+i+1-time.monotonic()))
    finally:
        shell('input keyevent 224; echo 0 > /sys/class/rtc/rtc0/wakealarm')
    steady = observations[-30:]
    for observed in steady:
        sample, registers = observed['sample'], observed['registers']
        assert observed['brightness'] == 0, observed
        assert observed['suspend_success'] == before['suspend_success'], observed
        assert sample['valid'] == 1 and sample['online'] == 1 and sample['monitor_awake'] == 1
        assert sample['control_faulted'] == 0 and sample['control_current_ma'] == 400
        assert registers['voltage_mv'] == 4400 and registers['charge_enabled'] == 1
        assert registers['watchdog_code'] == 2 and registers['input_code'] == 2
    mean = statistics.mean(-item['coul']['current_out_ua'] for item in steady)
    assert mean > 20000, mean
    # Compare the actual raw counters; positive gain scale and zero current
    # offset are independently captured/checked by the matched battery build.
    first, last = observations[0]['coul'], observations[-1]['coul']
    delta = (last['cc_in_raw']-first['cc_in_raw'])-(last['cc_out_raw']-first['cc_out_raw'])
    assert delta > 0, delta
    mode = '/sys/class/power_supply/lya-battery/charge_behaviour'
    try:
        shell(f'echo inhibit-charge > {mode}')
        inhibited = read_state()
        assert inhibited['sample']['monitor_awake'] == 0
        assert inhibited['registers']['charge_enabled'] == 0
    finally:
        shell(f'echo auto > {mode}')
    deadline = time.monotonic()+8
    while True:
        restored = read_state()
        if restored['sample']['control_current_ma'] == 400:
            break
        assert time.monotonic() < deadline, restored
        time.sleep(0.2)
    assert restored['sample']['monitor_awake'] == 1
    assert shell('cat /proc/sys/kernel/tainted').strip() == '0'
    assert shell('cat /proc/sys/kernel/random/boot_id').strip() == trial['boot_id']
    after_locks = shell('cmd power set-wakelock list')
    assert 'held=true' not in after_locks
    (args.work_dir/'shell-wakelocks-after.txt').write_text(after_locks)
    report = {key: trial[key] for key in ('boot_id', 'kernel_build_id', 'kernel_sha256')}
    report.update(status='normal_build_screen_off_usb_charging_without_shell_wakelock_verified',
                  shell_wakelock_used=False, real_s2idle_charging_tested=False,
                  diagnostic_thermal_emulation=False, taint=0, samples=len(observations),
                  last30_mean_current_into_battery_ua=mean, raw_counter_net_gain=delta,
                  suspend_success_before=before['suspend_success'],
                  suspend_success_after=observations[-1]['suspend_success'],
                  inhibit_releases_monitor=True, auto_recovers_monitor_and_charging=True,
                  restored=restored, probe_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  evidence={str(p): hashlib.sha256(p.read_bytes()).hexdigest()
                            for p in args.work_dir.iterdir() if p.is_file()})
    args.output.write_text(json.dumps(report, indent=2)+'\n')
    print('SCREEN_OFF_USB_CHARGING_WITHOUT_SHELL_WAKELOCK_VERIFIED', mean)


if __name__ == '__main__':
    main()
