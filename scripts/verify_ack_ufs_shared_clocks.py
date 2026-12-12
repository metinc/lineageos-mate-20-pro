#!/usr/bin/env python3
"""Verify the linked resource-only kernel and its shared clock DT delta."""
import gzip
import hashlib
import json
from pathlib import Path
import struct
import subprocess

from collect_lya_usb_reference import fdt_nodes

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'work/kernel-ack-6.18'


def identity(path):
    return {'path': str(path.relative_to(ROOT)),
            'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}


def verify(log_path=None, report_path=None):
    manifest_path = BASE / 'ufs-port/kernel-inputs.json'
    manifest = json.loads(manifest_path.read_text())
    clock_dir = BASE / 'ufs-kernel/drivers/soc/hisilicon'
    clock_parent = ROOT / 'device/huawei/lya/ack/usb'
    for name in ('lya-usb-gates.c', 'lya-usb-gates.h', 'lya-ufs-clock-core.h'):
        if identity(clock_dir / name)['sha256'] != identity(clock_parent / name)['sha256']:
            raise RuntimeError('Active Kbuild clock input differs: ' + name)
    if 'obj-$(CONFIG_HUAWEI_LYA_USB_GATES) += lya-usb-gates.o' not in (clock_dir / 'Makefile').read_text():
        raise RuntimeError('Clock object is not wired into the expected Kbuild directory')
    for prefix, key in ((ROOT, 'parent_inputs'), (BASE / 'ufs-kernel', 'prepared_files')):
        for name, digest in manifest[key].items():
            if identity(prefix / name)['sha256'] != digest:
                raise RuntimeError('Source changed: ' + name)
    if subprocess.check_output(['git', '-C', str(BASE / 'common'), 'status', '--porcelain']):
        raise RuntimeError('Pristine common changed')
    tests_path = ROOT / 'reports/kernel-ack-ufs-shared-clock-tests.json'
    tests = json.loads(tests_path.read_text())
    usb = ROOT / 'device/huawei/lya/ack/usb'
    for name, digest in tests['files_sha256'].items():
        if identity(usb / name)['sha256'] != digest:
            raise RuntimeError('Host test input changed: ' + name)
    if tests['provider_adapter_health']['result'] != 'pass':
        raise RuntimeError('Provider host test failed')
    if tests['ufs_clock']['result'] != 'pass':
        raise RuntimeError('UFS clock transaction test failed')
    out = BASE / 'bazel-bin/devices/huawei/lya/ufs/lya_ufs_resources'
    raw = (out / 'Image').read_bytes()
    if raw[56:60] != b'ARM\x64' or gzip.decompress((out / 'Image.gz').read_bytes()) != raw:
        raise RuntimeError('Invalid Image')
    symbols = {parts[2]: int(parts[0], 16) for line in (out / 'System.map').read_text().splitlines()
               if len(parts := line.split()) == 3}
    if 'lya_ufs_subsystem_clock_health' not in symbols:
        raise RuntimeError('UFS clock identity/health API absent from linked kernel')
    offset = symbols['__dtb_start'] - symbols['_text']
    magic, size = struct.unpack_from('>II', raw, offset)
    if magic != 0xd00dfeed:
        raise RuntimeError('Missing DT')
    nodes = fdt_nodes(raw[offset:offset + size])
    previous = ROOT / 'artifacts/kernel-ack-ufs-resources-63ba4fdc1777/embedded.dtb'
    expected = fdt_nodes(previous.read_bytes())
    matches = [name for name, props in expected.items()
               if props.get('compatible') == b'hisilicon,kirin980-usb-clocks\0']
    if len(matches) != 1:
        raise RuntimeError('Unexpected baseline clock provider')
    expected[matches[0]]['compatible'] = b'hisilicon,kirin980-usb-ufs-clocks\0'
    if nodes != expected:
        raise RuntimeError('Unexpected DT changes beyond clock compatible')
    start = raw.index(b'IKCFG_ST') + 8
    config = gzip.decompress(raw[start:raw.index(b'IKCFG_ED', start)])
    config_path = BASE / 'bazel-bin/devices/huawei/lya/ufs/lya_ufs_resources_config/out_dir/.config'
    if config != config_path.read_bytes():
        raise RuntimeError('Embedded config differs')
    settings = set(config.decode().splitlines())
    for required in ('CONFIG_HUAWEI_LYA_USB_GATES=y', 'CONFIG_HUAWEI_LYA_UFS_PMIC_ADOPT=y',
                     'CONFIG_HUAWEI_LYA_UFS_PREP=y',
                     'CONFIG_CFI=y', 'CONFIG_SHADOW_CALL_STACK=y'):
        if required not in settings:
            raise RuntimeError('Missing configuration: ' + required)
    log_path = log_path or BASE / 'ufs-port/shared-clocks-build.log'
    log = log_path.read_text()
    if 'Build completed successfully' not in log:
        raise RuntimeError('Build incomplete')
    report = {'status': 'shared_clock_resource_kernel_linked_not_device_tested',
              'target': '//devices/huawei/lya/ufs:lya_ufs_resources',
              'source_manifest': identity(manifest_path), 'host_tests': identity(tests_path),
              'baseline_dtb': identity(previous), 'dt_only_change': matches[0] + ':compatible',
              'build_log': identity(log_path),
              'build_warnings': [line for line in log.splitlines() if 'WARNING:' in line],
              'artifacts': {name: identity(out / name)
                            for name in ('Image', 'Image.gz', 'vmlinux', 'System.map')},
              'hardware_tested': False, 'flash_package_created': False,
              'ufs_gate_divider_transactions_host_tested': True,
              'ufs_clock_api_linked': True,
              'adapter_compile': identity(ROOT / 'reports/kernel-ack-ufs-adapter-compile.json'),
              'soc_reset_tests': identity(ROOT / 'reports/kernel-ack-ufs-reset-tests.json'),
              'limits': ['No sole-controller ownership or HCI/link/DMA quiescence proven on hardware.',
                         'No UFS controller node or storage I/O.',
                         'Unreferenced SoC helpers may be eliminated by LTO; separate objects compile.',
                         'Host stubs do not emulate CCF reference counting.',
                         'No early-boot emulation for this new image; not prepared for flashing.']}
    report_path = report_path or ROOT / 'reports/kernel-ack-ufs-shared-clock-build.json'
    report_path.write_text(json.dumps(report, indent=2) + '\n')
    print('ACK_UFS_SHARED_CLOCK_BUILD_VERIFIED')
    return report


if __name__ == '__main__':
    verify()
