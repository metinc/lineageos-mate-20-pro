#!/usr/bin/env python3
"""Inspect saved LYA UFS dependencies; no device access or build mutations."""
import hashlib
import json
from pathlib import Path
import struct

from collect_lya_usb_reference import fdt_nodes

ROOT = Path(__file__).resolve().parents[1]
OLD = ROOT/'work/kernel-screen-log/kernel/source'
ACK = ROOT/'work/kernel-ack-6.18/common'


def evidence(path):
    return {'path': str(path.relative_to(ROOT)),
            'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}


def cells(value):
    if len(value) % 4:
        raise ValueError('Non-cell-aligned property')
    return list(struct.unpack('>'+str(len(value)//4)+'I', value))


def main():
    live = ROOT/'work/kernel-ack-6.18/device-reference/live.dtb'
    nodes = fdt_nodes(live.read_bytes())
    found = [(p, n) for p, n in nodes.items()
             if b'hisilicon,kirin-ufs' in n.get('compatible', b'').split(b'\0')]
    if len(found) != 1:
        raise ValueError('Expected exactly one captured Kirin UFS node')
    path, node = found[0]
    handles = {cells(n['phandle'])[0]: p for p, n in nodes.items() if 'phandle' in n}
    properties = {}
    for key, value in node.items():
        if key in {'compatible', 'status', 'clock-names'}:
            properties[key] = value.rstrip(b'\0').decode().split('\0')
        elif key in {'reg', 'interrupts', 'clocks', 'vcc-supply', 'reset_retry_max',
                     'timer-interrupt-index', 'interrupt-parent'}:
            properties[key] = cells(value)
        elif not value:
            properties[key] = True
    dependencies = {}
    for prop in ['clocks', 'vcc-supply', 'interrupt-parent']:
        if prop in properties:
            # Retain the complete cells above; only the first cell is a phandle.
            handle = properties[prop][0]
            target = handles.get(handle)
            if target is None:
                raise ValueError('Unresolved '+prop)
            dependencies[prop] = {'first_provider': target,
                                  'compatible': nodes[target].get('compatible', b'').rstrip(b'\0').decode().split('\0')}
    config = ROOT/'work/kernel-screen-log/out/.config'
    lines = set(config.read_text().splitlines())
    variants = sorted(line for line in lines if line.startswith('CONFIG_SCSI_UFS_') and line.endswith('=y'))
    if 'CONFIG_SCSI_UFS_CANCER=y' not in lines:
        raise ValueError('Reference build changed UFS variant; review required')
    makefile = OLD/'drivers/scsi/ufs/Makefile'
    if 'obj-$(CONFIG_SCSI_UFS_CANCER) += ufs-cancer.o' not in makefile.read_text():
        raise ValueError('Unexpected source selection')
    driver = ACK/'drivers/ufs/host/ufs-hisi.c'
    compatibles = ['hisilicon,hi3660-ufs', 'hisilicon,hi3670-ufs']
    if any(c not in driver.read_text() for c in compatibles):
        raise ValueError('ACK matching table changed; review required')
    paths = [live, config, makefile, driver, ACK/'drivers/ufs/host/ufs-hisi.h',
             OLD/'drivers/scsi/ufs/ufs-cancer.c', OLD/'drivers/scsi/ufs/ufs-kirin.c',
             OLD/'drivers/scsi/ufs/ufs-kirin.h', OLD/'drivers/scsi/ufs/ufs-kirin-hisi-mphy.c',
             OLD/'arch/arm64/boot/dts/auto-generate/config/kirin980/kirin980_ufs.dtsi']
    report = {
        'status': 'saved_reference_source_contract_inspected_not_hardware_tested',
        'device_actions': 0, 'kernel_changes': 0,
        'captured_fdt_node': path, 'captured_properties': properties,
        'captured_first_provider_dependencies': dependencies,
        'reference_build_enabled_ufs_symbols': variants,
        'selected_reference_soc_source': 'drivers/scsi/ufs/ufs-cancer.c',
        'selection_basis': 'Saved reference build config plus its source Makefile; not a new live config read.',
        'ack_existing_compatibles': compatibles,
        'port_requirements': [
            'Implement a Kirin980 variant against the ACK UFS core; do not relabel as Hi3670.',
            'Resolve the captured clock, regulator, interrupt and reset dependencies.',
            'Translate the selected cancer SoC sequence, including PHY SRAM and power-gating differences.',
            'Resolve safe PMIC clock control through the existing firmware/SPMI access contract.',
            'Review Huawei M-PHY setup and firmware requirements separately from standard UFS HCI.',
            'Keep first block-access trial read-only and verify known partition hashes before Android mounts.',
        ],
        'limitations': [
            'Saved reference FDT and build config are historical evidence, not a fresh state capture.',
            'The cancer source has a no-op regulator initializer; the effective vcc path must be traced in the UFS core.',
            'Source comments disagree about PMIC reference frequency; the correct value needs register definitions and runtime evidence.',
            'No UFS probe, link startup, DMA transfer, storage access or encryption support is demonstrated in ACK.',
        ],
        'inputs': [evidence(p) for p in paths],
    }
    destination = ROOT/'reports/kernel-ack-ufs-source-contract.json'
    destination.write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({'report': str(destination.relative_to(ROOT)),
                      'node': path, 'reference_variant': 'cancer',
                      'dependencies': dependencies}, indent=2))


if __name__ == '__main__':
    main()
