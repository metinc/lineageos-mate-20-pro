#!/usr/bin/env python3
"""Execute actual PM startup scripts against isolated files and Android commands."""
import hashlib
import argparse
import ast
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BOOT = '12345678-1234-1234-1234-123456789abc'


def run(case, native=False):
    with tempfile.TemporaryDirectory(prefix='lya-auto-pm-') as temporary:
        root = Path(temporary)
        files = {
            'proc/sys/kernel/random/boot_id': BOOT,
            'proc/sys/kernel/tainted': '0',
            'sys/kernel/notes': 'kernel notes fixture',
            'sys/module/lya_gpu_diag_gate/parameters/armed': 'Y',
            'proc/device-tree/usb2-dwc3/hisilicon,system-sleep-cold-reentry': '',
            'proc/device-tree/ufs@ff3c0000/hisilicon,system-sleep-hibern8': '',
            'sys/module/lya_pcie_host/parameters/host_pm': 'N' if native else 'Y',
            'sys/module/lya_pcie_host/parameters/wowlan': 'Y',
            'sys/module/lya_pcie_host/parameters/station_pm': 'N',
            'sys/class/udc/ff100000.dwc3/rebind_after_suspend': '1',
            'sys/power/pm_test': 'none' if native else 'none [freezer]',
            'sys/module/suspend/parameters/pm_test_delay': '0',
            'sys/class/backlight/lya-panel/actual_brightness': '1003',
            'sys/class/net/wlan0/operstate': 'down' if case == 'retained_down' else 'up',
            'wowlan_state': 'disabled',
            'station_state': 'off',
        }
        failures = {
            'tainted': ('proc/sys/kernel/tainted', '1'),
            'unarmed': ('sys/module/lya_gpu_diag_gate/parameters/armed', 'N'),
            'host_disabled': ('sys/module/lya_pcie_host/parameters/host_pm', 'N'),
            'rebind_disabled': ('sys/class/udc/ff100000.dwc3/rebind_after_suspend', '0'),
            'dark': ('sys/class/backlight/lya-panel/actual_brightness', '0'),
            'retained_no_kernel': ('sys/module/lya_pcie_host/parameters/wowlan', 'N'),
        }
        if case in failures:
            key, value = failures[case]
            files[key] = value
        if case == 'no_ufs':
            del files['proc/device-tree/ufs@ff3c0000/hisilicon,system-sleep-hibern8']
        for name, content in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
        notes = hashlib.sha256((root / 'sys/kernel/notes').read_bytes()).hexdigest()
        name = 'ack_usb_system_pm_test_prepare.sh' if native else 'ack_android_automatic_pm_enable.sh'
        source = (ROOT / 'scripts' / name).read_text()
        source = re.sub(r'/(?:proc|sys)/', lambda match: str(root) + match[0], source)
        prelude = '''
cat() {
 if [ "$1" = "$MODEL_ROOT/sys/power/pm_test" ]; then
  value=$(command cat "$1")
  case "$value" in
   freezer) echo 'none [freezer]' ;;
   none) echo '[none] freezer' ;;
   *) echo "$value" ;;
  esac
 else command cat "$@"
 fi
}
id() { echo 0; }
getprop() {
 case "$1" in
  sys.boot_completed) [ "$MODEL_CASE" = boot_pending ] || echo 1 ;;
  vendor.hwc.drm.lya_release_sync) [ "$MODEL_CASE" = no_release_sync ] || echo 1 ;;
 esac
}
pidof() {
 [ "$MODEL_CASE" != no_services ] || return 0
 echo 123
}
input() {
 echo INPUT >> "$MODEL_ROOT/order"
 if [ "$MODEL_CASE" = taint_after_input ]; then
  echo 1 > "$MODEL_ROOT/proc/sys/kernel/tainted"
 fi
}
wm() { :; }
sleep() { echo WAIT >> "$MODEL_ROOT/order"; }
iw() {
 case "$*" in
  'phy phy0 wowlan show')
   case "$(command cat "$MODEL_ROOT/wowlan_state")" in
    any) [ "$MODEL_CASE" != retained_readback_failure ] && echo 'wake up on special any trigger' ;;
    *) echo 'WoWLAN is disabled.' ;;
   esac ;;
  'phy phy0 wowlan enable any') echo any > "$MODEL_ROOT/wowlan_state" ;;
  'phy phy0 wowlan disable') echo disabled > "$MODEL_ROOT/wowlan_state" ;;
  'dev wlan0 get power_save') echo "Power save: $(command cat "$MODEL_ROOT/station_state")" ;;
  'dev wlan0 set power_save on') echo on > "$MODEL_ROOT/station_state" ;;
  'dev wlan0 set power_save off') echo off > "$MODEL_ROOT/station_state" ;;
  *) exit 3 ;;
 esac
}
'''
        args = [BOOT if case != 'wrong_boot' else BOOT[::-1]]
        if native:
            args.append('bounded' if case == 'bounded' else 'automatic')
        else:
            args.append(notes if case != 'wrong_notes' else '0' * 64)
            if case.startswith('retained_'):
                args.append('retained-wifi')
        result = subprocess.run(['sh', '-s', '--', *args], input=prelude + source,
                                text=True, capture_output=True,
                                env={**os.environ, 'MODEL_CASE': case, 'MODEL_ROOT': str(root)},
                                timeout=10)
        pm = (root / 'sys/power/pm_test').read_text().strip()
        host = (root / 'sys/module/lya_pcie_host/parameters/host_pm').read_text().strip()
        if case in ('success', 'bounded', 'retained_success', 'retained_down'):
            assert result.returncode == 0, (case, result.stdout, result.stderr)
            assert pm == ('freezer' if native else 'none')
            assert host == ('N' if native and case == 'bounded' else 'Y')
        else:
            assert result.returncode != 0, case
            # A native missing-UFS failure may install freezer but never arm WLAN.
            assert (pm != 'none' if not native else host == 'N'), (case, pm, host)
            if not native and case not in ('taint_after_input', 'dark') and not case.startswith('retained_'):
                assert not (root / 'order').exists() or case == 'boot_pending'
        retained = case in ('retained_success', 'retained_down')
        assert (root / 'wowlan_state').read_text().strip() == ('any' if retained else 'disabled')
        assert (root / 'sys/module/lya_pcie_host/parameters/station_pm').read_text().strip() == ('Y' if retained else 'N')
        assert (root / 'station_state').read_text().strip() == ('on' if case == 'retained_success' else 'off')
        assert ('ACK_ANDROID_RETAINED_WIFI_STANDBY_ENABLED' in result.stdout) == retained
        if not native and case == 'boot_pending':
            assert (root / 'order').read_text().splitlines() == ['WAIT'] * 60


