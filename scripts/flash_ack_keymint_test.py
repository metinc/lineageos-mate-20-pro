#!/usr/bin/env python3
"""Write the pinned Android-foundation image only after live reference checks."""
from lya_local import REFERENCE_SERIAL
import datetime
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import base64
import struct

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'work/kernel-ack-6.18/keymint-test-device'
REPORT = ROOT / 'reports/kernel-ack-keymint-test-device.json'
PREP = ROOT / 'reports/kernel-ack-keymint-test-preparation.json'
SERIAL = REFERENCE_SERIAL
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--preparation-report', type=Path, default=PREP)
parser.add_argument('--image-report', type=Path, required=True)
parser.add_argument('--device-report', type=Path, default=REPORT)
parser.add_argument('--work-dir', type=Path, default=OUT)
parser.add_argument('--allow-smp-without-repeated-mmu', action='store_true',
                    help='Allow the explicitly labeled SMP trial without rerunning the old MMU matrix')
args = parser.parse_args()
PREP, REPORT, OUT = args.preparation_report.resolve(), args.device_report.resolve(), args.work_dir.resolve()
assert OUT.is_relative_to(ROOT/'work') and REPORT.is_relative_to(ROOT/'reports')
OUT.mkdir(parents=True, exist_ok=True)


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()

def save(data):
    REPORT.write_text(json.dumps(data, indent=2) + '\n')

assert not REPORT.exists(), 'Existing trial must be inspected before another write'
prep = json.loads(PREP.read_text())
assert (prep['status'] == 'host_verified_native_ufs_drm_candidate_not_device_tested' or
        (args.allow_smp_without_repeated_mmu and prep['status'] ==
         'smp_candidate_repeated_mmu_tests_omitted_not_device_tested' and
         prep['repeated_mmu_checks_omitted'] is True))
assert prep['target'] == 'lya_keymint_test'
assert prep['hardware_tested'] is False
assert prep['ufs_access_verified'] is False
for group in ['artifacts', 'host_reports', 'driver_tests']:
    for item in prep[group].values():
        assert sha(ROOT / item['path']) == item['sha256']
for name in ['source_manifest']:
    item = prep[name]
    assert sha(ROOT / item['path']) == item['sha256']
for path, digest in prep['source_inputs'].items():
    assert sha(ROOT / path) == digest
manifest = json.loads((ROOT / prep['source_manifest']['path']).read_text())
for path, digest in manifest['prepared_files'].items():
    assert sha(ROOT / 'work/kernel-ack-6.18/keymint-kernel' / path) == digest
for path, digest in manifest['parent_inputs'].items():
    assert sha(ROOT / path) == digest
system_spec = json.loads(args.image_report.read_text())
assert system_spec['image'] == manifest['image'], 'Kernel/supervisor and system image are not paired'
system_sha = system_spec['image']['sha256']
system_size = system_spec['image']['bytes']
assert type(system_size) is int and system_size > 0 and system_size % 512 == 0
system_path = ROOT / system_spec['image']['path']
assert system_path.stat().st_size == system_size and sha(system_path) == system_sha
for path, digest in system_spec['inputs'].items():
    assert sha(ROOT/path) == digest, path
fallback = ('artifacts/kernel-reference-capture-' + prep['fallback_kernel_sha256'] + '/kernel.img')
assert sha(ROOT / fallback) == prep['fallback_kernel_sha256']
image = prep['kernel']
assert image['bytes'] == (ROOT / image['path']).stat().st_size == 25165824
remote = '/data/local/tmp/lya-ack-native-kernel.img'
preflight = f'''set -e
[ "$(getprop ro.serialno)" = {SERIAL} ]
[ "$(getprop sys.boot_completed)" = 1 ]
[ "$(id -u)" = 0 ]
[ "$(cat /sys/class/power_supply/Battery/capacity)" -ge 25 ]
[ "$(cat /sys/class/power_supply/Battery/temp)" -le 380 ]
[ "$(sha256sum /dev/block/sdd40 | cut -d ' ' -f 1)" = {prep['fallback_kernel_sha256']} ]
[ "$(sha256sum /dev/block/sdd42 | cut -d ' ' -f 1)" = {prep['required_ramdisk_sha256']} ]
[ "$(blockdev --getsize64 /dev/block/sdd40)" = 25165824 ]
[ "$(blockdev --getsize64 /dev/block/sdd42)" = 33554432 ]
[ ! -L /data/unencrypted/lya-ack/system.img ]
[ "$(stat -c %s /data/unencrypted/lya-ack/system.img)" = {system_size} ]
[ "$(sha256sum /data/unencrypted/lya-ack/system.img | cut -d ' ' -f 1)" = {system_sha} ]
cat /proc/sys/kernel/random/boot_id
cat /sys/class/power_supply/Battery/capacity
cat /sys/class/power_supply/Battery/temp
'''
def root(script):
    r = subprocess.run(['adb', '-s', SERIAL, 'shell', '-T', 'su', '-c', 'sh'],
                       input=script, text=True, capture_output=True, timeout=60)
    print(r.stdout + r.stderr, flush=True)
    return r

