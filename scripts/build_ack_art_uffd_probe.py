#!/usr/bin/env python3
"""Build a static ARM64 feature probe; no device action or hardware claim."""
import hashlib
import json
from pathlib import Path
import subprocess

from prepare_ack_recovery_runtime import elf_info

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'work/kernel-ack-6.18'


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    out = BASE / 'uffd-probe'
    out.mkdir(exist_ok=True)
    source = ROOT / 'device/huawei/lya/ack/runtime/uffd-probe.c'
    compiler = BASE / 'prebuilts/clang/host/linux-x86/clang-r584948c/bin/clang'
    binary = out / 'lya-uffd-probe'
    dependencies = out / 'lya-uffd-probe.d'
    command = [str(compiler), '--target=aarch64-linux-gnu', '-O2', '-Wall', '-Wextra', '-Werror',
               '-ffreestanding', '-fno-builtin', '-fno-stack-protector', '-nostdlib', '-static', '-fuse-ld=lld',
               '-Wl,--build-id=none,-e,_start,-z,noexecstack,-z,max-page-size=4096',
               '-MD', '-MF', str(dependencies),
               '-I' + str(BASE / 'android-boot/primitives/uapi/include'), str(source), '-o', str(binary)]
    subprocess.run(command, check=True)
    info = elf_info(binary)
    assert not info['needed'] and not info['interpreter']
    reference = ROOT / 'work/android/art/runtime/gc/collector/mark_compact.cc'
    headers = [Path(p).resolve() for p in dependencies.read_text().replace('\\\n', ' ').split(':', 1)[1].split()]
    assert all(p.is_relative_to(ROOT) for p in headers)
    report = dict(status='static_arm64_art_uffd_feature_probe_built_not_device_verified',
                  binary={'path': str(binary.relative_to(ROOT)), 'sha256': sha(binary),
                          'bytes': binary.stat().st_size, 'elf': info},
                  inputs={str(p.relative_to(ROOT)): sha(p) for p in [Path(__file__), source, compiler, reference, *headers]},
                  compile_command=command,
                  scope='Actual anonymous MREMAP_DONTUNMAP and user-mode-only userfaultfd API/SIGBUS '
                        'feature probes; not a complete ART GC or SIGBUS delivery test.')
    (ROOT / 'reports/kernel-ack-art-uffd-probe-build.json').write_text(json.dumps(report, indent=2) + '\n')
    print(report['binary'])


if __name__ == '__main__':
    main()
