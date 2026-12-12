#!/usr/bin/env python3
"""Apply the explicit ACK Android17 diagnostic profile to one verified boot.

Sets the two ART first-boot filters before waiting for writable data. The
AF_KEY probe is transferred inside PID1's namespace, not adbd's bootstrap
namespace. This neither reboots the phone nor establishes a completed UI boot.
"""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import time

from verify_ack_ufs_resources_device import build_id

ROOT = Path(__file__).resolve().parents[1]
ADB = ['adb', '-s', 'LYA-ACK-ANDROID17']


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def save_report(report, data):
    temporary = report.with_suffix('.tmp')
    with temporary.open('w') as stream:
        stream.write(json.dumps(data, indent=2) + '\n')
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--device-report', type=Path, required=True)
    parser.add_argument('--work-dir', type=Path, required=True)
    parser.add_argument('--clear-perfetto-vm-relay', action='store_true')
    parser.add_argument('--quiet-runtime', action='store_true',
                        help='Stop optional diagnostic recording and verbose kernel logs after startup')
    parser.add_argument('--huawei-egl', action='store_true',
                        help='Use full HWUI updates with the guarded Huawei EGL profile')
    parser.add_argument('--usb-rebind-after-suspend', action='store_true',
                        help='Opt in to FunctionFS-owned reconnect after cold USB system sleep')
    parser.add_argument('--automatic-system-suspend', action='store_true',
                        help='Release startup freezer after matched USB/WLAN and Android readiness')
    parser.add_argument('--retained-wifi-standby', action='store_true',
                        help='Arm the guarded single-station WoWLAN profile')
    parser.add_argument('--touch-ui-test-profile', action='store_true',
                        help='Opt in to long screen-on time and Play Store stop in RAM userdata')
    parser.add_argument('--touch-ui-test-profile-only', action='store_true',
                        help='Retry only the UI profile on a freshly identity-verified boot')
    parser.add_argument('--legacy-app-attach', action='store_true',
                        help='Opt in to the source-supported AOSP legacy app-attachment ordering in RAM userdata')
    parser.add_argument('--app-zygote-preload-timeout-ms', type=int,
                        choices=(15000, 60000, 180000, 300000), default=300000)
    args = parser.parse_args()
    if args.automatic_system_suspend and not args.usb_rebind_after_suspend:
        parser.error('Automatic suspend requires the matched USB reconnect policy')
    if args.retained_wifi_standby and not args.automatic_system_suspend:
        parser.error('Retained Wi-Fi standby requires automatic suspend')
    if args.quiet_runtime and args.touch_ui_test_profile_only:
        parser.error('The UI-only retry skips runtime configuration')
    assert not args.touch_ui_test_profile_only or args.touch_ui_test_profile
    assert not args.legacy_app_attach or args.touch_ui_test_profile
    report, out = args.device_report.resolve(), args.work_dir.resolve()
    assert report.is_relative_to(ROOT / 'reports') and out.is_relative_to(ROOT / 'work')
    out.mkdir(parents=True, exist_ok=True)
    d = json.loads(report.read_text())
    if args.huawei_egl and not d.get('kbase_android_profile'):
        parser.error('--huawei-egl requires the matched Mali vendor and handoff')
    boot = d['boot_id']
    assert re.fullmatch(r'[0-9a-f-]{36}', boot)
    guard = ('set -eu\n[ "$(id -u)" = 0 ]\n'
             f'[ "$(cat /proc/sys/kernel/random/boot_id)" = {boot} ]\n'
             '[ "$(getprop ro.build.version.sdk)" = 37 ]\n')

    def shell(script, namespace=False, timeout=20):
        command = ['/system/bin/sh']
        if namespace:
            command = ['/system/bin/nsenter', '-t', '1', '-m', '--'] + command
        return subprocess.run(ADB + ['shell', '-T'] + command,
                              input=guard + script, text=True,
                              capture_output=True, timeout=timeout)

    subprocess.run(ADB + ['wait-for-device'], check=True, timeout=600)
    # Identity must be proved before properties or files are changed.
    p = shell('uname -r\ncat /proc/uptime\ngetenforce\n')
    assert p.returncode == 0 and p.stdout.startswith('6.18.'), (p.stdout, p.stderr)
    identity = p.stdout
    notes = subprocess.run(ADB + ['exec-out', '/system/bin/cat', '/sys/kernel/notes'],
                           capture_output=True, check=True, timeout=15).stdout
    assert build_id(notes) == d['kernel_build_id']
    if args.touch_ui_test_profile_only:
        from ack_touch_ui_profile import apply
        profile = apply(shell, out, legacy_app_attach=args.legacy_app_attach)
        profile['runner'] = {'path': str(Path(__file__).resolve().relative_to(ROOT)), 'sha256': sha(Path(__file__))}
        d = json.loads(report.read_text())
        assert d['boot_id'] == boot
        d.setdefault('touch_ui_test_profile_retries', []).append(profile)
        save_report(report, d)
        assert profile['all_actions_succeeded'], 'UI profile incomplete; results saved'
        print('ACK_TOUCH_UI_PROFILE_RETRY_DEVICE_VERIFIED')
        return

    # Do this before any namespace/data wait so a slow upload cannot trigger
    # the full cold first-boot dexopt batch.
    # User-approved development mode: do this as early as this authenticated
    # post-handoff profile runs, while preserving SELinux audit messages.
    script = '''setenforce 0
[ "$(getenforce)" = Permissive ]
echo ACK_SELINUX_PERMISSIVE_VERIFIED
'''
    if args.huawei_egl:
        script += '''[ "$(readlink /sys/bus/platform/devices/e82c0000.gpu/driver)" = ../../../bus/platform/drivers/mali ]
[ -c /dev/mali0 ]
chcon u:object_r:gpu_device:s0 /dev/mali0
ls -Z /dev/mali0 | grep -q '^u:object_r:gpu_device:s0 '
setprop debug.hwui.use_partial_updates false
[ "$(getprop debug.hwui.use_partial_updates)" = false ]
echo ACK_HUAWEI_EGL_FULL_UPDATES_VERIFIED
'''
    script += '[ "$(getprop ro.hw_timeout_multiplier)" = 5 ]\n'
    heap = {'heapstartsize': '8m', 'heapgrowthlimit': '192m', 'heapsize': '512m',
            'heaptargetutilization': '0.6', 'heapminfree': '8m', 'heapmaxfree': '16m'}
    for key, value in heap.items():
        name = 'dalvik.vm.' + key
        script += f'[ "$(getprop {name})" = {value} ]\nprintf "{name}="; getprop {name}\n'
    script += '''setprop pm.dexopt.first-boot skip
setprop dalvik.vm.systemuicompilerfilter skip
[ "$(getprop pm.dexopt.first-boot)" = skip ]
[ "$(getprop dalvik.vm.systemuicompilerfilter)" = skip ]
echo ACK_ART_BRINGUP_PROFILE_VERIFIED
'''
    selector = ROOT / 'scripts/ack_select_display_node.sh'
    script += selector.read_text() + '''
display_node=$(lya_select_display_node /sys/class/drm /dev/dri)
display_card=${display_node##*/}
[ -c "$display_node" ]
devnums=$(cat "/sys/class/drm/$display_card/dev")
case "$devnums" in *[!0-9:]*|:*|*:) exit 1 ;; esac
major=${devnums%:*}; minor=${devnums#*:}
[ "$(stat -c %t:%T "$display_node")" = "$(printf '%x:%x' "$major" "$minor")" ]
# App-local minigbm opens the display card. SELinux and ioctl policy still apply.
chmod 0666 "$display_node"
[ "$(stat -c %a "$display_node")" = 666 ]
printf 'ACK_PRIMARY_DRM_NODE=%s\\n' "$display_node"
echo ACK_PRIMARY_DRM_APP_IMPORT_ACCESS_VERIFIED
'''
    if args.clear_perfetto_vm_relay:
        script += '''relay=$(getprop traced.relay_producer_port)
printf 'old_perfetto_relay=%s\n' "$relay"
case "$relay" in
    vsock://-1:2010) setprop traced.relay_producer_port '' ;;
    '') ;;
    *) echo UNEXPECTED_PERFETTO_RELAY; exit 78 ;;
esac
[ -z "$(getprop traced.relay_producer_port)" ]
echo ACK_OPTIONAL_VM_RELAY_ABSENT
'''
    if args.usb_rebind_after_suspend:
        script += '''[ "$(getprop sys.usb.configfs)" = 1 ]
[ "$(getprop sys.usb.controller)" = ff100000.dwc3 ]
echo 1 > /sys/class/udc/ff100000.dwc3/rebind_after_suspend
[ "$(cat /sys/class/udc/ff100000.dwc3/rebind_after_suspend)" = 1 ]
echo ACK_USB_REBIND_AFTER_SUSPEND_ENABLED
'''
    p = shell(script)
    log = out / 'maintained-bringup-profile.txt'
    log.write_text(identity + p.stdout + p.stderr)
    assert p.returncode == 0, (p.stdout, p.stderr)
    node_match = re.search(r'^ACK_PRIMARY_DRM_NODE=(/dev/dri/card[0-9]+)$', p.stdout, re.MULTILINE)
    assert node_match, p.stdout
    display_node = node_match.group(1)

    # A write test also checks the mount is writable; root access(2) alone is
    # insufficient evidence that the correct /data namespace is available.
    ready = '''[ -d /data/local/tmp ]
t=$(mktemp /data/local/tmp/lya-profile-ready.XXXXXX)
printf ready > "$t"
rm "$t"
echo ACK_PID1_DATA_WRITABLE
'''
    deadline = time.monotonic() + 240
    while True:
        p = shell(ready, namespace=True)
        if p.returncode == 0 and 'ACK_PID1_DATA_WRITABLE' in p.stdout:
            break
        if time.monotonic() >= deadline:
            raise RuntimeError('PID1 writable /data was not observed: ' + p.stderr)
        time.sleep(2)

    probe_report = ROOT / 'reports/kernel-ack-net-key-probe-build.json'
    probe = json.loads(probe_report.read_text())
    for name, digest in probe['inputs'].items():
        assert sha(ROOT / name) == digest, name
    binary = ROOT / probe['binary']['path']
    digest = probe['binary']['sha256']
    assert sha(binary) == digest
    remote = '/data/local/tmp/lya-net-key-probe'
    writer = guard + f'umask 077\ncat > {remote}\n'
    command = '/system/bin/nsenter -t 1 -m -- /system/bin/sh -c ' + shlex.quote(writer)
    p = subprocess.run(ADB + ['shell', '-T', command], input=binary.read_bytes(),
                       capture_output=True, timeout=20)
    assert p.returncode == 0, p.stderr
    script = f'''[ "$(sha256sum {remote} | cut -d ' ' -f 1)" = {digest} ]
chmod 0755 {remote}
set +e
{remote} rejected-argument
rc=$?
set -e
[ "$rc" = 125 ]
echo AF_KEY_PROBE_ARGC_GATE_VERIFIED
{remote}
echo ACK_AF_KEY_RCU_SOCKET_PROBE_VERIFIED
cat /proc/uptime
'''
    p = shell(script, namespace=True)
    with log.open('a') as stream:
        stream.write(p.stdout + p.stderr)
        stream.flush()
        os.fsync(stream.fileno())
    assert p.returncode == 0 and 'AF_KEY_RCU_SOCKET_CLOSE_OK' in p.stdout, (p.stdout, p.stderr)
    # ActivityManager is published well before asynchronous WebView preloading.
    # This standard AOSP command avoids the fixed 15s cold-preload deadline.
    deadline = time.monotonic() + 900
    preload = (f'cmd activity set-app-zygote-preload-timeout '
               f'{args.app_zygote_preload_timeout_ms}\n'
               'pidof system_server\ncat /proc/uptime\n')
    while True:
        p = shell(preload, namespace=True)
        if p.returncode == 0:
            break
        if time.monotonic() >= deadline:
            raise RuntimeError('ActivityManager preload-timeout command failed: ' + p.stderr)
        time.sleep(2)
    with log.open('a') as stream:
        stream.write('ACK_APP_ZYGOTE_PRELOAD_TIMEOUT_MS=' + str(args.app_zygote_preload_timeout_ms) + '\n')
        stream.write(p.stdout + p.stderr)
        stream.flush()
        os.fsync(stream.fileno())
    touch_profile = None
    if args.touch_ui_test_profile:
        from ack_touch_ui_profile import apply
        touch_profile = apply(shell, out, legacy_app_attach=args.legacy_app_attach)
    automatic_pm = None
    if args.automatic_system_suspend:
        helper = ROOT / 'scripts/ack_android_automatic_pm_enable.sh'
        profile = ' retained-wifi' if args.retained_wifi_standby else ''
        script = f'set -- {boot} {hashlib.sha256(notes).hexdigest()}{profile}\n' + helper.read_text()
        p = shell(script, namespace=True, timeout=100)
        evidence = out / 'automatic-system-pm.txt'
        evidence.write_text(p.stdout + p.stderr)
        if p.returncode or 'ACK_ANDROID_AUTOMATIC_SYSTEM_PM_ENABLED' not in p.stdout:
            raise RuntimeError('Automatic PM startup failed; inspect ' + str(evidence))
        retained_wifi = 'ACK_ANDROID_RETAINED_WIFI_STANDBY_ENABLED' in p.stdout
        if retained_wifi != args.retained_wifi_standby:
            raise RuntimeError('Retained Wi-Fi standby state differs from startup selection')
        automatic_pm = {'enabled': True, 'retained_wifi_standby': retained_wifi, 'helper_sha256': sha(helper),
                        'evidence': {'path': str(evidence.relative_to(ROOT)), 'sha256': sha(evidence)}}
    quiet_runtime = None
    if args.quiet_runtime:
        helper = ROOT / 'scripts/ack_android_quiet_runtime.sh'
        script = f'set -- {boot} {hashlib.sha256(notes).hexdigest()}\n' + helper.read_text()
        p = shell(script, namespace=True, timeout=90)
        evidence = out / 'quiet-runtime.txt'
        evidence.write_text(p.stdout + p.stderr)
        if p.returncode or 'ACK_ANDROID_QUIET_RUNTIME_VERIFIED' not in p.stdout:
            raise RuntimeError('Quiet runtime configuration failed; inspect ' + str(evidence))
        quiet_runtime = {'helper_sha256': sha(helper),
                         'evidence': {'path': str(evidence.relative_to(ROOT)), 'sha256': sha(evidence)}}
    d = json.loads(report.read_text())
    assert d['boot_id'] == boot
    d['maintained_bringup_profile'] = {
        'applied_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'builder': {'path': str(Path(__file__).resolve().relative_to(ROOT)), 'sha256': sha(Path(__file__))},
        'evidence': {'path': str(log.relative_to(ROOT)), 'sha256': sha(log)},
        'net_key_probe_build_report_sha256': sha(probe_report),
        'optional_perfetto_vm_relay_cleared_or_absent': args.clear_perfetto_vm_relay,
        'usb_rebind_after_suspend': args.usb_rebind_after_suspend,
        'automatic_system_suspend': automatic_pm,
        'quiet_runtime': quiet_runtime,
        'selinux_mode': 'Permissive',
        'kernel_build_id_verified': True,
        'net_key_probe_passed': True,
        'primary_drm_app_import_mode': '0666',
        'primary_drm_node': display_node,
        'display_node_selector_sha256': sha(selector),
        'app_zygote_preload_timeout_ms': args.app_zygote_preload_timeout_ms,
        'does_not_prove_android_ui': True,
        'touch_ui_test_profile': touch_profile,
    }
    save_report(report, d)
    if touch_profile is not None and not touch_profile['all_actions_succeeded']:
        raise RuntimeError('UI-test profile incomplete; partial results saved in device report')
    print('ACK_MAINTAINED_BRINGUP_PROFILE_DEVICE_VERIFIED')


if __name__ == '__main__':
    main()
