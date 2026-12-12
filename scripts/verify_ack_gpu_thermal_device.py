#!/usr/bin/env python3
"""Bounded GPU vote/cooling/emulation test with real GLES DMABUF readback."""
import argparse
import hashlib
import json
from pathlib import Path
import shlex
import subprocess
import time

from verify_ack_cpu_thermal_device import framework, read, shell, write
from verify_ack_ufs_resources_device import build_id

ROOT = Path(__file__).resolve().parents[1]
STATE = '/sys/bus/platform/devices/lya-gpu-power/thermal_state'
BUNDLE = '/data/local/tmp/lya-latched-gpu'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--device-report', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    expected = json.loads(args.device_report.read_text())
    assert shell('id -u') == '0'
    assert read('/proc/sys/kernel/random/boot_id') == expected['boot_id']
    notes = subprocess.run(['adb', '-s', 'LYA-ACK-ANDROID17', 'exec-out', 'cat', '/sys/kernel/notes'],
                           capture_output=True, check=True, timeout=20).stdout
    assert build_id(notes) == expected['kernel_build_id']
    assert read('/proc/sys/kernel/tainted') == '0'
    manifest_path = ROOT/'work/ack-mesa-host/gpu-diag-bundle-v1/manifest.json'
    digest = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    assert digest == 'b5aa233e442d7f51ea3f8ba8e8694c4cc4a6154469717c7b1864e7f8b5a6e32a'
    assert shell('sha256sum '+BUNDLE+'/manifest.json').split()[0] == digest
    manifest = json.loads(manifest_path.read_text())
    for name in manifest['files']:
        assert not Path(name).is_absolute() and '..' not in Path(name).parts
    actual = shell('sha256sum '+' '.join(shlex.quote(BUNDLE+'/'+p) for p in manifest['files']))
    assert {line.split()[1]: line.split()[0] for line in actual.splitlines()} == {
        BUNDLE+'/'+p: item['sha256'] for p, item in manifest['files'].items()}
    zones = {read(p+'/type'): p for p in shell('echo /sys/class/thermal/thermal_zone*').split()}
    assert {'cluster0', 'cluster1', 'gpu', 'battery'} <= zones.keys()
    for name in ('cluster0', 'cluster1', 'gpu', 'battery'):
        assert 0 < int(read(zones[name]+'/temp')) < (38000 if name == 'battery' else 60000)
    cooling = {read(p+'/type'): p for p in shell('echo /sys/class/thermal/cooling_device*').split()}
    assert 'lya-gpu-frequency' in cooling
    assert read(cooling['lya-gpu-frequency']+'/max_state') == '1'
    awake = framework('settings get global stay_on_while_plugged_in')
    events = []

    def snapshot(label, target, render=False):
        value = read(STATE)
        fields = {k: int(v) for k, v in (word.split('=') for word in value.split())}
        assert fields['enabled'] == 1 and fields['faulted'] == 0, value
        assert fields['target_khz'] == target, value
        assert 0 < fields['last_result_khz'] <= target//16000*16000, value
        event = {'label': label, 'gpu': fields}
        if render:
            command = 'LD_LIBRARY_PATH='+BUNDLE+'/lib64 '+BUNDLE+'/bin/linker64 '+BUNDLE+'/bin/gpu-dmabuf-test --run'
            event['renders'] = [framework(command) for unused in range(4)]
            assert all('GPU_TEST_RENDERED_SHARED_DMABUF_NO_SCANOUT' in output for output in event['renders'])
        assert read('/proc/sys/kernel/tainted') == '0'
        event['post_gpu'] = read(STATE)
        events.append(event)
        args.output.write_text(json.dumps({'status': 'in_progress', 'events': events}, indent=2)+'\n')

    try:
        framework('settings put global stay_on_while_plugged_in 7\ncmd input keyevent 224')
        time.sleep(2)
        snapshot('baseline', 208000, True)
        for name, high, hold, low in (('gpu', 72000, 68000, 64000),
                                      ('cluster0', 72000, 68000, 64000),
                                      ('cluster1', 72000, 68000, 64000),
                                      ('battery', 43000, 41000, 39000)):
            path = zones[name]+'/emul_temp'
            write(path, high)
            time.sleep(2)
            snapshot(name+'_emulated_hot', 139000, True)
            write(path, hold)
            time.sleep(2)
            snapshot(name+'_hysteresis', 139000)
            write(path, low)
            time.sleep(2)
            snapshot(name+'_released', 208000, True)
            write(path, 0)
    finally:
        if read('/proc/sys/kernel/random/boot_id') == expected['boot_id']:
            for name in ('cluster0', 'cluster1', 'gpu', 'battery'):
                write(zones[name]+'/emul_temp', 0)
            framework('settings put global stay_on_while_plugged_in '+shlex.quote(awake))
    result = {'status': 'gpu_vote_caps_gles_dmabuf_readback_and_hysteresis_verified_with_emulated_heat',
              'boot_id': expected['boot_id'], 'kernel_build_id': expected['kernel_build_id'],
              'root_verified': True, 'taint': 0, 'real_overtemperature_tested': False,
              'physical_frequency_measured': False, 'voltages_changed': False,
              'render_bundle_manifest_sha256': digest, 'emulation_and_settings_restored': True,
              'events': events, 'script_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    args.output.write_text(json.dumps(result, indent=2)+'\n')
    print('GPU_THERMAL_VOTES_RENDER_READBACK_HYSTERESIS_AND_RECOVERY_PASS')


if __name__ == '__main__':
    main()
