#!/usr/bin/env python3
"""Stage experimental in-tree HI1103 inputs without modifying a kernel tree."""
from pathlib import Path
import shutil

from extract_ack_pcie_phy_firmware import make_header

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "work/lya-hi1103-kbuild"
SOURCES = ROOT / "device/huawei/lya/ack/wifi"


def ignore_build_files(_directory, names):
    return [name for name in names if name.startswith(".") or
            name.endswith((".o", ".a", ".ko", ".mod", ".order", ".symvers"))]


def main():
    if OUT.exists():
        raise SystemExit(f"Refusing to overwrite {OUT}")
    vendor = ROOT / "work/wifi-hi1105-port"
    secure = ROOT / "work/wifi-securec-port"
    if not (vendor / "platform/hi1105_comm_defconfig").is_file() or not (secure / "Makefile").is_file():
        raise SystemExit("Stage the HI1105 and Secure-C sources first")
    header = make_header()
    OUT.mkdir(parents=True)
    for source in SOURCES.glob("lya-*.c"):
        shutil.copyfile(source, OUT / source.name)
    for source in SOURCES.glob("lya-*.h"):
        shutil.copyfile(source, OUT / source.name)
    for name in ("Kconfig", "Makefile"):
        shutil.copyfile(SOURCES / name, OUT / name)
    (OUT / "lya-pcie-firmware.h").write_text(header)
    include = OUT / "include/linux/platform_drivers"
    include.mkdir(parents=True)
    shutil.copyfile(SOURCES / "lya-pcie-compat.h", include / "pcie-kirin-api.h")
    for directory in ("bfgx", "common", "platform", "wifi", "compat-include"):
        shutil.copytree(vendor / directory, OUT / "hi1105" / directory, ignore=ignore_build_files)
    shutil.copytree(secure, OUT / "securec", ignore=ignore_build_files)
    makefile = OUT / "securec/Makefile"
    text = makefile.read_text()
    if text.count("obj-m += lya_securec.o") != 1:
        raise SystemExit("Unexpected Secure-C Makefile")
    makefile.write_text(text.replace("obj-m += lya_securec.o", "obj-y += lya_securec.o"))
    print(f"Staged in {OUT}; no kernel tree or device changed")


if __name__ == "__main__":
    main()
