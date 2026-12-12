#!/usr/bin/env python3
"""Build the Android 17 LSM6DSM HAL against the frozen Sensors AIDL v3."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess

from build_ack_gnss_hal import ANDROID, ROOT

HAL = ROOT / 'device/huawei/lya/ack/motion'
BINARY = 'android.hardware.sensors-service.lya'
OUT = ROOT / 'work/out-vanilla'
TOOLCHAIN = ANDROID / 'prebuilts/clang/host/linux-x86/clang-r584948b'
SYSROOT = OUT / 'soong/ndk/sysroot'
CRT = ROOT / 'work/ack-mesa-host/crt64'


def build_hal(out):
    compiler = TOOLCHAIN / 'bin/clang++'
    interfaces = ANDROID / 'hardware/interfaces'
    binder = ANDROID / 'frameworks/native/libs/binder/ndk'
    generated = out / 'generated'
    generated.mkdir(exist_ok=True)
    apis = [
        (interfaces / 'common/aidl/aidl_api/android.hardware.common/2', 2),
        (interfaces / 'common/fmq/aidl/aidl_api/android.hardware.common.fmq/1', 1),
        (interfaces / 'sensors/aidl/aidl_api/android.hardware.sensors/3', 3),
    ]
    for api, version in apis:
        subprocess.run([
            OUT / 'host/linux-x86/bin/aidl', '--lang=ndk', '--structured', '--stability=vintf',
            f'--version={version}', '--hash=' + (api / '.hash').read_text().strip(),
            *('-I' + str(path) for path, _ in apis),
            '-o' + str(generated), '-h' + str(generated), *sorted(api.rglob('*.aidl')),
        ], check=True)

    libraries = OUT / 'target/product/lya/system/lib64'
    binary = out / BINARY
    flags = [
        compiler, '--target=aarch64-linux-android35',
        '--sysroot=' + str(SYSROOT),
        '-B' + str(CRT), '-std=c++20',
        '-DBINDER_STABILITY_SUPPORT', '-D__ANDROID_VENDOR__', '-O2', '-fno-rtti', '-Wall', '-Wextra', '-Werror',
        '-isystem', compiler.parents[1] / 'include/c++/v1',
        '-isystem', ANDROID / 'system/libfmq/include',
        *('-I' + str(path) for path in (
            generated, binder / 'include_cpp', binder / 'include_ndk', binder / 'include_platform',
            ANDROID / 'system/libfmq/base',
            ANDROID / 'system/libbase/include', ANDROID / 'system/core/libcutils/include',
            ANDROID / 'system/core/libutils/include', ANDROID / 'system/core/libutils/binder/include',
            ANDROID / 'system/logging/liblog/include',
            ANDROID / 'hardware/libhardware_legacy/include',
        )),
    ]
    sources = [HAL / 'MotionService.cpp',
               *sorted((generated / 'android/hardware/sensors').glob('*.cpp'))]
    objects = [out / f'motion-{index}.o' for index in range(len(sources))]
    with ThreadPoolExecutor(max_workers=24) as pool:
        jobs = [pool.submit(subprocess.run, [*flags, '-c', source, '-o', obj], check=True)
                for source, obj in zip(sources, objects)]
        for job in jobs:
            job.result()
    subprocess.run([
        *flags, *objects, '-L' + str(libraries), '-Wl,-rpath-link,' + str(libraries),
        '-l:android.hardware.common-V2-ndk.so', '-l:android.hardware.common.fmq-V1-ndk.so',
        '-lbinder_ndk', '-lfmq', '-lbase', '-lutils', '-lcutils', '-llog',
        '-lhardware_legacy', '-o', binary,
    ], check=True)
    return binary


def build_probe(out):
    binary = out / 'lya-check-motion'
    subprocess.run([
        TOOLCHAIN / 'bin/clang', '--target=aarch64-linux-android28',
        '--sysroot=' + str(SYSROOT), '-B' + str(CRT), '-O2', '-Wall', '-Wextra', '-Werror',
        HAL / 'check-motion.c', '-landroid', '-o', binary,
    ], check=True)
    return binary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--probe', action='store_true', help='Build the app-facing SensorManager probe')
    args = parser.parse_args()
    out = args.output.resolve()
    if not out.is_relative_to(ROOT / 'work'):
        parser.error('output must be under work/')
    out.mkdir(parents=True, exist_ok=True)
    print(build_probe(out) if args.probe else build_hal(out))
