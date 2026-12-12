#!/usr/bin/env python3
"""Build a RAM-only framebuffer-object diagnostic; no KMS programming."""
import json
from pathlib import Path
import subprocess

from build_ack_gpu_dmabuf_test import ROOT, WORK, SYSROOT, COMPILER, sha, verify_uapi
from elftools.elf.elffile import ELFFile


def main():
    source = ROOT / 'device/huawei/lya/ack/display/lya-drm-fb-bounds-test.c'
    binary = WORK / 'lya-drm-fb-bounds-test'
    uapi = verify_uapi()
    command = [str(COMPILER), '--target=aarch64-linux-android31',
               '--sysroot=' + str(SYSROOT), '-B' + str(WORK / 'crt64'),
               '-fuse-ld=lld', '-std=gnu11', '-O2',
               '-Wall', '-Wextra', '-Werror', str(source), '-o', str(binary)]
    subprocess.run(command, check=True)
    with binary.open('rb') as stream:
        elf = ELFFile(stream)
        assert elf['e_machine'] == 'EM_AARCH64' and elf.elfclass == 64
        assert next(p for p in elf.iter_segments() if p['p_type'] == 'PT_INTERP').get_interp_name() == '/system/bin/linker64'
    report = {'status': 'built_not_device_tested', 'command': command, 'uapi_sha256': uapi,
              'source': {'path': str(source.relative_to(ROOT)), 'sha256': sha(source)},
              'binary': {'path': str(binary.relative_to(ROOT)), 'sha256': sha(binary)}}
    output = ROOT / 'reports/ack-drm-fb-bounds-test-build.json'
    output.write_text(json.dumps(report, indent=2) + '\n')
    print('ACK_DRM_FB_BOUNDS_TEST_BUILT', sha(binary))


if __name__ == '__main__':
    main()
