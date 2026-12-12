#!/usr/bin/env python3
"""Verify linked cold-boot helpers and the exact tested core error patch."""
import json
from pathlib import Path

from verify_ack_ufs_shared_clocks import BASE, ROOT, identity, verify


def check_inputs(report):
    inputs=report['inputs']
    entries=inputs if isinstance(inputs,list) else [{'path':p,'sha256':s} for p,s in inputs.items()]
    for entry in entries:
        if identity(ROOT/entry['path'])['sha256']!=entry['sha256']:
            raise RuntimeError('Test input changed: '+entry['path'])


def verify_host(log_path=None, report_path=None):
    report_path=report_path or ROOT/'reports/kernel-ack-ufs-host-build.json'
    host_path=ROOT/'reports/kernel-ack-ufs-host-tests.json'
    core_path=ROOT/'reports/kernel-ack-ufs-vops-error-tests.json'
    host=json.loads(host_path.read_text());core=json.loads(core_path.read_text())
    check_inputs(host);check_inputs(core)
    if host['status']!='actual_cold_boot_host_adapter_tests_passed' or core['case_count']!=1207:
        raise RuntimeError('Required test coverage is absent')
    for name,digest in core['tested_patched_core_sha256'].items():
        if identity(BASE/'ufs-kernel'/name)['sha256']!=digest:
            raise RuntimeError('Prepared core differs from actual tested patch: '+name)
    symbol_path=BASE/'bazel-bin/devices/huawei/lya/ufs/lya_ufs_resources/System.map'
    symbols={line.split()[2] for line in symbol_path.read_text().splitlines() if len(line.split())==3}
    required=('lya_ufs_host_ack_init','lya_ufs_host_ack_hce_notify')
    if not all(name in symbols for name in required):
        raise RuntimeError('Cold-boot helpers missing from linked kernel')
    report=verify(log_path or BASE/'ufs-port/host-lifecycle-build.log',report_path)
    report.update(status='cold_boot_host_helpers_and_core_patch_linked_not_device_tested',
                  verifier=identity(Path(__file__)),host_tests=identity(host_path),
                  core_tests=identity(core_path),linked_host_helpers=list(required),
                  tested_core_matches_built_source=True,
                  platform_driver_registered=False,storage_io_tested=False)
    report['limits'] += ['Host helpers are linked but no variant invokes them yet.',
                         'Hardware integration of the shared PMIC/supply lifecycle, IRQ and DMA remains open.']
    report_path.write_text(json.dumps(report,indent=2)+'\n')
    print('ACK_UFS_HOST_BUILD_VERIFIED')
    return report


if __name__=='__main__':
    verify_host()
