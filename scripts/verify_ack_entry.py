#!/usr/bin/env python3
"""Test the production entry text renderer in AArch64 user-mode emulation."""
import hashlib
import json
import subprocess
from sync_ack_build import ROOT, WORK


def main():
    src = WORK / 'lya-kernel/arch/arm64/kernel'
    work = WORK / 'entry-host-tests'
    work.mkdir(exist_ok=True)
    compiler = WORK / 'prebuilts/clang/host/linux-x86/clang-r584948c/bin/clang'
    tests = ROOT / 'scripts/tests'
    binary = work / 'entry-test'
    subprocess.run([str(compiler), '--target=aarch64-linux-gnu', '-fuse-ld=lld', '-O2',
                    '-Wall', '-Wextra', '-Werror', '-ffreestanding', '-fno-builtin',
                    '-fno-stack-protector', '-nostdlib', '-static', '-Wl,-e,_start',
                    '-I', str(src), '-o', str(binary), str(tests / 'ack-entry-test.c'),
                    str(tests / 'ack-entry-wrapper.S'), str(src / 'lya-entry-text.S')], check=True)
    result = subprocess.check_output(['qemu-aarch64', str(binary)], text=True, timeout=180)
    if not result.startswith('PASS: 35 cases;'):
        raise RuntimeError(result)
    report = {'status': 'passed_renderer_emulation_only', 'result': result.strip(),
              'source_sha256': hashlib.sha256((src / 'lya-entry-text.S').read_bytes()).hexdigest(),
              'font_sha256': hashlib.sha256((src / 'lya-entry-font.inc').read_bytes()).hexdigest(),
              'tests': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in
                        [tests / 'ack-entry-test.c', tests / 'ack-entry-wrapper.S']},
              'limitations': ['Privileged CurrentEL/SCTLR gate is not executed in user-mode QEMU.',
                              'No physical display, MMU handoff or HHEE behavior emulated.']}
    (work / 'result.txt').write_text(result)
    (ROOT / 'reports/kernel-ack-entry-host-tests.json').write_text(json.dumps(report, indent=2) + '\n')
    print(result, end='')


if __name__ == '__main__':
    main()
