#!/usr/bin/env python3
"""Stage verified private LYA firmware inputs for an opt-in vendor build."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from stage_ack_trustedcore_prebuilts import sha, stage, write

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "work/wifi-device-firmware"
ANDROID = ROOT / "work/android"
TARGET = ANDROID / "vendor/huawei/lya_wifi_reference"
MANIFEST = ROOT / "reports/hi1103-reference-firmware.json"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stock-vendor', type=Path)
    parser.add_argument('--output', type=Path, default=TARGET)
    args = parser.parse_args()
    source = args.stock_vendor or SOURCE
    target = args.output.resolve()
    if not target.is_relative_to(ROOT / 'work'):
        parser.error('Output must be under work/')
    if target.exists() and args.stock_vendor is None:
        parser.error(f'Refusing to overwrite {target}')
    manifest = json.loads(MANIFEST.read_text())["files"]
    if len(manifest) != 15:
        raise SystemExit("Unexpected firmware file count")
    for name, digest in manifest.items():
        relative = Path(name)
        if relative.is_absolute() or ".." in relative.parts or not (
            name == "etc/cfg_laya_lx9_vb.ini" or name.startswith("firmware/hi1103/pilot/")
        ):
            raise SystemExit(f"Unexpected firmware path: {name}")
        path = source / relative
        if path.is_symlink() or not path.is_file() or sha(path) != digest:
            raise SystemExit(f"Missing or changed firmware: {name}")
    target.mkdir(parents=True, exist_ok=True)
    lines = ["# Generated from verified Huawei stock inputs.",
             "PRODUCT_COPY_FILES += \\"]
    with TemporaryDirectory(dir=target) as tmp:
        scratch = Path(tmp)
        for index, name in enumerate(sorted(manifest)):
            stage(source / name, target / name, manifest[name], scratch)
            suffix = " \\" if index < len(manifest) - 1 else ""
            lines.append(f"    vendor/huawei/lya_wifi_reference/{name}:$(TARGET_COPY_OUT_VENDOR)/{name}{suffix}")
        write(target / "wifi-reference-firmware.mk", "\n".join(lines) + "\n", scratch)
    print(f"Staged {len(manifest)} verified firmware inputs at {target}")


if __name__ == "__main__":
    main()
