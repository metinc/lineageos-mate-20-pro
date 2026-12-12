#!/usr/bin/env python3
"""Run actual DRM demo logic against mocked syscalls; no real device is opened."""
import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'work/kernel-ack-6.18/display-port'


def main():
    source = ROOT / 'device/huawei/lya/ack/display/lya-drm-demo-test.c'
    executable = OUT / 'demo-host-test'
    subprocess.run(['cc', '-std=gnu11', '-O1', '-Wall', '-Wextra', '-Werror',
                    '-fno-builtin', '-ffreestanding', '-fsanitize=address,undefined',
                    '-I' + str(OUT / 'uapi/include'), str(source), '-o', str(executable)], check=True)
    output = subprocess.check_output([str(executable)], text=True,
                                     env={**os.environ, 'ASAN_OPTIONS': 'detect_leaks=0'})
    inputs = [source, source.with_name('lya-drm-demo.c'), Path(__file__)]
    report = dict(status='actual_drm_demo_with_mock_syscalls_passed',
                  case_count=int(output.split()[1]), stdout=output,
                  inputs={str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs},
                  limits=['Actual demo control flow and pixels with fake DRM/syscalls, not a kernel/device test.',
                          'No host DRM device was opened or mapped.'])
    (ROOT / 'reports/kernel-ack-display-demo-tests.json').write_text(json.dumps(report, indent=2) + '\n')
    print(output, end='')


if __name__ == '__main__':
    main()
