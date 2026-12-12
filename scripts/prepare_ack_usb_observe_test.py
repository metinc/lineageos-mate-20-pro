#!/usr/bin/env python3
"""Gate and package the pinned USB observation trial; never contacts a device.

The underlying build report covers build verification only. This preparation
adds the matching layout/MMU evidence and stock Huawei container checks. It
does not turn observation drivers into an active USB implementation.
"""
import gzip
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys

from ack_geometry import target_build, target_report, target_work
from prepare_visual_kernel_control import BACKUP, STOCK_SHA
from sync_ack_build import ROOT, WORK
from verify_ack_early import require, sha


PINNED_OUTPUTS = {
    'Image': '94f6d970aad457261194da74c9e2feb1fad0522916d1bccc0e5e04c133409a03',
    'Image.gz': '3a8e11ebf2bbc6db2121473365b73f6cded7b90c6469ecba26040a87afbf4f09',
    'vmlinux': 'd77b45a84bf032aadbda50b682a13c4a4b17246908a020468c7f9f618d6d0787',
    'System.map': 'f1f42eb2c3d5783d7c984a0a39b558f9b6df55d519d98dc422d852ee1a940514',
}
# The older placement report contains ELF/disassembly hashes, but no script
# hashes. Pin the exact verifier used for this trial instead of inventing a
# source-hash field in that historical report.
PLACEMENT_VERIFIER_SHA = '507a9b6e720c55c55f7e0267aa6573ebcd8bb5498ef3832f9f70ebdbb529ff2f'
REPORT_STATUSES = {
    'idmap-host-tests': 'passed_sanitized_page_table_model',
    'boot-map-host-tests': 'passed_sanitized_provisional_table_model',
    'checkpoint-placement': 'passed_linked_code_order_checks',
    'mmu-system-tests': 'passed_privileged_mmu_and_fault_emulation',
}
FIRMWARE_CASES = ('valid', 'empty', 'single', 'boundary', 'counter_max',
                  'wrong_address', 'wrong_size', 'bad_magic', 'bad_size',
                  'bad_capacity', 'bad_offset', 'overlap_header',
                  'misaligned_offset', 'bad_extent')
EXPECTED_CASES = {
    ('cortex-a55', 'normal'), ('cortex-a76', 'normal'),
    ('cortex-a76', 'gate_rejected'), ('cortex-a76', 'data_abort'),
    ('cortex-a55', 'instruction_abort'), ('cortex-a55', 'enable_rejected'),
    ('cortex-a55', 'warm_resume'), ('cortex-a76', 'warm_resume'),
} | {('cortex-a55', 'firmware_'+name) for name in FIRMWARE_CASES}
GUARD_CASES = {'format', 'stride', 'window_x', 'window_y', 'width', 'height',
               'control', 'reserved', 'base_unaligned', 'base_too_low',
               'base_end_outside', 'cache_enabled', 'invalid_page'}


def source_hashes_match(hashes):
    require(bool(hashes), 'Missing source provenance')
    for name, digest in hashes.items():
        path = ROOT/name
        require(path.is_file() and sha(path) == digest, 'Evidence/source mismatch: '+name)


