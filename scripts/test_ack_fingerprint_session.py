#!/usr/bin/env python3
"""Verify fingerprint session readiness, routing and Gatekeeper restoration."""

import io
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import start_ack_android_radio as radio


TEMPLATE = Path(__file__).with_name('templates') / 'ack-fingerprint-framework-session.sh'
HAL_TEMPLATE = TEMPLATE.with_name('ack-fingerprint-hal-check.sh')

FIXTURE = r'''
set -eu
secondary=running
scratch=/unused
notify_state=/unused/notify_state
mounted='/system/framework/services.jar /system/bin/gatekeeperd'
framework_changed=1
brightness_changed=0
touch_irq_affinity=
touch_irq_original=
binder_ready=0
start() { printf 'start %s\n' "$1"; eval "${1}_state=running"; }
stop() { printf 'stop %s\n' "$1"; eval "${1}_state=stopped"; }
umount() { printf 'umount %s\n' "$1"; }
rm() { :; }
getprop() {
    case "$1" in
        init.svc.zygote) printf '%s\n' "$zygote_state" ;;
        init.svc.zygote_secondary) printf '%s\n' "$zygote_secondary_state" ;;
        init.svc.netd) printf '%s\n' "$netd_state" ;;
        init.svc.gatekeeperd) printf '%s\n' "$gatekeeperd_state" ;;
    esac
}
pidof() { return 1; }
service() {
    [ "$case_name:$2" != 'netd_unavailable:netd' ] || return 0
    [ "$binder_ready" = 1 ] || return 0
    printf 'Service %s: found\n' "$2"
}
sleep() {
    if [ "$1" = 1 ] && [ "$case_name" != unavailable ] && [ "$binder_ready" = 0 ]; then
        printf 'Gatekeeper registered\n'
        binder_ready=1
    fi
}
'''


