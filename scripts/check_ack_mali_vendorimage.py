#!/usr/bin/env python3
"""Check an Android-built Mali vendor image without modifying or flashing it."""
import hashlib
import argparse
import json
import re
import subprocess
from pathlib import Path
import xml.etree.ElementTree as ET

from check_image import Ext4

ROOT = Path(__file__).resolve().parents[1]
IMAGE = ROOT / 'work/android/out/gapps/target/product/lya_ack/vendor.img'
LOG = ROOT / 'work/ack-mali-vendorimage-build.log'
STAGED = ROOT / 'reports/ack-mali-soong-prebuilts.json'
CONFIG = ROOT / 'reports/ack-mali-product-config-relay.json'
WORK = ROOT / 'work/ack-mali-vendorimage-check'
REPORT = ROOT / 'reports/ack-mali-vendorimage.json'


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def main():
    global LOG, WORK, REPORT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--log', type=Path, default=LOG)
    parser.add_argument('--work-dir', type=Path, default=WORK)
    parser.add_argument('--report', type=Path, default=REPORT)
    args = parser.parse_args()
    LOG, WORK, REPORT = (args.log.resolve(), args.work_dir.resolve(), args.report.resolve())
    if not LOG.is_relative_to(ROOT / 'work') or not WORK.is_relative_to(ROOT / 'work') or not REPORT.is_relative_to(ROOT / 'reports'):
        raise ValueError('Build log and check directory must be in work/, report in reports/')
    staged = json.loads(STAGED.read_text())
    config = json.loads(CONFIG.read_text())
    assert config['vendor_image_size_bytes'] == 1115684864
    assert IMAGE.stat().st_size == config['vendor_image_size_bytes']
    log = LOG.read_text(errors='replace')
    progress = re.findall(r'\[\s*100%\s+(\d+)/(\d+)', log)
    standard_receipt = ((progress and progress[-1][0] == progress[-1][1]) or
                        'ninja: no work to do' in log or 'build completed successfully' in log.lower())
    receipt_inputs = [LOG]
    if not standard_receipt:
        # Soong can leave the redirected terminal log empty. Require its own
        # final successful Ninja record plus the exact image mtime recorded by
        # Ninja; never infer success from the existence of an image alone.
        soong_log = ROOT / 'work/out-gapps/soong.log'
        ninja_log = ROOT / 'work/out-gapps/.ninja_log'
        soong = soong_log.read_text(errors='replace')
        assert 'TARGET_PRODUCT=lineage_lya_ack_mali_gapps' in soong
        finishes = re.findall(r'"ninja" finished with exit code (\d+)', soong)
        assert finishes and finishes[-1] == '0'
        records = [line.split('\t') for line in ninja_log.read_text().splitlines()
                   if '\tout/gapps/target/product/lya_ack/vendor.img\t' in line]
        assert records and len(records[-1]) == 5
        assert int(records[-1][2]) == IMAGE.stat().st_mtime_ns
        receipt_inputs += [soong_log, ninja_log]
    assert not re.search(r'(?m)^FAILED:|ninja: build stopped|error: ', log)
    WORK.mkdir(parents=True, exist_ok=True)
    fsck = subprocess.run(['e2fsck', '-fn', str(IMAGE)], capture_output=True, text=True, timeout=300)
    (WORK / 'e2fsck.log').write_text(fsck.stdout + fsck.stderr)
    assert fsck.returncode == 0, fsck.stderr[-1000:]
    fs = Ext4(IMAGE, WORK)
    checked = {}
    for path, expected in staged['files'].items():
        blob = fs.read('/' + path, limit=128 * 1024 * 1024)
        digest = hashlib.sha256(blob).hexdigest()
        assert digest == expected, path
        checked[path] = {'sha256': digest, 'bytes': len(blob)}
    props = fs.read('/build.prop').decode().splitlines()
    required_props = ('vendor.hwc.drm.device=/dev/dri/card%',
                      'vendor.hwc.drm.driver=lya-boot-display',
                      'vendor.hwc.drm.force_client_composition=1',
                      'vendor.minigbm.drm_driver=lya-boot-display')
    for prop in required_props:
        key = prop.split('=', 1)[0] + '='
        assert [p for p in props if p.startswith(key)] == [prop], prop
    for name, destination in (('ueventd.rc', '/etc/ueventd.rc'),
                              ('init.lya-ack-graphics.rc', '/etc/init/init.lya-ack-graphics.rc')):
        source = ROOT / 'device/huawei/lya_ack_mali' / name
        assert fs.read(destination) == source.read_bytes(), destination
    required = ['/bin/hw/android.hardware.composer.hwc3-service.drm',
                '/bin/hw/android.hardware.graphics.allocator-service.minigbm',
                '/etc/selinux/vendor_sepolicy.cil', '/etc/selinux/vendor_file_contexts']
    for path in required:
        assert fs.stat(path), path
    manifest = ET.fromstring(fs.read('/etc/vintf/manifest.xml'))
    assert manifest.tag == 'manifest' and manifest.get('type') == 'device'
    assert manifest.get('target-level') == '202604'
    assert manifest.findtext('sepolicy/version') == '202604'
    assert not fs.stat('/etc/vintf/manifest/android.hardware.cas@1.2-service.xml')
    result = {'status': 'android_built_mali_vendor_image_host_checked_not_device_tested',
              'image': {'path': str(IMAGE.relative_to(ROOT)), 'sha256': sha(IMAGE),
                        'bytes': IMAGE.stat().st_size},
              'inputs': {str(p.relative_to(ROOT)): sha(p) for p in
                         (Path(__file__).resolve(), *receipt_inputs, STAGED, CONFIG, WORK / 'e2fsck.log')},
              'build_receipt': 'terminal_log' if standard_receipt else 'soong_success_and_ninja_image_mtime',
              'mesa_files': checked, 'vendor_properties': list(required_props),
              'required_paths_present': required,
              'device_manifest_target_level': manifest.get('target-level'),
              'limitations': ['Image has not been flashed, mounted or booted on the phone.',
                              'Presence of SELinux files does not verify their labels or policy behavior.',
                              'Combined system/vendor init, VINTF and 32-bit runtime require separate checks.',
                              'Do not infer that the physical vendor partition may be overwritten.']}
    REPORT.write_text(json.dumps(result, indent=2) + '\n')
    print('ACK_MALI_VENDORIMAGE_HOST_CHECKED', result['image']['sha256'])


if __name__ == '__main__':
    main()
