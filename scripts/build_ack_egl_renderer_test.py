#!/usr/bin/env python3
"""Build loader-level Android EGL probes for both product ABIs."""
import hashlib
import json
import subprocess
from pathlib import Path
from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'device/huawei/lya/ack/display/lya-egl-renderer-test.c'
COMPILER = ROOT / 'work/android/prebuilts/clang/host/linux-x86/clang-r584948b/bin/clang'
SYSROOT = ROOT / 'work/out-vanilla/soong/ndk/sysroot'
OUT = ROOT / 'work/ack-egl-fallback-test'


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    artifacts = {}
    for abi, target, machine, interp in (
        ('64', 'aarch64-linux-android31', 'EM_AARCH64', '/system/bin/linker64'),
        ('32', 'armv7a-linux-androideabi31', 'EM_ARM', '/system/bin/linker'),
    ):
        output = OUT / ('egl-test-' + abi)
        subprocess.run([str(COMPILER), '--target=' + target, '--sysroot=' + str(SYSROOT),
                        '-B' + str(ROOT / ('work/ack-mesa-host/crt' + abi)),
                        '-fuse-ld=lld', '-std=gnu11', '-O2', '-Wall', '-Wextra', '-Werror',
                        str(SOURCE), '-lEGL', '-lGLESv2', '-o', str(output)], check=True)
        with output.open('rb') as stream:
            elf = ELFFile(stream)
            assert elf.elfclass == int(abi) and elf['e_machine'] == machine
            assert next(p for p in elf.iter_segments() if p['p_type'] == 'PT_INTERP').get_interp_name() == interp
            tags = list(elf.get_section_by_name('.dynamic').iter_tags())
            needed = [t.needed for t in tags if t.entry.d_tag == 'DT_NEEDED']
            assert {'libEGL.so', 'libGLESv2.so', 'libc.so'} <= set(needed)
            assert not any(t.entry.d_tag in ('DT_RPATH', 'DT_RUNPATH') for t in tags)
        artifacts[abi] = {'path': str(output.relative_to(ROOT)), 'sha256': sha(output), 'needed': needed}
    report = {'status': 'android_egl_loader_probe_built_not_device_tested',
              'source': str(SOURCE.relative_to(ROOT)), 'source_sha256': sha(SOURCE),
              'compiler_sha256': sha(COMPILER), 'artifacts': artifacts,
              'limits': ['Pbuffer clear/readback tests the renderer selection in this process, not SurfaceFlinger scanout.',
                         'Compilation is not hardware execution.']}
    (ROOT / 'reports/ack-egl-renderer-probe-build.json').write_text(json.dumps(report, indent=2) + '\n')
    print('ANDROID_EGL_LOADER_PROBES_BUILT', ','.join(artifacts))


if __name__ == '__main__':
    main()
