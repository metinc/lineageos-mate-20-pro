#!/usr/bin/env python3
"""Check independent CFC/USB votes and inherited CFC clock ownership on host."""
import hashlib
import json
import os
from pathlib import Path
import subprocess

from sync_ack_build import ROOT, WORK


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    out = WORK / 'tee-port/power-tests'
    out.mkdir(parents=True, exist_ok=True)
    usb = ROOT / 'device/huawei/lya/ack/usb'
    linux = out / 'include/linux'
    linux.mkdir(parents=True, exist_ok=True)
    (linux / 'types.h').write_text('#pragma once\n#include <stdint.h>\n#include <stdbool.h>\n'
                                  'typedef uint16_t u16; typedef uint32_t u32; typedef uint64_t u64;\n')
    (linux / 'errno.h').write_text('#include <asm-generic/errno.h>\n#define EPROBE_DEFER 517\n')
    (linux / 'math64.h').write_text('#include <linux/types.h>\n'
                                   'static inline u64 div64_u64(u64 a, u64 b) { return a / b; }\n')
    env = dict(os.environ, ASAN_OPTIONS='detect_leaks=0')
    results = {}
    for name, expected in [
        ('voltage', 'CFC_VOLTAGE_PASS interleavings=64 fault_cases=8'),
        ('clock', 'CFC_CLOCK_PASS scenarios=6 clock_register_writes=0'),
    ]:
        binary = out / name
        source = ROOT / f'scripts/tests/ack-cfc-{name}-test.c'
        subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-pedantic',
                        '-fsanitize=address,undefined', '-fno-omit-frame-pointer',
                        '-fno-pie', '-no-pie', '-I'+str(linux.parent), '-I'+str(usb),
                        str(source), '-o', str(binary)], check=True)
        run = subprocess.run([str(binary)], text=True, capture_output=True, env=env, check=True)
        (out / f'{name}.log').write_text(run.stdout + run.stderr)
        assert run.stdout.strip() == expected, run.stdout
        assert not run.stderr, run.stderr
        results[name] = {'result': 'pass', 'output': run.stdout.strip()}
    for name in ['voltage', 'gates']:
        run = subprocess.run(['python3', str(usb / f'lya-usb-{name}-test.py')],
                             text=True, capture_output=True, env=env)
        if run.returncode:
            raise RuntimeError(run.stdout + run.stderr)
        results[f'usb_{name}_regression'] = json.loads(run.stdout)
        assert not run.stderr, run.stderr
    inputs = sorted(set([*usb.glob('lya-usb-voltage*'), *usb.glob('lya-usb-gates*'),
                         *usb.glob('lya-cfc-clock*'), *usb.glob('lya-ufs-clock*'),
                         *ROOT.glob('scripts/tests/ack-cfc-*-test.c'), Path(__file__).resolve()]))
    report = {
        'result': 'pass',
        'scope': 'Production voltage and clock transactions with hostile mocked IO; no CFC hardware activation or firmware call.',
        'sanitizers': ['address', 'undefined'],
        'results': results,
        'inputs_sha256': {str(p.relative_to(ROOT)): sha(p) for p in inputs},
        'hardware_validated': False,
        'hardware_activation_tested': False,
        'critical_power_management_complete': False,
    }
    destination = ROOT / 'reports/kernel-ack-trustedcore-power-tests.json'
    destination.write_text(json.dumps(report, indent=2) + '\n')
    print('ACK_CFC_POWER_TESTS_PASS independent_votes=64 fault_cases=8 clock_scenarios=6')


if __name__ == '__main__':
    main()
