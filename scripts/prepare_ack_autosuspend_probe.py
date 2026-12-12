#!/usr/bin/env python3
"""Derive an Android-managed sleep check from the accepted integrated runner."""
import argparse
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE_SHA = 'c4f17bbb097540b7c4e7e0ee1b97e625e11298cb42bec824bf8200828ede8628'
PATCHES = [
    ('echo +8 > /sys/class/rtc/rtc0/wakealarm',
     'echo +15 > /sys/class/rtc/rtc0/wakealarm'),
    ('''echo SUSPEND_BEGIN_UPTIME=$(cut -d ' ' -f 1 /proc/uptime)
if echo freeze > /sys/power/state; then rc=0; else rc=$?; fi''',
     '''# Android SystemSuspend owns /sys/power/state and wakeup_count here.
# Release only this runner's framework wakelock; leave all other locks intact.
echo AUTO_SUSPEND_WAIT_UPTIME=$(cut -d ' ' -f 1 /proc/uptime)
dumpsys suspend_control_internal > "$out/suspend-before.txt"
cmd power set-wakelock release PARTIAL_WAKE_LOCK
held=0
auto_start=$(cut -d . -f 1 /proc/uptime)
complete=0
while [ "$(cut -d . -f 1 /proc/uptime)" -lt "$((auto_start+30))" ]; do
 if awk '/suspend_resume: machine_suspend\\[1\\] end/ {ok=1} END {exit !ok}' /sys/kernel/tracing/trace; then
  complete=1
  break
 fi
 sleep 0.1
done
# Prevent an additional automatic attempt while observing recovery. This is
# after the completed machine-suspend interval, never a forced wake or suspend.
cmd power set-wakelock acquire PARTIAL_WAKE_LOCK
held=1
if [ -r /sys/kernel/debug/wakeup_sources ]; then
 cat /sys/kernel/debug/wakeup_sources > "$out/wakeup-before-recovery.txt"
fi
dumpsys power > "$out/power-before-recovery.txt"
dumpsys suspend_control_internal > "$out/suspend-before-recovery.txt"
echo AUTO_MACHINE_END_OBSERVED=$complete UPTIME=$(cut -d ' ' -f 1 /proc/uptime)
[ "$complete" = 1 ]
rc=0'''),
    ('echo INTEGRATED_RESUME_TEST_PASS', 'echo ANDROID_AUTOSUSPEND_TEST_PASS'),
]


def generate(base, ordinary=False):
    if hashlib.sha256(base).hexdigest() != BASE_SHA:
        raise ValueError('Baseline changed; review automatic suspend probe')
    script = base.decode()
    for old, new in PATCHES:
        if script.count(old) != 1:
            raise ValueError('Autosuspend probe anchor is not unique')
        script = script.replace(old, new)
    if ordinary:
        old = 'case "$(cat /sys/power/pm_test)" in *\'[freezer]\'*) ;; *) exit 1 ;; esac'
        new = 'case "$(cat /sys/power/pm_test)" in *\'[none]\'*|none) ;; *) exit 1 ;; esac'
        if script.count(old) != 1 or script.count('echo freezer > /sys/power/pm_test') != 2:
            raise ValueError('Ordinary PM guard/cleanup anchors changed')
        script = script.replace(old, new).replace('echo freezer > /sys/power/pm_test',
                                                  'echo none > /sys/power/pm_test')
    if '/sys/power/state' in '\n'.join(
            line for line in script.splitlines() if not line.lstrip().startswith('#')):
        raise ValueError('Automatic probe must not access the suspend request node')
    return script


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--ordinary', action='store_true',
                        help='Require and preserve automatic PM instead of installing freezer')
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to(ROOT / 'work'):
        parser.error('Probe output must be inside ignored work/')
    script = generate((ROOT / 'scripts/ack_integrated_resume_test.sh').read_bytes(), args.ordinary)
    with output.open('x') as stream:
        stream.write(script)
    print('ACK_ANDROID_AUTOSUSPEND_PROBE', hashlib.sha256(output.read_bytes()).hexdigest())


if __name__ == '__main__':
    main()
