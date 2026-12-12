#!/usr/bin/env python3
"""Build the native offscreen EGL probe and its private Android loader bundle."""
import argparse
import gzip
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile

from ack_kbase_probe import ROOT, sha

WORK = ROOT / 'work'
BIONIC = WORK / 'ack-mesa-host/gpu-diag-bundle-v2'
MODERN = WORK / 'out-vanilla/target/product/lya'
GAPPS_BUILD = WORK / 'out-gapps'
GAPPS = GAPPS_BUILD / 'target/product/lya_ack'
ANDROID = WORK / 'android'
EMUI = WORK / 'reference/huawei-emui12-142/radio-partitions/vendor/lib64'
GLES = EMUI / 'egl/libGLES_mali.so'
MINIGBM = GAPPS / 'vendor/lib64/libminigbm_gralloc.so'
GLES_SHA256 = '7bf066781ce39b881d4af23a7783121b577c0e5d3553a89254942eddbfea5c75'


def dependencies():
    paths = (BIONIC / 'lib64', GAPPS / 'vendor/lib64', MODERN / 'system/lib64',
             MODERN / 'apex/com.android.art/lib64', EMUI)
    libraries = {'libGLES_mali.so': GLES, MINIGBM.name: MINIGBM}
    pending = list(libraries.values())
    while pending:
        sections = subprocess.check_output(['readelf', '-d', str(pending.pop())], text=True)
        for name in re.findall(r'NEEDED.*\[(.*?)\]', sections):
            if name in libraries:
                continue
            picked = next((path / name for path in paths if (path / name).is_file()), None)
            if picked is None:
                raise ValueError(f'Native EGL probe dependency missing: {name}')
            libraries[name] = picked.resolve()
            pending.append(libraries[name])
    return libraries


COMPILER = ANDROID / 'prebuilts/clang/host/linux-x86/clang-r584948b/bin/clang'
SYSROOT = WORK / 'out-vanilla/soong/ndk/sysroot'
GPU = ROOT / 'device/huawei/lya/ack/gpu'


def flags(target, *, android=ANDROID, sysroot=SYSROOT):
    return [f'--target={target}', f'--sysroot={sysroot}',
            '-I' + str(android / 'external/libdrm/include/drm'), '-Wall', '-Wextra', '-Werror', '-O2']


def cxx_flags(target, *, android=ANDROID, sysroot=SYSROOT, android_out=GAPPS_BUILD):
    android_headers = ('external/minigbm/cros_gralloc', 'hardware/libhardware/include_all',
                       'frameworks/native/libs/nativebase/include',
                       'frameworks/native/libs/nativewindow/include', 'system/core/libsystem/include',
                       'system/core/libcutils/include', 'system/memory/libdmabufheap/include',
                       'system/logging/liblog/include', 'system/libbase/include',
                       'frameworks/native/libs/binder/ndk/include_cpp',
                       'frameworks/native/libs/binder/ndk/include_ndk',
                       'frameworks/native/libs/binder/ndk/include_platform')
    aidl = (android_out / 'soong/.intermediates/hardware/interfaces/graphics/common/aidl'
            / 'android.hardware.graphics.common-V7-ndk-source/gen/include')
    compiler = android / COMPILER.relative_to(ANDROID)
    return [str(compiler.with_name('clang++')), *flags(target, android=android, sysroot=sysroot),
            *(f'-isystem{android / path}' for path in android_headers),
            '-std=c++20', '-isystem' + str(compiler.parents[1] / 'include/c++/v1'),
            '-isystem' + str(aidl)]


def build_adapter(front, original, source, cxx):
    shutil.copyfile(source, original)
    subprocess.run(['patchelf', '--set-soname', original.name, str(original)], check=True)
    subprocess.run([*cxx, '-shared', '-fPIC', '-Wl,-soname,' + front.name,
                    '-Wl,-rpath,$ORIGIN', str(GPU / 'mali-linear-image.cpp'),
                    '-Wl,--no-as-needed', str(original), '-ldl', '-o', str(front)], check=True)


def build(output, native_buffer_adapter=False):
    if sha(GLES) != GLES_SHA256:
        raise ValueError('The Huawei renderer does not match the retained EMUI 12.0.0.142 image')
    libraries = dependencies()
    target = 'aarch64-linux-android35'
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        test = Path(temp) / 'egl-probe'
        c_obj = Path(temp) / 'egl-probe.o'
        subprocess.run([str(COMPILER), *flags(target), '-c', str(GPU / 'egl-probe.c'),
                        '-o', str(c_obj)], check=True)
        cxx = [*cxx_flags(target), '-DANDROID_API_LEVEL=35', '-DHAS_DMABUF_SYSTEM_HEAP',
               '-B' + str(WORK / 'ack-mesa-host/crt64'), '-L' + str(BIONIC / 'lib64')]
        subprocess.run([*cxx, str(GPU / 'egl-probe-minigbm.cpp'), str(c_obj),
                        str(MINIGBM), '-ldl', '-o', str(test)], check=True)
        if native_buffer_adapter:
            original = Path(temp) / 'libGLES_huawei_r18.so'
            shim = Path(temp) / GLES.name
            shared_crt = SYSROOT / 'usr/lib/aarch64-linux-android/31'
            build_adapter(shim, original, GLES, [*cxx, '-B' + str(shared_crt)])
            libraries[GLES.name] = shim
            libraries[original.name] = original
        members = {'bin/linker64': (BIONIC / 'bin/linker64').resolve(), 'bin/egl-probe': test}
        members.update({'lib64/' + name: path for name, path in libraries.items()})
        staged = Path(temp) / 'bundle.tar.gz'
        with (staged.open('wb') as stream,
              gzip.GzipFile(filename='', fileobj=stream, mode='wb', mtime=0) as compressed):
            with tarfile.open(fileobj=compressed, mode='w') as archive:
                for name, path in sorted(members.items()):
                    member = tarfile.TarInfo(name)
                    member.size = path.stat().st_size
                    member.mode = 0o755 if name.startswith('bin/') else 0o644
                    with path.open('rb') as binary:
                        archive.addfile(member, binary)
        staged.rename(output)
    print(f'EGL probe bundle {output.relative_to(ROOT)} SHA-256 {sha(output)}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--native-buffer-adapter', action='store_true',
                        help='Translate supported native buffers to the renderer DMA-BUF import API')
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to(WORK) or output.exists():
        parser.error('Choose a new bundle path inside work/')
    output.parent.mkdir(parents=True, exist_ok=True)
    build(output, args.native_buffer_adapter)


if __name__ == '__main__':
    main()