def verify_host_reports(reports, symbols, lines, *, target="lya_usb", pinned_outputs=None, source=None):
    """Accept full or condensed reports; never needs records/expected_rows."""
    pinned_outputs = PINNED_OUTPUTS if pinned_outputs is None else pinned_outputs
    source = WORK/"lya-kernel" if source is None else source
    for name, status in REPORT_STATUSES.items():
        report = reports[name]
        require(report.get('target') == target and report.get('status') == status,
                'Wrong target/status: '+name)
        require(report.get('image_sha256') == pinned_outputs['Image'],
                'Wrong Image in '+name)
    idmap, boot, placement, mmu = (reports[n] for n in REPORT_STATUSES)
    for report in [placement, mmu]:
        require(report.get('vmlinux_sha256') == pinned_outputs['vmlinux'], 'Wrong tested ELF')
    source_hashes_match(boot['source_hashes'])
    source_hashes_match(mmu['source_hashes'])
    idmap_paths = {
        'map_range.c': source/'arch/arm64/kernel/pi/map_range.c',
        'lya-idmap.h': source/'arch/arm64/kernel/pi/lya-idmap.h',
        'ack-idmap-test.c': ROOT/'scripts/tests/ack-idmap-test.c',
        'ack_geometry.py': ROOT/'scripts/ack_geometry.py',
        'verify_ack_idmap.py': ROOT/'scripts/verify_ack_idmap.py',
    }
    require(set(idmap['source_hashes']) == set(idmap_paths), 'Incomplete idmap provenance')
    for name, path in idmap_paths.items():
        require(sha(path) == idmap['source_hashes'][name], 'Idmap source mismatch: '+name)
    require(sha(ROOT/'scripts/verify_ack_checkpoint_placement.py') == PLACEMENT_VERIFIER_SHA,
            'Placement verifier changed since this pinned trial')
    disassembly = target_work('checkpoint-placement', target)/'disassembly.txt'
    require(sha(disassembly) == placement['disassembly_sha256'], 'Placement disassembly changed')
    require([placement.get(n) for n in ['primary_mapped_checkpoints', 'mmu_internal_checkpoints',
            'mmu_rejection_checkpoint', 'secondary_extra_checkpoints']] == [2, 5, 1, 0],
            'Checkpoint coverage incomplete')
    require(mmu['geometry'] == boot['geometry'] == idmap['geometry'], 'Table geometries differ')
    require(mmu.get('case_filter') is None and not mmu.get('control_probe'), 'Partial/probe MMU suite')
    cases = mmu['cases']
    require(len(cases) == 22 and {(c['cpu'], c['case']) for c in cases} == EXPECTED_CASES,
            'Complete 22-case MMU matrix required')
    require(mmu.get('shared_capture_enabled'), 'Shared capture not tested')
    require(mmu.get('hw_afdbm_enabled') == ('CONFIG_ARM64_HW_AFDBM=y' in lines), 'AFDBM mismatch')
    require('CONFIG_HUAWEI_LYA_LEGACY_CPU_STATE=y' in lines and
            mmu.get('legacy_cpu_state_enabled') and mmu.get('resume_debug_mask_before_mdscr_restore') and
            mmu.get('initial_sctlr_fallback_guard_bits') == [0, 2], 'Legacy CPU-state contract incomplete')
    permanent = ['lya_boot_capture_slots', 'lya_boot_capture_slots_end',
                 'lya_ack_initial_write_begin', 'lya_ack_initial_write_end',
                 'lya_ack_pre_begin', 'lya_ack_pre_end',
                 'lya_ack_rejected_begin', 'lya_ack_rejected_end',
                 'lya_boot_capture_render_page', 'lya_boot_capture_carousel',
                 'lya_boot_capture_clear_viewport', 'lya_entry_text', 'lya_entry_text_mapped',
                 'lya_entry_font', 'lya_diag_mmu_registers', 'lya_diag_firmware_events',
                 'lya_diag_tcr_requested', '__pi_lya_diag_idmap_ready']
    lifetime = mmu['capture_lifetime_metadata']
    require(lifetime.get('storage_outside_init') and lifetime.get('shared_helpers_outside_init'),
            'Missing lifetime verification')
    for name in set(permanent + lifetime['permanent_dependencies']):
        require(name in symbols and not symbols['__init_begin'] <= symbols[name] < symbols['__init_end'],
                'Freed or missing diagnostic dependency: '+name)
    for name in ['lya_boot_capture_slots', 'lya_diag_tcr_requested', '__pi_lya_diag_idmap_ready']:
        require(symbols['_data'] <= symbols[name] < symbols['__bss_start'], 'Nonpermanent data: '+name)
    require(symbols['lya_boot_capture_slots_end'] <= symbols['__bss_start'] and
            symbols['lya_boot_capture_slots_end']-symbols['lya_boot_capture_slots'] == 7*2048,
            'Capture storage bounds differ')
    require(symbols['__pi_init_idmap_pg_end']-symbols['__pi_init_idmap_pg_dir'] >= 9*4096,
            'Insufficient reserved identity tables')
    gprs = {f'x{i}' for i in range(31) if i not in [9, 10, 11]} | {'sp', 'cpsr'}
    paged_cases, capture_checks, warm_cases = 0, 0, 0
    probes, guards = [], []
    setup = {'CPACR': 0x300000, 'MDSCR': 0x1000, 'DAIF': 0x1c0,
             'MAIR': 0x40044ffff, 'TCR': 0x32b5593519}
    for case in cases:
        require(case['boot_el'] == 1 and case.get('pixel_match'), 'Framebuffer/EL check missing')
        mapping = case['boot_map_check']
        require(mapping.get('all_translations_and_permissions_match') and
                mapping.get('identity_translations_permissions_and_holes_match'), 'Mapping check failed')
        cap = case['capture']
        require(cap.get('permanent_lifetime_checked'), 'Case lacks lifetime check')
        cold_checks = [check for check in cap['checks'] if not check['committed_skip']]
        terminal = case['case'] == 'enable_rejected' or case['case'].startswith('firmware_')
        slots = {0, 1, 2, 5} | ({6} if terminal else set() if case['case'].endswith('_abort') else {3})
        require({c['slot'] for c in cold_checks} == slots and len(cold_checks) == len(slots),
                'Capture stage coverage differs: '+case['name'])
        for check in cap['checks']:
            require(check['exact_slot_bounds_and_canaries'] and set(check['preserved_registers']) == gprs,
                    'Capture bounds/register preservation failed')
            require(check['committed_skip'] or check['all_fields_match_cpu_and_loaded_code'],
                    'Capture data/code mismatch')
            if check['site'] == 'pre' and not check['committed_skip']:
                require(bool(check['independent_descriptor_reads']), 'No independent table oracle')
            capture_checks += 1
        contract = cap['cpu_state_contract']
        require(contract['legacy_mode'] and contract['setup_expected'] == setup and
                2 in contract['checked_slots'], 'CPU setup contract mismatch')
        probes += contract['initial_input_probes']
        if terminal:
            require([p['index'] for p in cap['pages']] == list(range(7)) and
                    all(p.get('pixel_match') for p in cap['pages']), 'Paged framebuffer check missing')
            require(len(cap['renderer_checks']) == 8 and
                    all(c['callee_state_preserved'] and c['capture_read_only'] for c in cap['renderer_checks']),
                    'Renderer preservation missing')
            paged_cases += 1
        else:
            require(not cap['pages'], 'Unexpected paged case')
        if cap.get('renderer_guard_probes'):
            guards.append(cap['renderer_guard_probes'])
        if case['case'] == 'warm_resume':
            warm = case['warm_resume']
            require(all(warm.get(n) for n in ['init_memory_zeroed', 'executed_real_cpu_resume',
                    'committed_capture_unchanged', 'resident_helpers_and_storage']) and
                    type(warm.get('stop_at_cpu_resume_return')) is int and
                    warm.get('fresh_stack_preserved', 0) > 0 and warm['sctlr_after_resume'] & 1,
                    'Post-init resume contract failed')
            require({c['site'] for c in cap['checks'] if c['committed_skip']} == {'initial_write', 'pre'},
                    'Warm committed-snapshot skips untested')
            warm_cases += 1
    require(paged_cases == 15 and warm_cases == 2, 'Paged/warm coverage incomplete')
    expected_probes = {'preserve_phone': (0x30d50838, 0x30d50838),
                       'clear_endianness': (0x33d50838, 0x30d50838),
                       'cache_on_fallback': (0x30d5083c, 0x30500800)}
    require(len(probes) == 3 and {p['name'] for p in probes} == set(expected_probes), 'Initial-state probes missing')
    for probe in probes:
        incoming, requested = expected_probes[probe['name']]
        require(probe['incoming_sctlr'] == incoming and probe['requested_sctlr'] == requested and
                probe['observed_sctlr'] == requested and probe['actual_initial_msr_and_isb_executed'] and
                probe['capture_untouched'], 'Initial SCTLR probe failed')
    require(len(guards) == 1, 'Renderer guard suite missing')
    guard = guards[0]
    require(guard.get('sentinel_complete_pixel_match') and guard['sentinel_byte'] == 0xa5 and
            guard['clear_viewport'] == [96, 96, 1247, 3087] and len(guard['cases']) == 13 and
            {c['name'] for c in guard['cases']} == GUARD_CASES and
            all(all(c.get(n) for n in ['framebuffer_unchanged', 'page_index_unchanged',
                    'capture_unchanged', 'callee_state_preserved']) for c in guard['cases']),
            'Renderer viewport/13 failure guards not validated')
    return {'mmu_cases': 22, 'paged_framebuffers': 105, 'warm_resume_cases': 2,
            'capture_checks': capture_checks, 'renderer_failure_guards': 13,
            'legacy_cpu_state_contract': True, 'permanent_lifetime_checked': True}


