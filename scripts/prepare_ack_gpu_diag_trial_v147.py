#!/usr/bin/env python3
"""Package the gated GPU trial, recording exactly which checks were performed."""
import gzip
import argparse
import hashlib
import json
import struct
from pathlib import Path

from elftools.elf.elffile import ELFFile
from ack_geometry import target_build, target_report
from collect_lya_usb_reference import fdt_nodes
from prepare_ack_usb_observe_test import package_stock
from verify_ack_ufs_resources_device import build_id

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'work/kernel-ack-6.18'


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def identity(path):
    return {'path': str(path.relative_to(ROOT)), 'sha256': sha(path), 'bytes': path.stat().st_size}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--version', choices=('v77', 'v78', 'v79', 'v80', 'v81', 'v82', 'v83', 'v84', 'v85', 'v86', 'v87', 'v88', 'v89', 'v90', 'v91', 'v92', 'v93', 'v94', 'v95', 'v96', 'v97', 'v98', 'v99', 'v100', 'v101', 'v102', 'v103', 'v104', 'v105', 'v106', 'v107', 'v108', 'v109', 'v110', 'v111', 'v112', 'v113', 'v114', 'v115', 'v116', 'v117', 'v118', 'v119', 'v120', 'v121', 'v122', 'v124', 'v125', 'v126', 'v127', 'v128', 'v129', 'v130', 'v131', 'v132', 'v133', 'v134', 'v135', 'v147'), required=True)
    version = parser.parse_args().version
    manifest_path = BASE / f'keymint-test-{version}/kernel-inputs.json'
    report_path = ROOT / f'reports/kernel-ack-keymint-test-{version}-preparation.json'
    assert not report_path.exists(), 'Preserve any existing trial report'
    manifest = json.loads(manifest_path.read_text())
    assert manifest['boot_cpus'] == 8 and not manifest['fast_handoff']
    for key in ('experimental_gpu_diag_gate', 'experimental_gpu_diag_supervisor', 'experimental_gpu_diag_dt'):
        assert manifest[key] is True
    for group, prefix in [('prepared_files', BASE / 'keymint-kernel'), ('parent_inputs', ROOT)]:
        for name, digest in manifest[group].items():
            assert sha(prefix / name) == digest, name
    assert 'Build completed successfully' in (manifest_path.parent / 'kernel-build-host.log').read_text()
    out = target_build('lya_keymint_test')
    raw, packed = (out / 'Image').read_bytes(), (out / 'Image.gz').read_bytes()
    assert gzip.decompress(packed) == raw and raw[56:60] == b'ARM\x64'
    config = gzip.decompress(raw[raw.index(b'IKCFG_ST') + 8:raw.index(b'IKCFG_ED')])
    assert b'maxcpus=8' in config and b'CONFIG_DRM_PANFROST=y' in config
    if manifest.get('experimental_dss_irq_trace'):
        assert b'CONFIG_HUAWEI_LYA_DSS_IRQ_TRACE=y' in config
    if manifest.get('experimental_dss_defer_retire_refresh'):
        assert b'CONFIG_HUAWEI_LYA_DSS_DEFER_RETIRE_REFRESH=y' in config
    if manifest.get('experimental_dss_ordered_retire'):
        assert b'CONFIG_HUAWEI_LYA_DSS_ORDERED_RETIRE=y' in config
    if manifest.get('experimental_dss_delayed_retire'):
        assert b'CONFIG_HUAWEI_LYA_DSS_DELAYED_RETIRE=y' in config
    if manifest.get('experimental_dss_four_slots'):
        assert b'CONFIG_HUAWEI_LYA_DSS_FOUR_SLOTS=y' in config
    if manifest.get('experimental_dss_mif_trace'):
        assert b'CONFIG_HUAWEI_LYA_DSS_MIF_TRACE=y' in config
    if manifest.get('experimental_dss_completed_event'):
        assert b'CONFIG_HUAWEI_LYA_DSS_COMPLETED_EVENT=y' in config
    if manifest.get('experimental_dss_flip_done_tail'):
        assert b'CONFIG_HUAWEI_LYA_DSS_FLIP_DONE_TAIL=y' in config
    if manifest.get('experimental_dss_wait_te_window'):
        assert b'CONFIG_HUAWEI_LYA_DSS_WAIT_TE_WINDOW=y' in config
    if manifest.get('experimental_dss_ldi_stop_window'):
        assert b'CONFIG_HUAWEI_LYA_DSS_LDI_STOP_WINDOW=y' in config
    if manifest.get('experimental_ldi_clock_diag'):
        assert b'CONFIG_HUAWEI_LYA_DSS_LDI_CLOCK_DIAG=y' in config
    if manifest.get('experimental_gpu_opp_208'):
        assert b'CONFIG_HUAWEI_LYA_GPU_208_DIAG=y' in config
    if manifest.get('experimental_dss_data_gate'):
        assert b'CONFIG_HUAWEI_LYA_DSS_DIAG_DATA_GATE=y' in config
    if manifest.get('experimental_dss_ovl_flush'):
        assert b'CONFIG_HUAWEI_LYA_DSS_OVL_FLUSH=y' in config
    if version == 'v125':
        assert manifest.get('experimental_ldi_clock_diag') is True
        assert not manifest.get('experimental_dss_ovl_flush')
        assert b'CONFIG_HUAWEI_LYA_DSS_OVL_FLUSH=y' not in config
    if manifest.get('experimental_dss_defer_program_refresh'):
        assert b'CONFIG_HUAWEI_LYA_DSS_DEFER_PROGRAM_REFRESH=y' in config
    if manifest.get('experimental_dss_latch_retry'):
        assert b'CONFIG_HUAWEI_LYA_DSS_LATCH_RETRY=y' in config
    assert b'lya_gpu_diag_gate.armed' not in config
    build = json.loads((ROOT / f'reports/ack-gpu-display-diag-{version}-verified-build.json').read_text())
    assert build['image_sha256'] == sha(out / 'Image') and not build['hardware_tested']
    host = {}
    for name in ('idmap-host-tests', 'boot-map-host-tests', 'checkpoint-placement'):
        path = ROOT / f'reports/kernel-ack-keymint-test-v147-{name}.json'
        check = json.loads(path.read_text())
        assert check['image_sha256'] == sha(out / 'Image')
        if name == 'checkpoint-placement':
            assert check['vmlinux_sha256'] == sha(out / 'vmlinux')
        host[name] = identity(path)
    path = ROOT / f'reports/ack-gpu-diag-tree-{version}-host.json'
    tree = json.loads(path.read_text())
    assert tree['status'] == f'{version}_exact_gpu_display_and_pinned_battery_delta_against_device_tested_v48_verified'
    assert tree['image_sha256'] == sha(out / 'Image')
    host['gpu-tree'] = identity(path)
    drivers = {}
    if manifest.get('experimental_dss_recycle'):
        proof_path = ROOT / 'reports/ack-dss-recycle-v147-host.json'
        proof = json.loads(proof_path.read_text())
        assert proof['status'] == 'recycle_logic_and_sync_file_host_models_passed_not_device_tested'
        assert proof['hardware_tested'] is False
        for name, digest in proof['inputs'].items():
            assert sha(ROOT / name) == digest, name
        assert sha(ROOT / proof['bundle_report']['path']) == proof['bundle_report']['sha256']
        drivers['dss-recycle'] = identity(proof_path)
    if manifest.get('experimental_gpu_android_handoff'):
        handoff_path = ROOT / 'reports/ack-gpu-android-handoff-host.json'
        handoff = json.loads(handoff_path.read_text())
        assert handoff['status'] == 'gpu_android_handoff_guard_host_tested_not_device_tested'
        for name, digest in handoff['inputs'].items():
            assert sha(ROOT / name) == digest, name
        evidence_path = ROOT / 'reports/kernel-ack-keymint-test-v84-device.json'
        evidence = json.loads(evidence_path.read_text())
        assert evidence['status'] == 'native_gpu_two_buffers_reused_six_times_reference_restored'
        assert evidence['reference_android_boot_completed'] and evidence['fence_checks_passed']
        assert sha(ROOT / evidence['recycle_evidence']['path']) == evidence['recycle_evidence']['sha256']
        assert sha(ROOT / evidence['camera_contact']['path']) == evidence['camera_contact']['sha256']
        recycle = json.loads((ROOT / evidence['recycle_evidence']['path']).read_text())
        assert recycle['status'] == 'two_buffers_reused_six_times_with_irq_and_fence_checks'
        assert len(recycle['frames']) == 8
        for key in ('trace', 'test_output', 'kernel_log'):
            assert sha(ROOT / recycle[key]['path']) == recycle[key]['sha256']
        drivers['gpu-android-handoff'] = identity(handoff_path)
        drivers['recycle-device-evidence'] = identity(evidence_path)
    symbols = {w[2]: int(w[0], 16) for line in (out / 'System.map').read_text().splitlines()
               if len(w := line.split()) == 3}
    off = symbols['__dtb_start'] - symbols['_text']
    magic, size = struct.unpack_from('>II', raw, off)
    assert magic == 0xd00dfeed
    dt = raw[off:off + size]
    nodes = fdt_nodes(dt)
    for path in ('/gpu@e82c0000', '/lya-gpu-power', '/dss-irq@e8612000'):
        assert nodes[path]['status'] == b'okay\0' and nodes[path]['huawei,diagnostic-defer-until-armed'] == b''
    image = package_stock(packed)
    digest = hashlib.sha256(image).hexdigest()
    dest = ROOT / 'artifacts' / ('kernel-ack-keymint-test-' + digest[:12])
    dest.mkdir(exist_ok=True)
    outputs = {'kernel.img': image, 'Image': raw, 'Image.gz': packed,
               'vmlinux': (out / 'vmlinux').read_bytes(), 'System.map': (out / 'System.map').read_bytes(),
               'embedded.dtb': dt, 'kernel.config': config}
    for name, data in outputs.items():
        path = dest / name
        assert not path.exists() or sha(path) == hashlib.sha256(data).hexdigest()
        if not path.exists():
            path.write_bytes(data)
    with (out / 'vmlinux').open('rb') as stream:
        kernel_id = build_id(ELFFile(stream).get_section_by_name('.notes').data())
    report = {'status': 'smp_candidate_repeated_mmu_tests_omitted_not_device_tested',
              'target': 'lya_keymint_test', 'kernel': identity(dest / 'kernel.img'),
              'kernel_build_id': kernel_id, 'artifacts': {n: identity(dest / n) for n in outputs},
              'source_manifest': identity(manifest_path),
              'source_inputs': {str(Path(__file__).resolve().relative_to(ROOT)): sha(Path(__file__).resolve())},
              'host_reports': host, 'driver_tests': drivers, 'hardware_tested': False,
              'ufs_access_verified': False, 'android_boot_verified': False,
              'repeated_mmu_checks_omitted': True, 'leak_sanitizer_disabled_in_sandbox': True,
              'fallback_kernel_sha256': '8a541816a60aa78303e3351284b20371c2662b997d2be3dd24ddd6e043248689',
              'required_ramdisk_sha256': '47f221caf4cab1a2dfbe9fd77a22a5545735fd46a0564631eae9cb1a291fbf25'}
    report_path.write_text(json.dumps(report, indent=2) + '\n')
    print('GPU_TRIAL_PACKAGED', digest, kernel_id)


if __name__ == '__main__':
    main()
