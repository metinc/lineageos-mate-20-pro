#!/usr/bin/env python3
"""Check the separate USB observation build. Does not package or flash it."""
import gzip
import json
from pathlib import Path
import shutil
import struct
import subprocess

from collect_lya_usb_reference import fdt_nodes
from sync_ack_build import ROOT, WORK, git
from verify_ack_early import require, sha


def main():
    subprocess.run(['python3', str(ROOT/'scripts/prepare_ack_device.py')], check=True)
    out = WORK/'bazel-bin/devices/huawei/lya/lya_usb'
    raw = (out/'Image').read_bytes()
    require(gzip.decompress((out/'Image.gz').read_bytes()) == raw, 'gzip/Image mismatch')
    require(raw[56:60] == b'ARM\x64', 'Invalid ARM64 Image')
    offset, size, flags = struct.unpack_from('<3Q', raw, 8)
    require(offset == 0x80000 and flags & 7 == 2, 'Wrong load offset/page size')
    require(len(raw) <= size and offset+size < 0x10000000, 'Image crosses a carveout')
    start = raw.index(b'IKCFG_ST')+8
    config = gzip.decompress(raw[start:raw.index(b'IKCFG_ED', start)])
    require(config == (WORK/'bazel-bin/devices/huawei/lya/lya_usb_config/out_dir/.config').read_bytes(),
            'Embedded/build config mismatch')
    lines = config.decode().splitlines()
    for name in ['lya_screen.fragment', 'lya_usb.fragment']:
        for line in (ROOT/'device/huawei/lya/ack'/name).read_text().splitlines():
            if line.startswith('CONFIG_') or (line.startswith('# CONFIG_') and line.endswith(' is not set')):
                require(line in lines, 'Fragment mismatch: '+line)
    for line in ['CONFIG_CFI=y', 'CONFIG_SHADOW_CALL_STACK=y', 'CONFIG_REGMAP_SPMI=y',
                 'CONFIG_USB_F_FS=y', '# CONFIG_MODULES is not set']:
        require(line in lines, 'Missing dependency/protection: '+line)
    symbols = {p[2]: int(p[0], 16) for line in (out/'System.map').read_text().splitlines()
               if len(p := line.split()) == 3}
    for name in ['lya_spmi_probe', 'hi6421v700_usb_probe', 'lya_usb_state_audit_probe',
                 'dwc3_core_probe', 'lya_restart_probe', 'lya_screen_console_init']:
        require(name in symbols, 'Missing built-in driver: '+name)
    dt_offset = symbols['__dtb_start']-symbols['_text']
    magic, dt_size = struct.unpack_from('>II', raw, dt_offset)
    require(magic == 0xd00dfeed and 0 < dt_size < 0x10000, 'Invalid embedded DT')
    dt = raw[dt_offset:dt_offset+dt_size]
    nodes = fdt_nodes(dt)
    require(nodes['/spmi']['compatible'] == b'hisilicon,kirin980-spmi-secure\0', 'Wrong SPMI adapter')
    require('hisilicon,allow-writes' not in nodes['/spmi'], 'Observation must not permit SPMI writes')
    pmic = nodes['/spmi/pmic@9']
    require(pmic['reg'] == struct.pack('>II', 9, 0), 'Wrong PMIC SID/address type')
    require('hisilicon,observe-only' in pmic, 'PMIC must skip regulator registration')
    require(pmic['compatible'] == b'hisilicon,hi6421v700-usb-regulator\0', 'Wrong regulator driver')
    audit = nodes['/usb-state-audit']
    require(audit['compatible'] == b'hisilicon,kirin980-usb-state-audit\0', 'Wrong audit driver')
    phandles = {p['phandle']: p for p in nodes.values() if 'phandle' in p}
    for name, base in [('pericrg', 0xfff35000), ('sctrl', 0xfff0a000),
                       ('pctrl', 0xe8a09000), ('usb-misc', 0xff200000)]:
        resource = phandles[audit['hisilicon,'+name+'-syscon']]
        require(resource['reg'] == struct.pack('>4I', 0, base, 0, 0x1000),
                'Wrong audit register window: '+name)
        require(resource.get('compatible') == b'syscon\0', 'Unexpected audit provider: '+name)
    for path, props in nodes.items():
        compatible = props.get('compatible', b'').split(b'\0')
        require(b'snps,dwc3' not in compatible, 'DWC3 must remain uninstantiated at this stage')
        require(not any(p.endswith('-supply') for p in props), 'Unexpected supply consumer: '+path)
        require(not any(p in props for p in ['clocks', 'resets', 'phys']),
                'Observation must not acquire clock/reset/PHY providers: '+path)
    # Compare every pre-existing board property: USB observation must not alter
    # firmware RAM, carveouts, CPUs, interrupt controller or restart handoff.
    reference = ROOT/'artifacts/kernel-ack-screen-75bf78a85959/embedded.dtb'
    baseline = fdt_nodes(reference.read_bytes())
    for path, props in baseline.items():
        require(nodes.get(path) == props, 'Known-good board property changed: '+path)
    archive = ROOT/'artifacts/kernel-ack-screen-75bf78a85959/diag-init.cpio'
    require(sha(archive) == '5067ac7db925c76c89e26db62d9e82d7cb371ffb6aeb432aefc6b1c9be6d4d14',
            'Known-good diagnostic initramfs changed')
    require((WORK/'diag-init/lya-initramfs.cpio').read_bytes() == archive.read_bytes() and
            archive.read_bytes() in raw, 'Built-in diagnostic initramfs changed')
    log = WORK/'usb-observe-build.log'
    require('Build completed successfully' in log.read_text(), 'No successful USB build log')
    destination = ROOT/'artifacts'/('kernel-ack-usb-observe-'+sha(out/'Image')[:12])
    destination.mkdir(exist_ok=True)
    inputs = [ROOT/'device/huawei/lya/ack'/name for name in
              ['BUILD.bazel', 'lya_screen.fragment', 'lya_usb.fragment', 'kirin980-lya-usb.dts']]
    # Only the manifest-bound copies belong to this build. New, unconsumed
    # driver work in the same directory must not acquire build provenance.
    series = json.loads((ROOT/'patches/kernel-ack/series.json').read_text())
    inputs += [ROOT/p for p in sorted(set(series['copies'].values()))
               if p.startswith('device/huawei/lya/ack/usb/')]
    inputs += [ROOT/'scripts/verify_ack_usb_observe.py', ROOT/'scripts/collect_lya_usb_reference.py']
    outputs = {}
    for name in ['Image', 'Image.gz', 'vmlinux', 'System.map']:
        target = destination/name
        require(not target.exists() or sha(target) == sha(out/name), 'Refusing artifact replacement')
        shutil.copyfile(out/name, target)
        outputs[name] = {'path': str(target.relative_to(ROOT)), 'sha256': sha(target),
                         'bytes': target.stat().st_size}
    (destination/'embedded.dtb').write_bytes(dt)
    (destination/'kernel.config').write_bytes(config)
    pin = json.loads((ROOT/'config/kernel-ack.json').read_text())
    require(git(WORK/'common', 'rev-parse', 'HEAD') == pin['commit'] and
            not git(WORK/'common', 'status', '--porcelain'), 'Pristine ACK pin changed')
    report = {'status': 'usb_dependency_observation_host_built_not_flash_ready',
              'kernel_commit': pin['commit'], 'target': '//devices/huawei/lya:lya_usb',
              'series_sha256': sha(ROOT/'patches/kernel-ack/series.json'),
              'artifacts': outputs, 'dtb_sha256': sha(destination/'embedded.dtb'),
              'config_sha256': sha(destination/'kernel.config'), 'build_log_sha256': sha(log),
              'source_hashes': {str(p.relative_to(ROOT)): sha(p) for p in inputs},
              'baseline_dt': str(reference.relative_to(ROOT)), 'baseline_properties_preserved': True,
              'spmi_writes_enabled': False, 'pmic_observe_only': True,
              'regulator_registration_requested': False,
              'dwc3_instantiated': False, 'usb_gadget_core_built': True,
              'device_flash_performed': False, 'hardware_boot_verified': False,
              'limitations': ['This target has not passed the MMU/page-table suite for its new layout.',
                              'SMC, MMIO reads and dependency observations have not been tested on ACK hardware.',
                              'USB enumeration, ADB, active clocks/PHY and Android userspace remain unimplemented.']}
    text = json.dumps(report, indent=2)+'\n'
    (ROOT/'reports/kernel-ack-usb-observe-build.json').write_text(text)
    (destination/'manifest.json').write_text(text)
    print('ACK_USB_OBSERVATION_HOST_VERIFIED', destination)


if __name__ == '__main__':
    main()
