#!/usr/bin/env python3
"""Exercise the actual ACK restart and power-off driver with mock hardware."""
import argparse
import hashlib
import json
import subprocess
from sync_ack_build import ROOT, WORK


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--unified-poweroff', action='store_true')
    args = parser.parse_args()
    work = WORK / 'restart-host-tests'
    source = WORK / 'lya-kernel'
    flags = []
    if args.unified_poweroff:
        from ack_unified_display_overlay import KERNEL, stage_poweroff
        source = work / 'unified'
        data = {}
        stage_poweroff(data, KERNEL, {})
        for name, content in data.items():
            path = source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        flags.append('-DLYA_TEST_POWEROFF')
    headers = work / 'include/linux'
    headers.mkdir(parents=True, exist_ok=True)
    for name in ['arm-smccc', 'delay', 'gpio/consumer', 'io', 'module', 'of', 'platform_device', 'reboot', 'slab', 'string']:
        (headers / name).parent.mkdir(parents=True, exist_ok=True)
        (headers / (name + '.h')).write_text('/* mocked by ack-restart-test.c */\n')
    test = ROOT / 'scripts/tests/ack-restart-test.c'
    driver = source / 'drivers/power/reset/lya-restart.c'
    binary = work / 'test'
    subprocess.run(['cc', '-std=c11', '-O1', '-g', '-Wall', '-Wextra', '-Werror',
                    '-Wno-sign-compare', '-fsanitize=address,undefined', '-fno-pie', '-no-pie',
                    *flags, '-I', str(work / 'include'), '-I', str(source), str(test), '-o', str(binary)], check=True)
    result = subprocess.check_output([str(binary)], text=True)
    report = {'status': 'passed_host_only', 'driver_sha256': hashlib.sha256(driver.read_bytes()).hexdigest(),
              'test_sha256': hashlib.sha256(test.read_bytes()).hexdigest(), 'result': result.strip(),
              'sanitizers': ['address', 'undefined'], 'hardware_verified': False}
    if args.unified_poweroff:
        report['poweroff_sha256'] = hashlib.sha256(driver.with_name('lya-poweroff.inc').read_bytes()).hexdigest()
    destination = work / 'unified-poweroff.json' if args.unified_poweroff else ROOT / 'reports/kernel-ack-restart-host-tests.json'
    destination.write_text(json.dumps(report, indent=2) + '\n')
    print(result, end='')


if __name__ == '__main__':
    main()
