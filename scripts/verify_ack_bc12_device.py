#!/usr/bin/env python3
"""Capture boot-only BC1.2 observation and unchanged USB charge limits on Android."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

from verify_ack_ufs_resources_device import build_id

ROOT = Path(__file__).resolve().parents[1]
SERIAL = 'LYA-ACK-ANDROID17'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def shell(script):
    return subprocess.run(['adb', '-s', SERIAL, 'shell', '-T', '/system/bin/nsenter',
                           '-t', '1', '-m', '--', '/system/bin/sh'], input=script,
                          text=True, capture_output=True, check=True, timeout=90).stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--device-report', type=Path, required=True)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--work-dir', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--expected-data-source', choices=('SDP', 'CDP'), required=True)
    args = parser.parse_args()
    assert not args.work_dir.exists(), 'Preserve evidence: use a fresh work directory'
    args.work_dir.mkdir(parents=True)
    trial = json.loads(args.device_report.read_text())
    assert trial['status'] == 'handoff_and_diagnostic_profile_verified'
    manifest = json.loads(args.manifest.read_text())
    assert manifest['image_sha256'] == trial['kernel_sha256']
    assert manifest['unified_inputs']['display']['usb_bc12_diagnostic']
    for name, digest in manifest['unified_inputs']['display']['inputs'].items():
        assert sha(ROOT/name) == digest, name
    assert shell('id -u').strip() == '0'
    assert shell('cat /proc/sys/kernel/random/boot_id').strip() == trial['boot_id']
    notes = subprocess.run(['adb', '-s', SERIAL, 'exec-out', 'cat', '/sys/kernel/notes'],
                           capture_output=True, check=True, timeout=20).stdout
    assert build_id(notes) == trial['kernel_build_id']
    (args.work_dir/'kernel-notes.bin').write_bytes(notes)
    dmesg = shell('dmesg')
    (args.work_dir/'dmesg.txt').write_text(dmesg)
    records = re.findall(r'\[\s*([\d.]+)\].*initial_bc12=(\d+) result=(-?\d+) diagnostic=1 allowance_unchanged=1', dmesg)
    success = [(float(t), int(kind)) for t, kind, result in records if int(result) == 0]
    expected = {'SDP': 1, 'CDP': 2}[args.expected_data_source]
    assert len(success) == 1 and success[0][1] == expected, records
    # Failed provider deferral is allowed before the single clean detection;
    # every other detector error needs investigation rather than acceptance.
    assert all(int(result) in (0, -517) for _, _, result in records), records
    assert shell('getprop sys.boot_completed').strip() == '1'
    assert 'hisilicon,initial-bc12-diagnostic' in shell('ls /proc/device-tree/usb2-dwc3/')
    shell('test ! -e /sys/bus/platform/devices/battery-power/diagnostic_charge_temperature')
    sample = shell('cat /sys/bus/platform/devices/battery-power/sample').strip()
    config = shell('cat /sys/bus/i2c/devices/1-006b/configuration').strip()
    data = dict(re.findall(r'(\w+)=(-?\d+)', sample))
    assert all(data[k] == '1' for k in ('valid', 'online', 'control_enabled', 'monitor_awake')), sample
    assert data['control_faulted'] == '0' and data['control_current_ma'] == '400', sample
    assert all(v in config for v in ('revision=0x0200', 'input_code=2', 'charge_enabled=1',
                                      'charge_ma=400', 'voltage_mv=4400', 'watchdog_code=2', 'hiz=0')), config
    details = shell('set -e\ngetprop sys.usb.state\ncat /sys/class/power_supply/lya-usb/online\n'
                    'cat /sys/class/power_supply/lya-usb/input_current_limit\n'
                    'cat /sys/class/power_supply/lya-battery/temp\n'
                    'cat /sys/bus/platform/devices/lya-gpu-power/thermal_state\n'
                    'cat /sys/devices/system/cpu/online\ndumpsys battery\n'
                    'sha256sum /dev/block/sdd40 /dev/block/sdd42\n')
    assert 'adb' in details.splitlines()[0]
    assert details.splitlines()[1:3] == ['1', '470000'], details
    assert 'enabled=1 faulted=0' in details and '\n0-7\n' in details
    assert '8a541816a60aa78303e3351284b20371c2662b997d2be3dd24ddd6e043248689  /dev/block/sdd40' in details
    assert '47f221caf4cab1a2dfbe9fd77a22a5545735fd46a0564631eae9cb1a291fbf25  /dev/block/sdd42' in details
    assert shell('cat /proc/sys/kernel/tainted').strip() == '0'
    assert shell('cat /proc/sys/kernel/random/boot_id').strip() == trial['boot_id']
    (args.work_dir/'charger.txt').write_text(sample+'\n'+config+'\n')
    (args.work_dir/'android-and-recovery.txt').write_text(details)
    report = {'status': 'cold_bc12_data_source_observed_and_android_charge_limits_preserved',
              'boot_id': trial['boot_id'], 'kernel_build_id': trial['kernel_build_id'],
              'kernel_sha256': trial['kernel_sha256'], 'observed_initial_source': args.expected_data_source,
              'detection_kernel_seconds': success[0][0], 'records': records,
              'presence_provider': 'independent Hi6421V700 STATUS0 through existing Coul owner',
              'diagnostic_only': True, 'source_allowance_raised_by_detector': False,
              'cleanup_readback_required_before_enumeration': True,
              'charger_sample': sample, 'charger_configuration': config, 'taint': 0,
              'limitations': ['Boot-only observation; not runtime source acceptance.',
                              'No DCP charging, VDP_SRC lifetime or physical unplug/replug tested.',
                              'No claim of charging while suspended or visible UI behavior.'],
              'inputs': {str(p.resolve().relative_to(ROOT)): sha(p) for p in
                         [Path(__file__).resolve(), args.device_report, args.manifest]},
              'evidence': {str(p.resolve().relative_to(ROOT)): sha(p) for p in sorted(args.work_dir.iterdir())}}
    args.output.write_text(json.dumps(report, indent=2)+'\n')
    print('ACK_USB_BC12_COLD_DEVICE_PASS', args.expected_data_source, trial['kernel_build_id'])


if __name__ == '__main__':
    main()
