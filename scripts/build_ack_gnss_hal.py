#!/usr/bin/env python3
"""Build the LYA HAL against the frozen Android GNSS AIDL v2 interface."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
ANDROID = ROOT / "work/android"
OUT = ROOT / "work/out-gapps"
HAL = ROOT / "device/huawei/lya/ack/gnss"
BINARY = "android.hardware.gnss-service.lya"


def build_hal(out):
    compiler = ANDROID / "prebuilts/clang/host/linux-x86/clang-r584948b/bin/clang++"
    api = ANDROID / "hardware/interfaces/gnss/aidl/aidl_api/android.hardware.gnss/2"
    binder = ANDROID / "frameworks/native/libs/binder/ndk"
    generated = out / "generated"
    generated.mkdir(exist_ok=True)
    subprocess.run([
        OUT / "host/linux-x86/bin/aidl", "--lang=ndk", "--structured", "--stability=vintf",
        "--version=2", "--hash=" + (api / ".hash").read_text().strip(), "-I" + str(api),
        "-o" + str(generated), "-h" + str(generated), *sorted(api.rglob("*.aidl")),
    ], check=True)
    flags = [
        compiler, "--target=aarch64-linux-android35",
        "--sysroot=" + str(OUT / "soong/ndk/sysroot"),
        "-B" + str(ROOT / "work/ack-mesa-host/crt64"), "-std=c++20",
        "-DBINDER_STABILITY_SUPPORT", "-D__ANDROID_VENDOR__", "-O2", "-Wall", "-Wextra",
        "-isystem", compiler.parents[1] / "include/c++/v1",
        *("-I" + str(path) for path in (
            generated, binder / "include_cpp", binder / "include_ndk", binder / "include_platform",
            ANDROID / "hardware/libhardware/include", ANDROID / "system/core/libcutils/include",
            ANDROID / "system/logging/liblog/include", ANDROID / "system/core/libsystem/include",
        )),
    ]
    sources = [HAL / "GnssService.cpp", *sorted(generated.rglob("*.cpp"))]
    objects = [out / f"gnss-{index}.o" for index in range(len(sources))]
    with ThreadPoolExecutor(max_workers=24) as pool:
        jobs = [pool.submit(subprocess.run, [*flags, "-c", src, "-o", obj], check=True)
                for src, obj in zip(sources, objects)]
        for job in jobs:
            job.result()
    libraries = OUT / "target/product/lya/system/lib64"
    binary = out / BINARY
    subprocess.run([
        *flags, *objects, "-L" + str(libraries), "-Wl,-rpath-link," + str(libraries),
        "-lbinder_ndk", "-llog", "-ldl", "-o", binary,
    ], check=True)
    return binary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    out = parser.parse_args().output.resolve()
    if not out.is_relative_to(ROOT / "work"):
        parser.error("output must be under work/")
    out.mkdir(parents=True, exist_ok=True)
    print(build_hal(out))


if __name__ == "__main__":
    main()
