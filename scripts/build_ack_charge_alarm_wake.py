#!/usr/bin/env python3
"""Build the bounded alarmtimer wake probe against the existing Android sysroot."""
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'work/ack-charge-alarm-wake-v1'
OUT.mkdir(parents=True, exist_ok=True)
source = ROOT / 'scripts/tests/ack-charge-alarm-wake.c'
compiler = ROOT / 'work/android/prebuilts/clang/host/linux-x86/clang-r584948b/bin/clang'
binary = OUT / 'lya-charge-alarm-wake'
command = [str(compiler), '--target=aarch64-linux-android35',
           '--sysroot=' + str(ROOT / 'work/out-vanilla/soong/ndk/sysroot'),
           '-B' + str(ROOT / 'work/ack-mesa-host/crt64'), '-std=gnu11',
           '-O2', '-Wall', '-Wextra', '-Werror', '-fuse-ld=lld',
           str(source), '-o', str(binary)]
subprocess.run(command, check=True)

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

report = {'status': 'bounded_boottime_alarm_probe_built', 'hardware_tested': False,
          'binary': str(binary.relative_to(ROOT)), 'binary_sha256': sha(binary),
          'command': command,
          'inputs': {str(p.relative_to(ROOT)): sha(p)
                     for p in [Path(__file__).resolve(), source, compiler]}}
(ROOT / 'reports/ack-charge-alarm-wake-build.json').write_text(json.dumps(report, indent=2) + '\n')
print('CHARGE_ALARM_WAKE_BUILT', report['binary_sha256'])
