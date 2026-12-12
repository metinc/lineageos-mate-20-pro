#!/usr/bin/env python3
"""Validate the LYA ACK diagnostic build and package locally. Never flashes."""
import gzip
import hashlib
import json
import struct
import subprocess
from sync_ack_build import ROOT, WORK
from verify_ack_early import require, sha
from prepare_visual_kernel_control import BACKUP, STOCK_SHA


def main():
    subprocess.run(['python3', str(ROOT / 'scripts/prepare_ack_device.py')], check=True)
    out = WORK / 'bazel-bin/devices/huawei/lya/lya_screen'
    raw = (out / 'Image').read_bytes()
    packed = (out / 'Image.gz').read_bytes()
    require(gzip.decompress(packed) == raw, 'gzip/Image mismatch')
    require(raw[56:60] == b'ARM\x64', 'ARM64 magic mismatch')
    offset, size, flags = struct.unpack_from('<3Q', raw, 8)
    require(offset == 0x80000 and flags & 7 == 2, 'Wrong LYA Image placement/page size')
    require(len(raw) <= size and offset + size < 0x10000000, 'Image crosses first carveout')
    config = gzip.decompress(raw[raw.index(b'IKCFG_ST') + 8:raw.index(b'IKCFG_ED')])
    require(config == (WORK / 'bazel-bin/devices/huawei/lya/lya_screen_config/out_dir/.config').read_bytes(),
            'Embedded/build config mismatch')
    lines = config.decode().splitlines()
    required = ['CONFIG_HUAWEI_LYA_DIAG=y', 'CONFIG_GENERIC_BUILTIN_DTB=y',
                'CONFIG_BUILTIN_DTB_NAME="hisilicon/kirin980-lya-screen"',
                'CONFIG_INITRAMFS_FORCE=y', 'CONFIG_INITRAMFS_COMPRESSION_NONE=y',
                'CONFIG_CFI=y', 'CONFIG_SHADOW_CALL_STACK=y', 'CONFIG_CMDLINE_FORCE=y',
                '# CONFIG_USB_SUPPORT is not set', '# CONFIG_SCSI is not set']
    for line in required:
        require(line in lines, 'Missing embedded setting: ' + line)
    fragment = ROOT / 'device/huawei/lya/ack/lya_screen.fragment'
    for line in fragment.read_text().splitlines():
        if line.startswith('CONFIG_') or (line.startswith('# CONFIG_') and line.endswith(' is not set')):
            require(line in lines, 'Fragment differs from image: ' + line)
    symbols = {parts[2]: int(parts[0], 16) for line in (out / 'System.map').read_text().splitlines()
               if len(parts := line.split()) == 3}
    for name in ['lya_screen_console_init', 'lya_entry_text', 'lya_entry_draw', 'lya_entry_text_mapped',
                 '__pi_lya_diag_idmap_ready', '__pi_init_idmap_pg_dir', '__pi_init_idmap_pg_end',
                 'lya_restart', 'lya_restart_probe', '__dtb_start', '_text']:
        require(name in symbols, 'Missing linked function/data: ' + name)
    require('lya_diag_firmware_events' in symbols and 'lya_diag_firmware_hvc' in symbols,
            'Missing early firmware-event diagnostic')
    boot_map = json.loads((ROOT / 'reports/kernel-ack-boot-map-host-tests.json').read_text())
    require(boot_map['image_sha256'] == sha(out / 'Image'), 'Provisional map test used a different Image')
    for path, digest in boot_map['source_hashes'].items():
        require(sha(ROOT / path) == digest, 'Provisional map test/source mismatch: ' + path)
    require(symbols['_data'] <= symbols['__pi_lya_diag_idmap_ready'] < symbols['__bss_start'],
            'Diagnostic mapping flag must survive PI BSS clearing and free_initmem')
    require(symbols['__pi_init_idmap_pg_end'] - symbols['__pi_init_idmap_pg_dir'] >= 9 * 4096,
            'Insufficient reserved identity table space')
    idmap_test = json.loads((ROOT / 'reports/kernel-ack-idmap-host-tests.json').read_text())
    require(idmap_test['image_sha256'] == sha(out / 'Image'), 'Page table test used a different Image layout')
    placement = json.loads((ROOT / 'reports/kernel-ack-checkpoint-placement.json').read_text())
    require(placement['image_sha256'] == sha(out / 'Image') and placement['vmlinux_sha256'] == sha(out / 'vmlinux'),
            'Checkpoint instruction-order test used different build outputs')
    mmu_test = json.loads((ROOT / 'reports/kernel-ack-mmu-system-tests.json').read_text())
    require(mmu_test['image_sha256'] == sha(out / 'Image') and mmu_test['vmlinux_sha256'] == sha(out / 'vmlinux'),
            'Privileged MMU/fault tests used different build outputs')
    for path, digest in mmu_test['source_hashes'].items():
        require(sha(ROOT / path) == digest, 'MMU test/source mismatch: ' + path)
    require(all(c['boot_map_check']['all_translations_and_permissions_match'] for c in mmu_test['cases']),
            'Provisional high mappings not validated in the running Image')
    require(mmu_test['hw_afdbm_enabled'] == ('CONFIG_ARM64_HW_AFDBM=y' in lines),
            'AFDBM configuration differs from privileged MMU tests')
    require(mmu_test['geometry'] == boot_map['geometry'] == idmap_test['geometry'],
            'Host and emulated table geometries differ')
    require(all(c['boot_map_check']['identity_translations_permissions_and_holes_match'] for c in mmu_test['cases']),
            'Initial identity mappings not validated in the running Image')
    control_probe = 'CONFIG_HUAWEI_LYA_MMU_PROBE=y' in lines
    require(mmu_test.get('control_probe', False) == control_probe,
            'Emulated mode differs from embedded probe setting')
    legacy_cpu_state = 'CONFIG_HUAWEI_LYA_LEGACY_CPU_STATE=y' in lines
    require(mmu_test.get('legacy_cpu_state_enabled', False) == legacy_cpu_state,
            'Legacy processor-state mode differs from emulation')
    if not control_probe:
        require(not mmu_test.get('case_filter') and len(mmu_test['cases']) == 22,
                'Packaging requires the complete 22-case MMU suite')
    if legacy_cpu_state:
        require(mmu_test.get('resume_debug_mask_before_mdscr_restore') and
                mmu_test.get('initial_sctlr_fallback_guard_bits') == [0, 2],
                'Legacy mode needs both fallback guards and resume debug masking')
        contracts = [c['capture']['cpu_state_contract'] for c in mmu_test['cases']]
        require(all(c['legacy_mode'] for c in contracts), 'CPU-state contract was not checked')
        probes = [p for c in contracts for p in c['initial_input_probes']]
        require({p['name'] for p in probes} >= {'preserve_phone', 'clear_endianness', 'cache_on_fallback'} and
                all(p['actual_initial_msr_and_isb_executed'] and p['capture_untouched'] and
                    p['requested_sctlr'] == p['observed_sctlr'] for p in probes),
                'Actual initial-SCTLR preservation/fallback probes must pass')
    require(symbols['_data'] <= symbols['lya_diag_tcr_requested'] < symbols['__bss_start'],
            'Requested TCR storage must be in permanent initialized data')
    for name in ['lya_boot_capture_slots', 'lya_boot_capture_slots_end',
                 'lya_ack_initial_write_begin', 'lya_ack_initial_write_end',
                 'lya_ack_pre_begin', 'lya_ack_pre_end',
                 'lya_ack_rejected_begin', 'lya_ack_rejected_end',
                 'lya_boot_capture_render_page', 'lya_boot_capture_carousel',
                 'lya_entry_text', 'lya_entry_text_mapped', 'lya_entry_font',
                 'lya_diag_mmu_registers', 'lya_diag_firmware_events']:
        require(name in symbols, 'Missing capture/lifetime symbol: ' + name)
        require(not symbols['__init_begin'] <= symbols[name] < symbols['__init_end'],
                'Diagnostic helper/data would be freed after init: ' + name)
    require(symbols['_data'] <= symbols['lya_boot_capture_slots'] <
            symbols['lya_boot_capture_slots_end'] <= symbols['__bss_start'],
            'Capture records must be in permanent initialized data')
    require(symbols['lya_boot_capture_slots_end']-symbols['lya_boot_capture_slots'] == 7*2048,
            'Unexpected capture record geometry')
    require(mmu_test.get('shared_capture_enabled'), 'Shared capture was not emulated')
    lifetime = mmu_test.get('capture_lifetime_metadata', {})
    require(lifetime.get('storage_outside_init') and lifetime.get('shared_helpers_outside_init'),
            'Capture/helper lifetime was not checked')
    warm = [c for c in mmu_test['cases'] if c.get('warm_resume')]
    require(len(warm) == 2 and all(c['warm_resume']['init_memory_zeroed'] and
                                  c['warm_resume']['committed_capture_unchanged'] for c in warm),
            'Both post-init CPU-resume emulations must pass')
    paged = [c['capture']['pages'] for c in mmu_test['cases'] if c.get('capture', {}).get('pages')]
    require(paged and all([p['index'] for p in pages] == list(range(7)) and
                         all(p.get('pixel_match') for p in pages) for pages in paged),
            'All seven capture pages must have complete framebuffer checks')
    opaque_viewport = 'lya_boot_capture_clear_viewport' in symbols
    if opaque_viewport:
        guards = [c['capture']['renderer_guard_probes'] for c in mmu_test['cases']
                  if c['capture'].get('renderer_guard_probes')]
        require(guards and all(g.get('sentinel_complete_pixel_match') and len(g['cases']) == 13 and
                               all(p['framebuffer_unchanged'] and p['page_index_unchanged'] and
                                   p['capture_unchanged'] and p['callee_state_preserved'] for p in g['cases'])
                               for g in guards), 'Viewport clear bounds/failure guards were not verified')
    if control_probe:
        require('lya_diag_probe_halt' in symbols and
                mmu_test['status'] == 'passed_terminal_control_probe_emulation',
                'Terminal register probe not validated')
    for name in ['map_range.c', 'lya-idmap.h']:
        require(idmap_test['source_hashes'][name] == sha(WORK / 'lya-kernel/arch/arm64/kernel/pi' / name),
                'Page table test/source mismatch: ' + name)
    dt_offset = symbols['__dtb_start'] - symbols['_text']
    magic, dt_size = struct.unpack_from('>II', raw, dt_offset)
    require(magic == 0xd00dfeed and 0 < dt_size < 0x10000, 'Missing embedded DT')
    dt = raw[dt_offset:dt_offset + dt_size]
    work = WORK / 'screen-verified'
    work.mkdir(exist_ok=True)
    dtb = work / 'embedded.dtb'
    dtb.write_bytes(dt)
    def prop(node, name, kind='x'):
        return subprocess.check_output(['fdtget', '-t', kind, str(dtb), node, name], text=True).strip()
    dt_report = json.loads((ROOT / 'reports/kernel-ack-diag-dt.json').read_text())
    checked = 0
    for r in dt_report['reservations']:
        if r['included']:
            for name, expected in r['properties'].items():
                require(prop(r['target_node'], name) == expected, 'Changed reservation: ' + r['target_node'])
            props = subprocess.check_output(['fdtget', '-p', str(dtb), r['target_node']], text=True).splitlines()
            require('no-map' in props and 'reusable' not in props, 'Unsafe reservation flags')
            checked += 1
    require(checked == 34, 'Unexpected reservation count')
    require(prop('/memory@0', 'reg') == dt_report['memory_cells'], 'Memory map changed')
    require(prop('/psci', 'method', 's') == 'hvc', 'Wrong PSCI conduit')
    require(prop('/restart-controller@fff0a510', 'reg') == '0 fff0a510 0 4', 'Wrong restart register')
    chosen = subprocess.check_output(['fdtget', '-p', str(dtb), '/chosen'], text=True)
    require('initrd' not in chosen and 'kaslr' not in chosen, 'Unexpected firmware boot addresses')
    archive = WORK / 'diag-init/lya-initramfs.cpio'
    init_report = json.loads((ROOT / 'reports/kernel-ack-diag-init.json').read_text())
    require(sha(archive) == init_report['cpio_sha256'], 'Initramfs report mismatch')
    require(archive.read_bytes() in raw, 'Built-in initramfs differs from tested archive')
    require(sha(ROOT / 'device/huawei/lya/ack/diag-init.c') == init_report['source_sha256'], 'Init source changed')
    qemu = (WORK / 'diag-init/qemu-boot.log').read_text()
    require('LYA ACK INIT: AARCH64 USERSPACE REACHED' in qemu and
            qemu.count('LYA ACK INIT: heartbeat') >= 2 and
            qemu.count('LYA ACK INIT: RAM filesystem mounted') == 2 and
            'Kernel panic' not in qemu, 'No successful QEMU init execution')
    for report_name, key, path in [
        ('kernel-ack-entry-host-tests.json', 'source_sha256', 'arch/arm64/kernel/lya-entry-text.S'),
        ('kernel-ack-restart-host-tests.json', 'driver_sha256', 'drivers/power/reset/lya-restart.c'),
        ('kernel-ack-screen-host-tests.json', 'source_sha256', 'arch/arm64/kernel/lya_screen_console.c')]:
        report = json.loads((ROOT / 'reports' / report_name).read_text())
        require(report[key] == sha(WORK / 'lya-kernel' / path), 'Host test/source mismatch: ' + report_name)
        if report_name == 'kernel-ack-entry-host-tests.json':
            require(report['font_sha256'] == sha(WORK / 'lya-kernel/arch/arm64/kernel/lya-entry-font.inc'),
                    'Entry renderer font changed since emulation')
    log = WORK / 'screen-build.log'
    require('Build completed successfully' in log.read_text(), 'Build log lacks success')
    stock = BACKUP.read_bytes()
    require(hashlib.sha256(stock).hexdigest() == STOCK_SHA, 'Stock image checksum mismatch')
    require(stock[:8] == b'ANDROID!' and len(stock) == 25165824, 'Wrong stock image format')
    fields = struct.unpack_from('<10I', stock, 8)
    require(fields[1] == 0x80000 and fields[2] == fields[4] == 0 and fields[7:9] == (2048, 1),
            'Unsupported Android header')
    require(struct.unpack_from('<IQI', stock, 1632) == (0, 0, 1648), 'Unexpected recovery dtbo')
    metadata = 0xf27000
    require(stock[metadata:metadata+4] == b'AVB0' and len(packed) < metadata - 2048, 'Payload overflow')
    image = bytearray(stock)
    image[2048:metadata] = packed + bytes(metadata - 2048 - len(packed))
    struct.pack_into('<I', image, 8, len(packed))
    image[576:608] = hashlib.sha1(packed + struct.pack('<I', len(packed)) + bytes(12)).digest() + bytes(12)
    header = bytearray(image[:2048])
    header[8:12] = stock[8:12]
    header[576:608] = stock[576:608]
    require(header == stock[:2048] and image[metadata:] == stock[metadata:], 'Unintended packaging change')
    artifact = ROOT / 'artifacts' / ('kernel-ack-screen-' + hashlib.sha256(image).hexdigest()[:12])
    artifact.mkdir(exist_ok=True)
    files = {'kernel.img': bytes(image), 'Image': raw, 'Image.gz': packed, 'kernel.config': config,
             'embedded.dtb': dt, 'diag-init.cpio': archive.read_bytes(),
             'build.log': log.read_bytes(), 'qemu-init.log': qemu.encode()}
    for name in ['System.map', 'vmlinux']:
        files[name] = (out / name).read_bytes()
    results = {}
    for name, data in files.items():
        dest = artifact / name
        require(not dest.exists() or dest.read_bytes() == data, 'Refusing artifact replacement: ' + name)
        dest.write_bytes(data)
        results[name] = {'sha256': sha(dest), 'bytes': len(data), 'path': str(dest.relative_to(ROOT))}
    report = {'status': 'host_verified_diagnostic_candidate_not_hardware_tested',
              'terminal_control_probe': control_probe,
              'kernel_commit': json.loads((ROOT / 'config/kernel-ack.json').read_text())['commit'],
              'series_sha256': sha(ROOT / 'patches/kernel-ack/series.json'),
              'artifacts': results, 'arm64_header': {'text_offset': offset, 'image_size': size, 'flags': flags},
              'dt_reservations_verified': checked, 'init_qemu_heartbeats': qemu.count('LYA ACK INIT: heartbeat'),
              'embedded_init_matches_qemu_archive': True, 'flashed': False, 'hardware_boot_verified': False,
              'legacy_cpu_state_enabled': legacy_cpu_state,
              'capture_profile': {'layout': 1, 'slots': 7, 'stride': 2048,
                                  'stages': {'0': 'entry', '1': 'post_el', '2': 'pre_enable',
                                             '3': 'virtual_entry', '4': 'unused',
                                             '5': 'post_initial_sctlr_before_eret', '6': 'rejected'},
                                  'lcd_pages': 7, 'page_dwell_seconds': 3,
                                  'opaque_viewport_clear': opaque_viewport,
                                  'lifetime_checked': True, 'warm_emulation_cases': len(warm)},
              'oem_metadata_preserved': True, 'oem_signature_regenerated': False,
              'limitations': ['QEMU tests init on virt with the unmodified ACK scaffold, not LYA hardware.',
                              'No USB, UFS, power/thermal management or Android userspace yet.',
                              'Firmware display retention and LPM3 restart require hardware tests.',
                              'First diagnostic boot holds; physical Fastboot recovery may be required.']}
    text = json.dumps(report, indent=2) + '\n'
    (ROOT / 'reports/kernel-ack-screen-build.json').write_text(text)
    (artifact / 'manifest.json').write_text(text)
    print('ACK_SCREEN_CANDIDATE_VERIFIED', artifact, len(packed), 'gzip bytes')


if __name__ == '__main__':
    main()