def run_signed_startup():
    source = (ROOT / 'scripts/ack_signed_system_pm_prepare.sh').read_text()
    assert '/sys/power/pm_test' not in source and '/sys/power/state' not in source
    usb = 'proc/device-tree/usb2-dwc3/hisilicon,system-sleep-cold-reentry'
    ufs = 'proc/device-tree/ufs@ff3c0000/hisilicon,system-sleep-hibern8'
    rebind_dt = 'proc/device-tree/usb2-dwc3/dwc3@ff100000/huawei,rebind-after-suspend'
    rebind = 'sys/class/udc/ff100000.dwc3/rebind_after_suspend'
    lock = 'sys/power/wake_lock'
    host = 'sys/module/lya_pcie_host/parameters/host_pm'
    for missing in (None, rebind, usb, ufs, rebind_dt):
        for value in ('0', '1'):
            with tempfile.TemporaryDirectory(prefix='lya-signed-pm-') as name:
                root = Path(name)
                fixtures = {usb: '', ufs: '', rebind_dt: '', rebind: value, lock: '', host: 'N'}
                for path, data in fixtures.items():
                    if path != missing:
                        (root / path).parent.mkdir(parents=True, exist_ok=True)
                        (root / path).write_text(data)
                script = re.sub(r'/(?:proc|sys)/', lambda m: str(root) + m[0], source)
                script = script.replace('/system/bin/toybox cat', 'cat')
                result = subprocess.run(['sh', '-s'], input=script, text=True, capture_output=True, timeout=5)
                passed = missing == rebind or (missing is None and value == '1')
                assert (result.returncode == 0) == passed, (missing, value, result.stderr)
                assert (root / lock).read_text().strip() == ('lya-signed-boot' if passed else '')
                assert (root / host).read_text().strip() == ('Y' if passed else 'N')


for case in ('success', 'wrong_boot', 'wrong_notes', 'tainted', 'unarmed',
             'no_ufs', 'host_disabled', 'rebind_disabled', 'no_release_sync',
             'boot_pending', 'no_services', 'dark', 'taint_after_input', 'retained_success',
             'retained_down', 'retained_no_kernel', 'retained_readback_failure'):
    run(case)
for case in ('success', 'bounded', 'wrong_boot', 'unarmed', 'no_ufs'):
    run(case, native=True)
run_signed_startup()
from prepare_ack_autosuspend_probe import generate
base = (ROOT / 'scripts/ack_integrated_resume_test.sh').read_bytes()
bounded, ordinary = generate(base), generate(base, ordinary=True)
assert bounded.count('echo freezer > /sys/power/pm_test') == 2
assert 'echo freezer >' not in ordinary and "'[none]'" in ordinary
assert 'held=0' in ordinary and 'cmd power set-wakelock release PARTIAL_WAKE_LOCK' in ordinary
subprocess.run(['sh', '-n'], input=ordinary, text=True, check=True)
tree = ast.parse((ROOT / 'scripts/start_android17.py').read_text())
main = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'main')
args_index = next(i for i, node in enumerate(main.body) if isinstance(node, ast.Assign)
                  and any(isinstance(target, ast.Name) and target.id == 'args' for target in node.targets))
selection = compile(ast.Module(body=main.body[:args_index+1], type_ignores=[]), '<launcher selection>', 'exec')
original_argv = sys.argv
try:
    cases = [([], True, True, 4), (['--automatic-system-pm'], True, True, 4),
             (['--no-automatic-system-pm'], False, True, 4), (['--thermal-hal'], True, True, 4),
             (['--no-thermal-hal'], True, False, 4), (['--thermal-hal-revision', '2'], True, True, 2),
             (['--retained-wifi-standby'], True, True, 4)]
    for arguments, expected_pm, expected_hal, expected_revision in cases:
        sys.argv = ['start_android17.py', *arguments]
        scope = {'argparse': argparse, 'Path': Path}
        exec(selection, scope)
        assert scope['args'].automatic_system_pm is expected_pm
        assert scope['args'].retained_wifi_standby == ('--retained-wifi-standby' in arguments)
        assert scope['args'].thermal_hal is expected_hal
        assert scope['args'].thermal_hal_revision == expected_revision
finally:
    sys.argv = original_argv
print('AUTOMATIC_PM_STARTUP_GUARDS_PASS native_preopen_android_readiness_fail_closed')