STOCK_AVB_OFFSET = 0xf27000
STOCK_PAYLOAD_LIMIT = STOCK_AVB_OFFSET - 2048


def package_stock(packed):
    stock = BACKUP.read_bytes()
    require(hashlib.sha256(stock).hexdigest() == STOCK_SHA, 'Stock image checksum mismatch')
    require(stock[:8] == b'ANDROID!' and len(stock) == 25165824, 'Wrong stock image format')
    fields = struct.unpack_from('<10I', stock, 8)
    require(fields[1] == 0x80000 and fields[2] == fields[4] == 0 and fields[7:9] == (2048, 1),
            'Unsupported Android header')
    require(struct.unpack_from('<IQI', stock, 1632) == (0, 0, 1648), 'Unexpected recovery dtbo')
    metadata = STOCK_AVB_OFFSET
    require(stock[metadata:metadata+4] == b'AVB0' and len(packed) < STOCK_PAYLOAD_LIMIT, 'Payload overflow')
    image = bytearray(stock)
    image[2048:metadata] = packed+bytes(STOCK_PAYLOAD_LIMIT-len(packed))
    struct.pack_into('<I', image, 8, len(packed))
    image[576:608] = hashlib.sha1(packed+struct.pack('<I', len(packed))+bytes(12)).digest()+bytes(12)
    header = bytearray(image[:2048])
    header[8:12], header[576:608] = stock[8:12], stock[576:608]
    require(header == stock[:2048] and image[metadata:] == stock[metadata:] and len(image) == len(stock),
            'Unintended packaging change')
    require(image[2048:2048+len(packed)] == packed, 'Packaged payload differs')
    return bytes(image)


