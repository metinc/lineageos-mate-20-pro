#!/usr/bin/env python3
"""Check the captured Huawei radio binaries against an Android 17 product tree."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

from capture_ack_cellular_reference import digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, help="stock radio capture directory")
    parser.add_argument("product", type=Path, help="built Android product directory")
    parser.add_argument("--vndk-version", type=int, choices=(28, 29), default=28)
    parser.add_argument("--llvm-readobj", default="llvm-readobj")
    args = parser.parse_args()

    manifest = json.loads((args.capture / "manifest.json").read_text())
    entries = manifest["libraries"]
    rild = "/vendor/bin/hw/rild"
    if rild not in entries:
        raise SystemExit(f"Capture does not contain {rild}")

    captured = {}
    for path, entry in entries.items():
        remote = Path(path)
        if path != rild and remote.parent != Path("/vendor/lib64"):
            raise SystemExit(f"Unexpected capture path: {path}")
        binary = args.capture / remote.relative_to("/")
        if not binary.is_file() or digest(binary) != entry["sha256"]:
            raise SystemExit(f"Capture hash mismatch: {path}")
        captured[path] = binary

    search = [args.product / directory for directory in (
        f"apex/com.android.vndk.v{args.vndk_version}/lib64",
        "apex/com.android.runtime/lib64/bionic",
        "system/lib64",
    )]
    if not all(directory.is_dir() for directory in search):
        raise SystemExit(f"Product must contain VNDK {args.vndk_version}, runtime APEX and system libraries")

    checker = Path(__file__).with_name("check_ack_elf.py")
    for path, binary in sorted(captured.items()):
        command = [sys.executable, str(checker), "--max-page-size", "4096",
                   "--llvm-readobj", args.llvm_readobj]
        for soname in entries[path]["needed"]:
            vendor = captured.get(f"/vendor/lib64/{soname}")
            provider = vendor or next((directory / soname for directory in search
                                       if (directory / soname).is_file()), None)
            if provider is None:
                raise SystemExit(f"{path} requires {soname}, missing from capture and product")
            command.extend(["--shared-lib", str(provider)])
        subprocess.run([*command, str(binary)], check=True)

    print(f"Checked {len(captured)} radio ELF files with their direct dependencies and 4 KiB alignment")


if __name__ == "__main__":
    main()
