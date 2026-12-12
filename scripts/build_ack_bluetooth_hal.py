#!/usr/bin/env python3
"""Build the HI1103 Bluetooth HAL against Android's frozen HCI AIDL."""
import argparse
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
ANDROID = ROOT / "work/android"
OUT = ROOT / "work/out-gapps"
HAL = ROOT / "device/huawei/lya/ack/bluetooth"
BINARY = "android.hardware.bluetooth-service.lya"


def build_hal(out):
    compiler = ANDROID / "prebuilts/clang/host/linux-x86/clang-r584948b/bin/clang++"
    interfaces = ANDROID / "hardware/interfaces/bluetooth"
    api = interfaces / "aidl/aidl_api/android.hardware.bluetooth/1"
    binder = ANDROID / "frameworks/native/libs/binder/ndk"
    generated = out / "generated"
    generated.mkdir()
    subprocess.run([
        OUT / "host/linux-x86/bin/aidl", "--lang=ndk", "--structured", "--stability=vintf",
        "--version=1", "--hash=" + (api / ".hash").read_text().strip(), "-I" + str(api),
        "-o" + str(generated), "-h" + str(generated), *sorted(api.rglob("*.aidl")),
    ], check=True)
    libraries = OUT / "target/product/lya/system/lib64"
    binary = out / BINARY
    subprocess.run([
        compiler, "--target=aarch64-linux-android35", "--sysroot=" + str(OUT / "soong/ndk/sysroot"),
        "-B" + str(ROOT / "work/ack-mesa-host/crt64"), "-std=c++20", "-DBINDER_STABILITY_SUPPORT",
        "-D__ANDROID_VENDOR__", "-O2", "-Wall", "-Wextra", "-Werror",
        "-isystem", compiler.parents[1] / "include/c++/v1",
        *("-I" + str(path) for path in (
            generated, binder / "include_cpp", binder / "include_ndk", binder / "include_platform",
            interfaces / "hci", ANDROID / "system/logging/liblog/include",
        )),
        HAL / "BluetoothHci.cpp", interfaces / "hci/hci_packetizer.cc",
        *sorted(generated.rglob("*.cpp")), "-L" + str(libraries), "-Wl,-rpath-link," + str(libraries),
        "-lbinder_ndk", "-llog", "-o", binary,
    ], check=True)
    return binary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    out = parser.parse_args().output.resolve()
    if not out.is_relative_to(ROOT / "work") or out.exists():
        parser.error("use a new output directory under work/")
    out.mkdir(mode=0o700)
    print(build_hal(out))


if __name__ == "__main__":
    main()