def main():
    source = TEMPLATE.read_text()
    start = source.index('restore_touch_irq() {')
    end = source.index('\nbind_readonly()', start)
    cleanup_steps = [
        'stop zygote_secondary', 'stop zygote', 'stop gatekeeperd', 'stop netd',
        'umount /system/framework/services.jar', 'umount /system/bin/gatekeeperd',
        'start netd', 'start gatekeeperd',
    ]
    expected_running = [
        'Gatekeeper registered', 'start zygote', 'start zygote_secondary',
    ]
    for case_name, signal, exit_code, after_cleanup in (
        ('normal', 'exit 0', 0, expected_running),
        ('disconnected', 'kill -HUP $$', 1, expected_running),
        ('unavailable', 'exit 0', 1, []),
        ('netd_unavailable', 'exit 0', 1, ['Gatekeeper registered']),
    ):
        script = f'case_name={case_name}\n' + FIXTURE + source[start:end] + signal + '\n'
        result = subprocess.run(['sh', '-s'], input=script, capture_output=True, text=True, timeout=5)
        assert result.returncode == exit_code, (case_name, result)
        assert result.stdout.splitlines() == cleanup_steps + after_cleanup, (case_name, result.stdout)
    print('Fingerprint session cleanup and service readiness passed.')

    output = io.BytesIO()
    observations = [
        subprocess.CompletedProcess([], 0, b'running\nready\n', b''),
        subprocess.CompletedProcess([], 255, b'', b'device offline'),
        subprocess.TimeoutExpired('adb', 8),
        subprocess.CompletedProcess([], 0, b'running\nafter wake\n', b''),
        subprocess.CompletedProcess([], 0, b'0\nfinished\n', b''),
    ]
    with (patch.object(radio, 'run', side_effect=observations) as adb,
          patch.object(radio, 'sys', SimpleNamespace(stdout=SimpleNamespace(buffer=output))),
          patch.object(radio.time, 'sleep')):
        assert radio.follow_detached_framework('/dev/test', 'boot-id', 30) == 0
        assert [call.args[0][-1] for call in adb.call_args_list] == ['1', '7', '7', '7', '18']
    assert output.getvalue() == b'ready\nafter wake\nfinished\n'
    observations = [
        subprocess.CompletedProcess([], 0, b'running\nACK_FRAMEWORK_FINGERPRINT_', b''),
        subprocess.CompletedProcess([], 0, b'running\nSESSION_READY\n', b''),
    ]
    with (patch.object(radio, 'run', side_effect=observations) as adb,
          patch.object(radio, 'sys', SimpleNamespace(stdout=SimpleNamespace(buffer=io.BytesIO()))),
          patch.object(radio.time, 'sleep')):
        assert radio.follow_detached_framework('/dev/test', 'boot-id', 30, until_ready=True) is None
        assert adb.call_count == 2
    report = {'boot_id': 'boot-id', 'return_watchdog': {
        'watchdog_sha256': 'a' * 64, 'watchdog_seconds': 2400, 'rtc_clock': 'CLOCK_BOOTTIME_ALARM'}}
    with patch.object(radio, 'run') as adb:
        assert radio.verified_return_window(report) == 2400
        assert adb.call_args.args[0][-3:] == ['boot-id', 'a' * 64, '2400']
        subprocess.run(['sh', '-n'], input=adb.call_args.kwargs['input'], check=True)
        report['return_watchdog']['rtc_clock'] = 'CLOCK_BOOTTIME'
        try:
            radio.verified_return_window(report)
        except RuntimeError:
            pass
        else:
            raise AssertionError('A watchdog without an RTC was accepted')
        assert adb.call_count == 1
    with patch.object(radio, 'run', return_value=subprocess.CompletedProcess([], 74, b'', b'')) as adb:
        try:
            radio.follow_detached_framework('/dev/test', 'boot-id', 30)
        except RuntimeError as error:
            assert str(error) == 'Fingerprint session stopped without recording cleanup'
        else:
            raise AssertionError('Missing detached cleanup accepted')
        subprocess.run(['sh', '-n'], input=adb.call_args.kwargs['input'], check=True)
    print('The detached fingerprint observer recovered its log position after USB loss.')

    with TemporaryDirectory() as directory:
        root = Path(directory)
        irq = root / 'proc/irq/32'
        irq.mkdir(parents=True)
        cpu = root / 'cpu/cpu1'
        cpu.mkdir(parents=True)
        affinity = irq / 'smp_affinity_list'
        for online, hwirq, effective, success in (
            (1, 346, 1, True), (0, 346, 0, False),
            (1, 345, 1, False), (1, 346, 0, False),
        ):
            (root / 'proc/interrupts').write_text(f' 32: 10 0 GICv3 {hwirq} Level fdf0b000.i2c\nErr: 0\n')
            (cpu / 'online').write_text(f'{online}\n')
            affinity.write_text('0-7\n')
            (irq / 'effective_affinity_list').write_text(f'{effective}\n')
            command = r'''
if route_touch_irq "$1" "$2"; then
    test "$(cat "$1/irq/32/smp_affinity_list")" = 1
    exit 0
fi
exit 2
'''
            script = 'case_name=normal\n' + FIXTURE + source[start:end] + command
            result = subprocess.run(['sh', '-s', '--', str(root / 'proc'), str(root / 'cpu')],
                                    input=script, capture_output=True, text=True, timeout=5)
            assert result.returncode == (0 if success else 2), result
            assert affinity.read_text() == '0-7\n'
    print('Fingerprint I2C7 routing and restoration passed all four cases.')

    display_start = source.index('input keyevent KEYCODE_WAKEUP')
    display_end = source.index('\nquiet_session=0', display_start)
    display_fixture = r'''
set -eu
scratch=$1
case_name=$2
iteration=0
input() { test "$*" = 'keyevent KEYCODE_WAKEUP'; }
sleep() { iteration=$((iteration + 1)); }
getprop() {
    if [ "$case_name" = bootanim ] || [ "$iteration" -lt 1 ]; then
        echo running
    else
        echo stopped
    fi
}
dumpsys() {
    if [ "$case_name" = undrawn ] || [ "$iteration" -lt 2 ]; then
        echo 'mWindowManagerDrawComplete=false'
    else
        echo 'mWindowManagerDrawComplete=true'
    fi
}
timeout() {
    test "$*" = '5 screencap -p'
    test "$iteration" -ge 2
    if [ "$case_name" != empty ]; then
        printf 'test frame'
    fi
}
'''
    with TemporaryDirectory() as directory:
        for case_name, expected in (('ready', 0), ('bootanim', 1), ('undrawn', 1), ('empty', 1)):
            result = subprocess.run(
                ['sh', '-s', '--', directory, case_name],
                input=display_fixture + source[display_start:display_end],
                capture_output=True, text=True, timeout=5,
            )
            assert result.returncode == expected, (case_name, result)
    print('Fingerprint display readiness passed all four cases.')

    hardware_end = source.index('\necho ACK_FRAMEWORK_FINGERPRINT_SESSION_READY', display_end)
    hardware_fixture = r'''
set -eu
stock=$1
notify_state=$stock/notify
backlight=$stock/backlight
route_touch_irq() { echo 'routed'; }
awk() { echo 'irq'; }
sleep() { echo "slept $1"; }
'''
    with TemporaryDirectory() as directory:
        stock = Path(directory)
        (stock / 'notify').write_text('test notification\n')
        (stock / 'backlight').write_text('off\n')
        script = hardware_fixture + source[display_end:hardware_end] + '\nwait_for_fingerprint_test 5\n'
        command = ['sh', '-s', '--', directory]
        normal = subprocess.check_output(command, input=script, text=True, timeout=5)
        assert normal.splitlines().count('slept 1') == 5, normal
        assert 'routed' in normal and 'Fingerprint hardware' in normal, normal
        (stock / 'quiet-session').touch()
        quiet = subprocess.check_output(command, input=script, text=True, timeout=5)
        assert quiet == 'slept 5\n', quiet
    print('Quiet fingerprint sessions skip IRQ routing and hardware polling.')

    hal = HAL_TEMPLATE.read_text()
    start = hal.index('\nfirmware_log=')
    end = hal.index('\n# Keep secure entries', start)
    registration = hal[start:end].lstrip('\n').split('\n', 1)[1]
    with TemporaryDirectory() as directory:
        stock = Path(directory)
        firmware_log = stock / 'firmware_log'
        firmware_log.touch()
        script = (
            'set -eu\nstock=$1\nfirmware_log=$stock/firmware_log\n'
            'head() { touch "$stock/read-attempt"; return 1; }\n'
            + registration
        )
        command = ['sh', '-s', '--', directory]
        (stock / 'quiet-session').touch()
        quiet = subprocess.check_output(command, input=script, text=True, timeout=5)
        assert quiet == '' and firmware_log.read_bytes() == b'', quiet
        assert not (stock / 'read-attempt').exists()
        (stock / 'quiet-session').unlink()
        normal = subprocess.check_output(command, input=script, text=True, timeout=5)
        assert normal == 'TrustedCore firmware capture is active.\n', normal
        assert (stock / 'read-attempt').is_file()
        assert firmware_log.read_bytes() == b'1\n'
    print('Quiet fingerprint startup leaves the TrustedCore firmware log unregistered.')

    grace = source[source.index('# Settings hosts credential confirmation'):]
    grace_fixture = r'''
set -eu
stock=$1
dumpsys() { cat "$stock/window-displays"; }
wait_for_fingerprint_test() { echo "$1"; }
'''
    cases = (
        ('locked', 'mCurrentFocus=Window{984890f u0 NotificationShade}\n'
         'mFocusedApp=ActivityRecord{95680250 u0 com.android.settings/.FallbackHome t6}', False),
        ('fallback-window', 'mCurrentFocus=Window{984890f u0 '
         'com.android.settings/com.android.settings.FallbackHome}', False),
        ('enroll', 'mCurrentFocus=null\n'
         'mFocusedApp=ActivityRecord{95680250 u0 com.android.settings/'
         '.biometrics.fingerprint.FingerprintEnrollEnrolling t6}', True),
        ('credential', 'mCurrentFocus=Window{984890f u0 com.android.settings/'
         'com.android.settings.password.ConfirmLockPattern}', True),
    )
    with TemporaryDirectory() as directory:
        for case_name, displays, expected_grace in cases:
            (Path(directory) / 'window-displays').write_text(displays + '\n')
            result = subprocess.run(['sh', '-s', '--', directory],
                                    input=grace_fixture + grace, capture_output=True,
                                    text=True, timeout=5, check=True)
            assert result.stdout.splitlines().count('10') == (12 if expected_grace else 0), (
                case_name, result.stdout)
    print('Fingerprint Settings grace period passed all four cases.')


if __name__ == '__main__':
    main()
