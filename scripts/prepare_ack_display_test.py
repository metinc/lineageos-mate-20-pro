#!/usr/bin/env python3
"""Verify/package the exact first DRM candidate and demo; no device actions."""
import gzip
import hashlib
import json
from pathlib import Path
import struct

from elftools.elf.elffile import ELFFile
from ack_geometry import target_build, target_report, target_source
from collect_lya_usb_reference import fdt_nodes
from prepare_ack_usb_observe_test import REPORT_STATUSES, verify_host_reports, package_stock
from sync_ack_build import ROOT, WORK
from verify_ack_early import require, sha
from verify_ack_ufs_resources_device import build_id

TARGET = 'lya_display'


def identity(path):
    return dict(path=str(path.relative_to(ROOT)), sha256=sha(path), bytes=path.stat().st_size)


def main():
    out = target_build(TARGET)
    raw, packed = (out / 'Image').read_bytes(), (out / 'Image.gz').read_bytes()
    require(gzip.decompress(packed) == raw, 'Compressed Image differs')
    require(raw[56:60] == b'ARM\x64', 'Not ARM64 Image')
    offset, size, flags = struct.unpack_from('<3Q', raw, 8)
    require(offset == 0x80000 and flags & 7 == 2 and len(raw) <= size and offset + size < 0x10000000,
            'Unsupported Image placement')
    config = gzip.decompress(raw[raw.index(b'IKCFG_ST') + 8:raw.index(b'IKCFG_ED')])
    require(config == (out.parent / (TARGET + '_config/out_dir/.config')).read_bytes(), 'Config differs')
    lines = config.decode().splitlines()
    fragment = ROOT / 'device/huawei/lya/ack/display/lya_display.fragment'
    for line in fragment.read_text().splitlines():
        if line.startswith('CONFIG_') or (line.startswith('# CONFIG_') and line.endswith(' is not set')):
            require(line in lines, 'Missing setting: ' + line)
    for line in ['CONFIG_CFI=y', 'CONFIG_SHADOW_CALL_STACK=y']:
        require(line in lines, 'Protection differs: ' + line)
    # Kconfig omits invisible DRM client symbols entirely, rather than emitting
    # a "not set" line. Verify the actual generated compiler definitions too.
    autoconf = (out.parent / (TARGET + '_config/out_dir/include/generated/autoconf.h')).read_text()
    for name in ['DRM_CLIENT_SELECTION', 'DRM_FBDEV_EMULATION']:
        require('CONFIG_' + name + '=y' not in lines and 'CONFIG_' + name + '=m' not in lines and
                '#define CONFIG_' + name + ' ' not in autoconf and
                '#define CONFIG_' + name + '_MODULE ' not in autoconf, 'Unexpected DRM client: ' + name)
    symbols = {parts[2]: int(parts[0], 16) for line in (out / 'System.map').read_text().splitlines()
               if len(parts := line.split()) == 3}
    for name in ['lya_display_probe', 'lya_display_driver_init', 'lya_drm_fops', 'plane_update']:
        require(name in symbols, 'DRM component missing: ' + name)
    pos = symbols['__dtb_start'] - symbols['_text']
    magic, length = struct.unpack_from('>II', raw, pos)
    require(magic == 0xd00dfeed, 'Embedded DT missing')
    dt = raw[pos:pos + length]
    nodes = fdt_nodes(dt)
    baseline = ROOT / 'artifacts/kernel-ack-ufs-resources-63ba4fdc1777/embedded.dtb'
    old = fdt_nodes(baseline.read_bytes())
    logo, display = '/reserved-memory/logo-buffer@36500000', '/boot-display@e8650000'
    for node, properties in old.items():
        expected = dict(properties)
        if node == logo:
            expected['phandle'] = nodes[node]['phandle']
            require(len(expected['phandle']) == 4 and int.from_bytes(expected['phandle'], 'big') > 0,
                    'Invalid logo phandle')
        require(nodes.get(node) == expected, 'Unexpected DT change: ' + node)
    require(set(nodes) - set(old) == {display}, 'Unexpected additional DT node')
    properties = nodes[display]
    require(properties == {
        'compatible': b'huawei,lya-boot-display\0',
        'reg': struct.pack('>8I', 0, 0xe8650000, 0, 0x1000, 0, 0xe867d000, 0, 0x1000),
        'reg-names': b'rdma\0refresh\0', 'memory-region': nodes[logo]['phandle'],
        'huawei,retain-boot-pipeline': b'',
    }, 'Unexpected DRM binding')
    require('hisilicon,allow-writes' not in nodes['/spmi'], 'SPMI writes unexpectedly enabled')
    require(not any(n.lower().startswith('/ufs@') for n in nodes), 'UFS host unexpectedly instantiated')
    archive = target_source(TARGET) / 'usr/lya-usb-rebind-initramfs.cpio'
    series = json.loads((ROOT / 'patches/kernel-ack/series.json').read_text())
    require(sha(archive) == series['generated_files']['usr/lya-usb-rebind-initramfs.cpio'] and
            archive.read_bytes() in raw, 'USB/auth initramfs differs')
    reports = {name: json.loads(target_report(name, TARGET).read_text()) for name in REPORT_STATUSES}
    coverage = verify_host_reports(reports, symbols, lines, target=TARGET,
                                   pinned_outputs={name: sha(out / name) for name in ['Image', 'vmlinux']},
                                   source=target_source(TARGET))
    manifest_path = WORK / 'display-port/kernel-inputs.json'
    manifest = json.loads(manifest_path.read_text())
    for name, digest in manifest['prepared_files'].items():
        require(sha(target_source(TARGET) / name) == digest, 'Prepared source changed: ' + name)
    for name, digest in manifest['parent_inputs'].items():
        require(sha(ROOT / name) == digest, 'Parent source changed: ' + name)
    previous = manifest['baseline_manifest']
    require(sha(ROOT / previous['path']) == previous['sha256'], 'UFS/USB baseline manifest changed')
    tests = {}
    for name, status in [
        ('kernel-ack-display-protocol-tests.json', 'actual_console_and_drm_guard_refresh_host_parity_passed'),
        ('kernel-ack-display-demo-tests.json', 'actual_drm_demo_with_mock_syscalls_passed'),
    ]:
        path = ROOT / 'reports' / name
        report = json.loads(path.read_text())
        require(report['status'] == status, 'Wrong test status')
        for source, digest in report['inputs'].items():
            require(sha(ROOT / source) == digest, 'Test source changed: ' + source)
        tests[name] = identity(path)
    demo_path = ROOT / 'reports/kernel-ack-display-demo-build.json'
    demo = json.loads(demo_path.read_text())
    for item in [demo['binary'], demo['source'], demo['header_index']]:
        require(sha(ROOT / item['path']) == item['sha256'], 'Demo provenance differs')
    require(sha(ROOT / 'scripts/build_ack_drm_demo.py') == demo['builder_sha256'], 'Demo builder changed')
    require(demo['status'] == 'static_arm64_drm_demo_built_not_executed', 'Demo build status differs')
    with (out / 'vmlinux').open('rb') as f:
        kernel_id = build_id(ELFFile(f).get_section_by_name('.notes').data())
    image = package_stock(packed)
    digest = hashlib.sha256(image).hexdigest()
    dest = ROOT / 'artifacts' / ('kernel-ack-display-' + digest[:12] + '-' + demo['binary']['sha256'][:12])
    dest.mkdir(exist_ok=True)
    outputs = {'kernel.img': image, 'Image': raw, 'Image.gz': packed,
               'embedded.dtb': dt, 'kernel.config': config,
               'lya-drm-demo': (ROOT / demo['binary']['path']).read_bytes(),
               'vmlinux': (out / 'vmlinux').read_bytes(), 'System.map': (out / 'System.map').read_bytes()}
    for name, data in outputs.items():
        path = dest / name
        require(not path.exists() or path.read_bytes() == data, 'Refusing artifact replacement')
        path.write_bytes(data)
        if name == 'lya-drm-demo':
            path.chmod(0o644)
    report = dict(status='host_verified_drm_candidate_not_device_tested', target=TARGET,
                  kernel=identity(dest / 'kernel.img'), kernel_build_id=kernel_id,
                  artifacts={name: identity(dest / name) for name in outputs}, coverage=coverage,
                  host_reports={name: identity(target_report(name, TARGET)) for name in REPORT_STATUSES},
                  driver_tests=tests, demo_build=identity(demo_path), source_manifest=identity(manifest_path),
                  source_inputs={str(p.relative_to(ROOT)): sha(p) for p in
                                 [Path(__file__), ROOT / 'scripts/ack_geometry.py',
                                  ROOT / 'scripts/prepare_ack_usb_observe_test.py',
                                  ROOT / 'scripts/verify_ack_ufs_resources_device.py',
                                  ROOT / 'scripts/collect_lya_usb_reference.py',
                                  ROOT / 'scripts/verify_ack_early.py']},
                  hardware_tested=False, ufs_access_verified=False, android_boot_verified=False,
                  fallback_kernel_sha256='8a541816a60aa78303e3351284b20371c2662b997d2be3dd24ddd6e043248689',
                  required_ramdisk_sha256='47f221caf4cab1a2dfbe9fd77a22a5545735fd46a0564631eae9cb1a291fbf25',
                  limits=['Initial DRM/KMS driver retaining firmware display state; no native DSI/power/GPU support.',
                          'No Android graphics/composer or hardware output has been demonstrated by these host tests.',
                          'Demo presents five frames via legacy SETCRTC through the atomic driver; no vblank timing claim.'])
    text = json.dumps(report, indent=2) + '\n'
    (ROOT / 'reports/kernel-ack-display-preparation.json').write_text(text)
    (dest / 'manifest.json').write_text(text)
    print('ACK_DRM_CANDIDATE_PREPARED', report['kernel'], 'build', kernel_id)


if __name__ == '__main__':
    main()
