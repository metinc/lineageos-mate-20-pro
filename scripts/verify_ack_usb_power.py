#!/usr/bin/env python3
"""Validate the unconsumed USB power dependency build; never packages/flashes."""
import gzip
import json
import shutil
import struct
import subprocess

from collect_lya_usb_reference import fdt_nodes
from sync_ack_build import ROOT, WORK
from verify_ack_early import require, sha


def settings(path):
    return {line for line in path.read_text().splitlines() if line.startswith('CONFIG_') or
            (line.startswith('# CONFIG_') and line.endswith(' is not set'))}


def main():
    subprocess.run(['python3', str(ROOT/'scripts/prepare_ack_device.py')], check=True)
    out = WORK/'bazel-bin/devices/huawei/lya/lya_usb_power'
    raw = (out/'Image').read_bytes()
    require(gzip.decompress((out/'Image.gz').read_bytes()) == raw, 'gzip/Image differs')
    require(raw[56:60] == b'ARM\x64', 'Invalid ARM64 magic')
    offset, size, flags = struct.unpack_from('<3Q', raw, 8)
    require(offset == 0x80000 and flags & 7 == 2 and len(raw) <= size and
            offset+size < 0x10000000, 'Invalid LYA placement')
    start = raw.index(b'IKCFG_ST')+8
    config = gzip.decompress(raw[start:raw.index(b'IKCFG_ED', start)])
    require(config == (WORK/'bazel-bin/devices/huawei/lya/lya_usb_power_config/out_dir/.config').read_bytes(),
            'Embedded/build config differs')
    device = ROOT/'device/huawei/lya/ack'
    lines = set(config.decode().splitlines())
    for fragment in ['lya_screen.fragment', 'lya_usb_power.fragment']:
        require(settings(device/fragment) <= lines, 'Fragment differs: '+fragment)
    # Kleaf rejects conflicting fragment values. The self-contained power
    # fragment must retain every shared USB setting except its selected DT.
    shared = {s for s in settings(device/'lya_usb.fragment') if not s.startswith('CONFIG_BUILTIN_DTB_NAME=')}
    require(shared <= settings(device/'lya_usb_power.fragment'), 'USB scaffold settings diverged')
    for setting in ['CONFIG_CFI=y', 'CONFIG_SHADOW_CALL_STACK=y', '# CONFIG_MODULES is not set']:
        require(setting in lines, 'Missing protection: '+setting)
    symbols = {p[2]: int(p[0], 16) for line in (out/'System.map').read_text().splitlines()
               if len(p := line.split()) == 3}
    for name in ['lya_hwlocks_probe', 'lya_voltage_probe', 'lya_abb_clock_probe',
                 'lya_usb_voltage_enable', 'lya_usb_voltage_disable']:
        require(name in symbols, 'Missing linked provider: '+name)
    pos = symbols['__dtb_start']-symbols['_text']
    magic, length = struct.unpack_from('>II', raw, pos)
    require(magic == 0xd00dfeed and 0 < length < 0x10000, 'Invalid DT')
    dt = raw[pos:pos+length]
    nodes = fdt_nodes(dt)
    for path, props in fdt_nodes((ROOT/'artifacts/kernel-ack-screen-75bf78a85959/embedded.dtb').read_bytes()).items():
        require(nodes.get(path) == props, 'Known-good board property changed: '+path)
    require('hisilicon,allow-writes' not in nodes['/spmi'], 'SPMI writes must remain disabled')
    require('hisilicon,observe-only' in nodes['/spmi/pmic@9'], 'PMIC must remain observe-only')
    require(nodes['/usb-abb-clock']['status'] == b'disabled\0', 'ABB must remain unconsumed/disabled')
    voltage = nodes['/usb-voltage@fff31000']
    require(voltage['compatible'] == b'hisilicon,kirin980-usb-voltage\0' and
            voltage['reg'] == struct.pack('>8I', 0, 0xfff31000, 0, 0x1000,
                                         0, 0xe896b000, 0, 0x1000), 'Wrong voltage/IPC resource')
    bank = nodes['/syscon@e8a09000']
    require(bank['compatible'] == b'hisilicon,kirin980-hwspinlock\0' and
            bank['reg'] == struct.pack('>4I', 0, 0xe8a09000, 0, 0x1000), 'Wrong lock bank')
    require(voltage['hwlocks'] == bank['phandle']+struct.pack('>I', 19), 'Wrong voltage lock')
    for path, props in nodes.items():
        require(b'snps,dwc3' not in props.get('compatible', b'').split(b'\0'), 'DWC3 must remain absent')
        require('hisilicon,usb-voltage' not in props, 'No power consumer is allowed yet: '+path)
    log = WORK/'usb-power-build.log'
    require('Build completed successfully' in log.read_text(), 'No successful power build')
    archive = ROOT/'artifacts/kernel-ack-screen-75bf78a85959/diag-init.cpio'
    require(sha(archive) == '5067ac7db925c76c89e26db62d9e82d7cb371ffb6aeb432aefc6b1c9be6d4d14' and
            archive.read_bytes() in raw, 'Diagnostic initramfs changed')
    destination = ROOT/'artifacts'/('kernel-ack-usb-power-'+sha(out/'Image')[:12])
    destination.mkdir(exist_ok=True)
    outputs = {}
    for name in ['Image', 'Image.gz', 'vmlinux', 'System.map']:
        target = destination/name
        require(not target.exists() or sha(target) == sha(out/name), 'Artifact replacement refused')
        shutil.copyfile(out/name, target)
        outputs[name] = {'path': str(target.relative_to(ROOT)), 'sha256': sha(target)}
    (destination/'embedded.dtb').write_bytes(dt)
    (destination/'kernel.config').write_bytes(config)
    series = json.loads((ROOT/'patches/kernel-ack/series.json').read_text())
    inputs = [device/n for n in ['BUILD.bazel', 'lya_screen.fragment', 'lya_usb_power.fragment',
                                 'kirin980-lya-usb-power.dts']]
    inputs += [ROOT/p for p in sorted(set(series['copies'].values()))
               if p.startswith('device/huawei/lya/ack/usb/')]
    inputs.append(ROOT/'scripts/verify_ack_usb_power.py')
    report = {'status': 'usb_power_dependencies_host_built_not_flash_ready',
              'target': 'lya_usb_power', 'artifacts': outputs,
              'series_sha256': sha(ROOT/'patches/kernel-ack/series.json'),
              'build_log_sha256': sha(log), 'dt_sha256': sha(destination/'embedded.dtb'),
              'config_sha256': sha(destination/'kernel.config'),
              'source_hashes': {str(p.relative_to(ROOT)): sha(p) for p in inputs},
              'spmi_writes_allowed': False, 'abb_node_enabled': False,
              'voltage_consumers': 0, 'dwc3_instantiated': False,
              'hardware_tested': False, 'early_boot_layout_tested': False,
              'limits': ['This new layout has not passed the MMU suite or run on hardware.',
                         'Host transaction tests do not prove firmware completion on the phone.',
                         'No USB PHY, reset manager, gadget enumeration or ADB runtime is connected.']}
    text = json.dumps(report, indent=2)+'\n'
    (ROOT/'reports/kernel-ack-usb-power-build.json').write_text(text)
    (destination/'manifest.json').write_text(text)
    print('ACK_USB_POWER_DEPENDENCIES_HOST_VERIFIED', destination)


if __name__ == '__main__':
    main()
