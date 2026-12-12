#!/usr/bin/env python3
"""Check the finished product system image; does not flash or modify it.

This is a targeted graphics/build-receipt check, not a boot, GApps, SELinux,
or system/vendor compatibility test. Run the separate image preflight and
combined-image checks before staging the resulting image.
"""
import hashlib
import json
from pathlib import Path
import re
import subprocess

from check_image import Ext4, image_info

ROOT = Path(__file__).resolve().parents[1]
IMAGE = ROOT / 'work/android/out/gapps/target/product/lya_ack/system.img'
STATUS = ROOT / 'work/ack-mali-systemimage-build.status'
LOG = ROOT / 'work/ack-mali-systemimage-build.log'
SOONG = ROOT / 'work/out-gapps/soong.log'
NINJA = ROOT / 'work/out-gapps/.ninja_log'
WORK = ROOT / 'work/ack-mali-systemimage-check'
REPORT = ROOT / 'reports/ack-mali-systemimage.json'
PROPERTIES = (
    'ro.hardware.egl=mesa',
    'ro.hardware.vulkan=pastel',
    'ro.surface_flinger.max_frame_buffer_acquired_buffers=4',
    'drm.gpu.vendor_name=panfrost',
    'debug.renderengine.backend=skiaglthreaded',
)


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def check_properties(lines):
    for expected in PROPERTIES:
        key = expected.split('=', 1)[0] + '='
        actual = [line for line in lines if line.startswith(key)]
        if actual != [expected]:
            raise ValueError(f'{key}: expected exactly {expected!r}, got {actual!r}')


def main():
    if STATUS.read_text().strip() != 'build_exited_successfully_not_yet_image_verified':
        raise RuntimeError('System build has not reported successful completion')
    log = LOG.read_text(errors='replace')
    if re.search(r'(?m)^FAILED:|ninja: build stopped', log):
        raise RuntimeError('System build log contains a build failure')
    soong = SOONG.read_text(errors='replace')
    if 'TARGET_PRODUCT=lineage_lya_ack_mali_gapps' not in soong:
        raise RuntimeError('Soong log does not identify the intended product')
    finishes = re.findall(r'"ninja" finished with exit code (\d+)', soong)
    if not finishes or finishes[-1] != '0':
        raise RuntimeError('Soong does not record a successful final Ninja exit')
    records = []
    with NINJA.open() as stream:
        for line in stream:
            if '\tout/gapps/target/product/lya_ack/system.img\t' in line:
                records.append(line.rstrip('\n').split('\t'))
    if not records or len(records[-1]) != 5 or int(records[-1][2]) != IMAGE.stat().st_mtime_ns:
        raise RuntimeError('Ninja system image receipt does not match image mtime')
    info = image_info(IMAGE)
    if info['format'] != 'raw_ext4':
        raise RuntimeError('Expected raw ext4; sparse images require a separate inspection path')
    WORK.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(['e2fsck', '-fn', str(IMAGE)], capture_output=True, text=True, timeout=600)
    fsck = WORK / 'e2fsck.log'
    fsck.write_text(result.stdout + result.stderr)
    if result.returncode:
        raise RuntimeError(f'e2fsck failed: {result.returncode}')
    props = Ext4(IMAGE, WORK).read('/system/build.prop').decode().splitlines()
    check_properties(props)
    inputs = (Path(__file__).resolve(), STATUS, LOG, SOONG, NINJA, fsck)
    report = {
        'status': 'android_built_mali_system_image_graphics_properties_checked_not_device_tested',
        'image': {'path': str(IMAGE.relative_to(ROOT)), 'sha256': sha(IMAGE),
                  'bytes': IMAGE.stat().st_size, 'format': info['format']},
        'inputs': {str(path.relative_to(ROOT)): sha(path) for path in inputs},
        'graphics_properties': list(PROPERTIES),
        'limitations': [
            'Graphics properties and a successful build do not prove a bootable system.',
            'GApps, combined init, SELinux and VINTF require separate image checks.',
            'The output image and build logs are mutable; freeze them before reuse.',
        ],
    }
    REPORT.write_text(json.dumps(report, indent=2) + '\n')
    print('ACK_MALI_SYSTEMIMAGE_HOST_CHECKED', report['image']['sha256'])


if __name__ == '__main__':
    main()
