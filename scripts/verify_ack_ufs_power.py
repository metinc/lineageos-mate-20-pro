#!/usr/bin/env python3
"""Verify the supply helper build without enabling writes on the phone."""
import json
from pathlib import Path
import struct

from collect_lya_usb_reference import fdt_nodes
from verify_ack_ufs_host import BASE, ROOT, check_inputs, identity, verify_host


def verify_power(log_path=None, report_path=None):
    supply_path=ROOT/'reports/kernel-ack-ufs-supply-tests.json'
    supply=json.loads(supply_path.read_text())
    check_inputs(supply)
    if 'ACTUAL_REGULATOR_VCC_CYCLE_PASS 139 cases' not in supply['stdout']:
        raise RuntimeError('Supply-cycle coverage missing')
    out=BASE/'bazel-bin/devices/huawei/lya/ufs/lya_ufs_resources'
    symbols={line.split()[2]:int(line.split()[0],16) for line in (out/'System.map').read_text().splitlines()
             if len(line.split())==3}
    if 'lya_ufs_vcc_ack_cycle' not in symbols or 'regulator_hardware_enable' not in symbols:
        raise RuntimeError('Regulator-backed cycle missing from linked kernel')
    raw=(out/'Image').read_bytes();offset=symbols['__dtb_start']-symbols['_text']
    magic,size=struct.unpack_from('>II',raw,offset)
    if magic!=0xd00dfeed:
        raise RuntimeError('Missing DT')
    nodes=fdt_nodes(raw[offset:offset+size])
    if any('hisilicon,allow-writes' in props or 'hisilicon,enable-ufs-power-control' in props or
           b'hi6421v700-lya-usb-ufs-active' in props.get('compatible',b'') for props in nodes.values()):
        raise RuntimeError('Resource-only DT unexpectedly enables PMIC writes')
    path=report_path or ROOT/'reports/kernel-ack-ufs-power-build.json'
    report=verify_host(log_path or BASE/'ufs-port/power-lifecycle-build.log',path)
    report.update(status='shared_pmic_and_exclusive_vcc_helpers_linked_not_device_tested',
                  verifier=identity(Path(__file__)),supply_tests=identity(supply_path),
                  exclusive_regulator_core_body_host_tested=True,
                  regulator_vcc_cycle_linked=True,pmic_writes_enabled_by_dtb=False)
    report['limits'] += ['Exclusive regulator acquisition and supplier device link remain platform-variant obligations.',
                         'The SPMI write gate and active provider are intentionally absent from this resource DT.',
                         'Regmap locking does not establish exclusion against external firmware writers.']
    path.write_text(json.dumps(report,indent=2)+'\n')
    print('ACK_UFS_POWER_BUILD_VERIFIED')
    return report


if __name__=='__main__':
    verify_power()
