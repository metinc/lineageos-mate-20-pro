#!/usr/bin/env python3
"""Check the linked joint GPU trial and its prepared watchdog."""
import argparse
import hashlib
import json
from pathlib import Path

from ack_geometry import target_build
from prepare_ack_usb_startup_initramfs import read_archive

ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--version', choices=('v78', 'v79', 'v80', 'v81', 'v82', 'v83', 'v84', 'v85', 'v86', 'v87', 'v88', 'v89', 'v90', 'v91', 'v92', 'v93', 'v94', 'v95', 'v96', 'v97', 'v98', 'v99', 'v100', 'v101', 'v102', 'v103', 'v104', 'v105', 'v106', 'v107', 'v108', 'v109', 'v110', 'v111', 'v112', 'v113', 'v114', 'v115', 'v116', 'v117', 'v118', 'v119', 'v120', 'v121', 'v122', 'v124', 'v125', 'v126', 'v127', 'v128', 'v129', 'v130', 'v131', 'v132', 'v133', 'v134', 'v135', 'v144'), required=True)
    version = parser.parse_args().version
    manifest = json.loads((ROOT / f'work/kernel-ack-6.18/keymint-test-{version}/kernel-inputs.json').read_text())
    archive = ROOT / manifest['cpio']['path']
    assert sha(archive) == manifest['cpio']['sha256']
    contents = read_archive(archive.read_bytes())
    watchdog = contents['sbin/lya-android-return-watchdog'][1]
    digest = hashlib.sha256(watchdog).hexdigest()
    assert digest == 'e7cdc027fe3dcbda8aeeb98cc140518896ba985dd0cf9c1c478d9565e1c5c5a0'
    assert manifest['watchdog_seconds'] == 2400
    if manifest.get('experimental_gpu_android_handoff'):
        supervisor = contents['sbin/lya-usb-init'][1]
        for item in (b'/sys/bus/platform/devices/e82c0000.gpu/driver',
                     b'/sys/bus/platform/devices/e8650000.boot-display/driver',
                     b'/sys/bus/platform/devices/e8612000.dss-irq/driver',
                     b'/sys/bus/platform/devices/lya-gpu-power/driver',
                     b'huawei,experimental-dss-recycle'):
            assert item in supervisor, item
    out = target_build('lya_keymint_test')
    symbols = (out / 'System.map').read_text()
    names = ['lya_gpu_diag_probe_allowed', 'lya_gpu_diag_arm', 'panfrost_probe',
             'lya_kms_direct_prepare', 'lya_dss_direct_execute']
    if version in ('v98', 'v99', 'v100', 'v101', 'v102', 'v103', 'v104', 'v105', 'v106', 'v107', 'v108', 'v109', 'v110', 'v111', 'v112', 'v113', 'v114', 'v115', 'v116', 'v117', 'v118', 'v119', 'v120', 'v121', 'v122', 'v124', 'v125', 'v126', 'v127', 'v128', 'v129', 'v130', 'v131', 'v132', 'v133', 'v134', 'v135', 'v144'):
        names.append('add_default_cma_heap')
    assert all(name in symbols for name in names)
    report = {'status': f'combined_gpu_display_diagnostic_{version}_built_host_checks_only',
              'image_sha256': sha(out / 'Image'), 'image_gz_sha256': sha(out / 'Image.gz'),
              'image_gz_bytes': (out / 'Image.gz').stat().st_size,
              'prepared_initramfs_watchdog_sha256': digest, 'watchdog_seconds': 2400,
              'symbols': names, 'battery_learned_full_uah': (manifest['battery_power_parameters'] or {}).get('learned_full_uah'),
              'hardware_tested': False, 'flashed': False,
              'limits': ['The new diagnostic has not been tested on hardware.',
                         'The watchdog starts only after reference restoration and explicit gate request.']}
    (ROOT / f'reports/ack-gpu-display-diag-{version}-verified-build.json').write_text(json.dumps(report, indent=2) + '\n')
    print('GPU_DIAG_BUILD_VERIFIED', version, report['image_sha256'])


if __name__ == '__main__':
    main()
