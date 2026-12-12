#!/usr/bin/env python3
"""Build the LYA torch provider against the frozen Android camera interfaces."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import argparse
import subprocess

from build_ack_gnss_hal import ANDROID, OUT, ROOT

HAL = ROOT / 'device/huawei/lya/ack/camera'
BINARY = 'android.hardware.camera.provider-V4-service'
INTERFACES = {
    'camera/provider': ('camera.provider', 4),
    'camera/device': ('camera.device', 4),
    'camera/common': ('camera.common', 1),
    'camera/metadata': ('camera.metadata', 3),
    'common': ('common', 2),
    'common/fmq': ('common.fmq', 1),
    'graphics/common': ('graphics.common', 7),
}


def build_hal(out):
    clang = ANDROID / 'prebuilts/clang/host/linux-x86/clang-r584948b/bin/clang'
    interfaces = ANDROID / 'hardware/interfaces'
    aidl = OUT / 'host/linux-x86/bin/aidl'
    roots = {interfaces / path / 'aidl/aidl_api' / ('android.hardware.' + name) / str(version):
             version for path, (name, version) in INTERFACES.items()}
    generated = out / 'generated'
    generated.mkdir(exist_ok=True)
    for api, version in roots.items():
        subprocess.run([
            aidl, '--lang=ndk', '--structured', '--stability=vintf',
            f'--version={version}', '--hash=' + (api / '.hash').read_text().strip(),
            *('-I' + str(path) for path in roots), '-o' + str(generated), '-h' + str(generated),
            *sorted(api.rglob('*.aidl')),
        ], check=True)

    binder = ANDROID / 'frameworks/native/libs/binder/ndk'
    media = ANDROID / 'system/media'
    flags = [
        '--target=aarch64-linux-android35', '--sysroot=' + str(OUT / 'soong/ndk/sysroot'),
        '-B' + str(ROOT / 'work/ack-mesa-host/crt64'), '-O2', '-fvisibility=hidden',
        *('-I' + str(path) for path in (
            generated, binder / 'include_cpp', binder / 'include_ndk', binder / 'include_platform',
            media / 'camera/include', media / 'private/camera/include',
            ANDROID / 'system/logging/liblog/include',
            ANDROID / 'system/core/libcutils/include',
        )),
    ]
    cpp = [
        clang.with_name('clang++'), *flags, '-std=c++20', '-DBINDER_STABILITY_SUPPORT',
        '-D__ANDROID_VENDOR__', '-ffunction-sections', '-fdata-sections',
        '-isystem', clang.parents[1] / 'include/c++/v1',
    ]
    sources = [HAL / 'TorchProvider.cpp', *sorted(generated.rglob('*.cpp'))]
    objects = [out / f'torch-{index}.o' for index in range(len(sources))]
    metadata = out / 'camera_metadata.o'
    with ThreadPoolExecutor(max_workers=24) as pool:
        jobs = [pool.submit(subprocess.run, [*cpp, '-c', src, '-o', obj], check=True)
                for src, obj in zip(sources, objects)]
        jobs.append(pool.submit(subprocess.run, [
            clang, *flags, '-c', media / 'camera/src/camera_metadata.c', '-o', metadata,
        ], check=True))
        for job in jobs:
            job.result()

    libraries = OUT / 'target/product/lya/system/lib64'
    binary = out / BINARY
    subprocess.run([
        *cpp, *objects, metadata, '-L' + str(libraries), '-Wl,-rpath-link,' + str(libraries),
        '-lbinder_ndk', '-llog', '-Wl,--gc-sections', '-o', binary,
    ], check=True)
    return binary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    out = parser.parse_args().output.resolve()
    if not out.is_relative_to(ROOT / 'work'):
        parser.error('output must be under work/')
    out.mkdir(parents=True, exist_ok=True)
    print(build_hal(out))