def main():
    out = target_build('lya_usb')
    for name, digest in PINNED_OUTPUTS.items():
        require(sha(out/name) == digest, 'This preparation only supports the verified observation build: '+name)
    subprocess.run([sys.executable, str(ROOT/'scripts/verify_ack_usb_observe.py')], check=True)
    build_path = ROOT/'reports/kernel-ack-usb-observe-build.json'
    build = json.loads(build_path.read_text())
    source_hashes_match(build['source_hashes'])
    require(build['baseline_properties_preserved'] and not build['spmi_writes_enabled'] and
            build['pmic_observe_only'] and not build['regulator_registration_requested'] and
            not build['dwc3_instantiated'], 'Build is not observation-only')
    raw, packed = (out/'Image').read_bytes(), (out/'Image.gz').read_bytes()
    require(gzip.decompress(packed) == raw, 'gzip/Image mismatch')
    lines = gzip.decompress(raw[raw.index(b'IKCFG_ST')+8:raw.index(b'IKCFG_ED')]).decode().splitlines()
    symbols = {p[2]: int(p[0], 16) for line in (out/'System.map').read_text().splitlines()
               if len(p := line.split()) == 3}
    report_paths = {n: target_report(n, 'lya_usb') for n in REPORT_STATUSES}
    reports = {n: json.loads(p.read_text()) for n, p in report_paths.items()}
    coverage = verify_host_reports(reports, symbols, lines)
    image = package_stock(packed)
    for name, digest in PINNED_OUTPUTS.items():
        require(sha(out/name) == digest and build['artifacts'][name]['sha256'] == digest,
                'Build output changed while preparing: '+name)
    artifact = ROOT/'artifacts'/('kernel-ack-usb-test-'+hashlib.sha256(image).hexdigest()[:12])
    artifact.mkdir(exist_ok=True)
    kernel = artifact/'kernel.img'
    require(not kernel.exists() or kernel.read_bytes() == image, 'Refusing artifact replacement')
    kernel.write_bytes(image)
    source_paths = [Path(__file__), ROOT/'scripts/verify_ack_usb_observe.py',
                    ROOT/'scripts/verify_ack_checkpoint_placement.py', ROOT/'scripts/ack_geometry.py']
    report = {
        'status': 'host_verified_usb_observation_test_prepared',
        'report_scope': 'Local packaging and host evidence only; hardware state is recorded separately.',
        'target': '//devices/huawei/lya:lya_usb',
        'artifacts': {'kernel.img': {'path': str(kernel.relative_to(ROOT)), 'sha256': sha(kernel), 'bytes': len(image)}},
        'build_artifacts': build['artifacts'], 'image_sha256': PINNED_OUTPUTS['Image'],
        'vmlinux_sha256': PINNED_OUTPUTS['vmlinux'], 'stock_partition_sha256': STOCK_SHA,
        'build_report': str(build_path.relative_to(ROOT)), 'build_report_sha256': sha(build_path),
        'host_reports': {n: {'path': str(p.relative_to(ROOT)), 'sha256': sha(p)} for n, p in report_paths.items()},
        'source_hashes': {str(p.relative_to(ROOT)): sha(p) for p in source_paths},
        'series_sha256': build['series_sha256'], 'kernel_commit': build['kernel_commit'],
        'host_coverage': coverage, 'observation_only': True,
        'spmi_writes_enabled': False, 'regulator_registration_requested': False,
        'dwc3_instantiated': False, 'known_good_diagnostic_initramfs_preserved': True,
        'oem_metadata_preserved': True, 'stock_header_except_size_and_boot_id_preserved': True,
        'partition_size_preserved': True, 'oem_signature_regenerated': False,
        'device_flash_performed': False, 'hardware_boot_verified': False,
        'limitations': [
            'QEMU checks early execution and display fixtures; it does not emulate Kirin/HHEE or USB hardware.',
            'SMC/MMIO observation on ACK still needs the planned hardware test.',
            'No USB controller is instantiated; USB enumeration, ADB and Android userspace are not provided.',
            'Hardware recovery may require the manual Fastboot cable/key procedure.',
            'The underlying build-only report predates the host-suite gate; this report records that added verification.',
        ],
    }
    text = json.dumps(report, indent=2)+'\n'
    (artifact/'manifest.json').write_text(text)
    (ROOT/'reports/kernel-ack-usb-observe-test-preparation.json').write_text(text)
    print('ACK_USB_OBSERVATION_TEST_PREPARED', kernel, sha(kernel))


if __name__ == '__main__':
    main()