graphics = manifest.get('graphics_handoff')
if graphics:
    vendor = graphics['vendor_image']
    assert graphics['system_image'] == system_spec['image']
    assert sha(ROOT/vendor['path']) == vendor['sha256']
    preflight += f'''
[ ! -L /data/unencrypted/lya-ack/vendor.img ]
[ "$(stat -c %s /data/unencrypted/lya-ack/vendor.img)" = {vendor['bytes']} ]
[ "$(sha256sum /data/unencrypted/lya-ack/vendor.img | cut -d ' ' -f 1)" = {vendor['sha256']} ]
'''

result = root(preflight)
assert result.returncode == 0, 'Live reference preflight failed; no write attempted'
lines = result.stdout.strip().splitlines()
assert len(lines) == 3
battery_preflight = None
if manifest.get('battery_power_supply_enabled'):
    # Reference Huawei Android may update its learned FCC across boots. Never
    # flash a battery model with stale learned parameters merely because image
    # bytes and factory gains still match.
    helper_sha = 'f8cb4b6d6a6db2e475308d92bd3552194312e021ca7b9408677fcd2520488387'
    script = f'''set -e
[ "$(id -u)" = 0 ]
[ "$(cat /proc/sys/kernel/random/boot_id)" = {lines[0]} ]
[ "$(sha256sum /data/local/tmp/lya-coul-nv-read | cut -d ' ' -f 1)" = {helper_sha} ]
/data/local/tmp/lya-coul-nv-read | base64
'''
    nv = subprocess.run(['adb', '-s', SERIAL, 'shell', '-T', 'su', '-c', 'sh'],
                        input=script, text=True, capture_output=True, timeout=30)
    assert nv.returncode == 0, nv.stderr
    raw = base64.b64decode(nv.stdout)
    assert len(raw) == 384
    (OUT / 'preflight-battery-nv.bin').write_bytes(raw)
    for index, number in enumerate((316, 317, 392)):
        assert struct.unpack_from('<iII', raw, index * 128) == (0, 1, number)
    cycles, v_gain, v_offset, c_gain, c_offset, full = struct.unpack_from('<6i', raw, 24)
    assert (v_gain, v_offset, c_gain, c_offset) == (1001609, -16798, 980200, 0)
    assert struct.unpack_from('<4i', raw, 152) == (v_gain, v_offset, c_gain, c_offset)
    assert not any(struct.unpack_from('<10h', raw, 48)) and not any(struct.unpack_from('<10h', raw, 68)), (
        'Live learned temperature/FCC curve changed; model review required before any write')
    expected = manifest['battery_power_parameters']
    assert (cycles, full) == (expected['cycle_hundredths'], expected['learned_full_uah']), (
        'Live battery learned parameters changed; no image written',
        {'live_cycles_hundredths': cycles, 'live_full_uah': full}, expected)
    battery_preflight = {'boot_id': lines[0], 'cycle_hundredths': cycles,
                         'learned_full_uah': full, 'helper_sha256': helper_sha,
                         'raw_sha256': hashlib.sha256(raw).hexdigest(),
                         'path': str((OUT / 'preflight-battery-nv.bin').relative_to(ROOT))}
data = dict(status='preflight_verified', before_boot_id=lines[0],
            battery_capacity=int(lines[1]), battery_temperature=int(lines[2]),
            fallback_image=fallback, fallback_sha256=prep['fallback_kernel_sha256'],
            required_ramdisk_sha256=prep['required_ramdisk_sha256'],
            preparation_report_sha256=sha(PREP), kernel_image=image['path'],
            kernel_sha256=image['sha256'], kernel_build_id=prep['kernel_build_id'],
            system_image=system_spec['image'], system_image_report_sha256=sha(args.image_report))
if battery_preflight:
    data['battery_nv_preflight'] = battery_preflight
if graphics:
    data['graphics_vendor_image'] = graphics['vendor_image']
save(data)
subprocess.run(['adb', '-s', SERIAL, 'push', str(ROOT / image['path']), remote],
               check=True, timeout=60)
script = preflight + f'''
[ "$(sha256sum {remote} | cut -d ' ' -f 1)" = {image['sha256']} ]
dd if={remote} of=/dev/block/sdd40 bs=1048576
sync
[ "$(sha256sum /dev/block/sdd40 | cut -d ' ' -f 1)" = {image['sha256']} ]
[ "$(sha256sum /dev/block/sdd42 | cut -d ' ' -f 1)" = {prep['required_ramdisk_sha256']} ]
echo ACK_NATIVE_WRITE_AND_UNCHANGED_RAMDISK_VERIFIED
'''
(OUT / 'flash.sh').write_text(script)
data.update(status='native_trial_write_started',
            flash_started_utc=datetime.datetime.now(datetime.timezone.utc).isoformat())
save(data)
result = root(script)
data.update(status='native_trial_flashed_readback_verified' if result.returncode == 0
            else 'native_trial_write_failed', flash_returncode=result.returncode,
            flash_output=result.stdout + result.stderr,
            full_partition_readback_verified=result.returncode == 0,
            ramdisk_partition_unchanged_verified=result.returncode == 0)
save(data)
assert result.returncode == 0
