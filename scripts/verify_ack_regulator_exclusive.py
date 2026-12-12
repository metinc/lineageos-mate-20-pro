#!/usr/bin/env python3
"""Verify the exact tested regulator correction in the linked resource kernel."""
import json
from pathlib import Path

from verify_ack_ufs_host import check_inputs
from verify_ack_ufs_power import BASE, ROOT, identity, verify_power


def main():
    tests_path=ROOT/'reports/kernel-ack-regulator-exclusive-tests.json'
    compile_path=ROOT/'reports/kernel-ack-regulator-exclusive-compile.json'
    tests=json.loads(tests_path.read_text());compiled=json.loads(compile_path.read_text())
    check_inputs(tests);check_inputs(compiled)
    if tests['stdout']!='ACTUAL_EXCLUSIVE_REGULATOR_TEST_PASS 138 cases\n':
        raise RuntimeError('Exclusive acquisition coverage missing')
    prepared=BASE/'ufs-kernel/drivers/regulator/core.c'
    actual=identity(prepared)['sha256']
    if actual!=tests['patched_core_sha256']:
        raise RuntimeError('Prepared regulator differs from tested correction')
    direct=BASE/'ufs-port/exclusive-tests/full-core/core.patched.c'
    if identity(direct)['sha256']!=actual:
        raise RuntimeError('Direct object compilation used a different core')
    for name,digest in compiled['outputs'].items():
        if identity(ROOT/name)['sha256']!=digest:
            raise RuntimeError('Direct core object changed: '+name)
    symbols=BASE/'bazel-bin/devices/huawei/lya/ufs/lya_ufs_resources/System.map'
    if not any(line.split()[-1]=='_regulator_get_common' for line in symbols.read_text().splitlines()):
        raise RuntimeError('Regulator acquisition missing from linked kernel')
    path=ROOT/'reports/kernel-ack-regulator-exclusive-build.json'
    report=verify_power(BASE/'ufs-port/exclusive-lifecycle-build.log',path)
    report.update(status='exclusive_regulator_status_error_fix_linked_not_device_tested',
                  verifier=identity(Path(__file__)),exclusive_tests=identity(tests_path),
                  full_core_objects=identity(compile_path),tested_regulator_core=identity(prepared),
                  actual_regulator_acquisition_linked=True)
    path.write_text(json.dumps(report,indent=2)+'\n')
    print('ACK_REGULATOR_EXCLUSIVE_BUILD_VERIFIED')


if __name__=='__main__':
    main()
