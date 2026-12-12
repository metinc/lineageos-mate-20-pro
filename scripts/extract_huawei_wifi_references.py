#!/usr/bin/env python3
"""Extract the pinned Huawei WLAN reference trees, without modifying the archive."""

import hashlib
import json
from pathlib import Path
import tarfile

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "work/reference/huawei-lya-harmony4"
ARCHIVE = BASE / "source-archive.download"
DEST = BASE / "wifi-reference"
PREFIXES = (
    "Code_Opensource/kernel/drivers/connectivity/hisi/",
    "Code_Opensource/kernel/drivers/connectivity/hi11xx/hi1105/",
)
HEADERS = (
    "Code_Opensource/kernel/include/linux/mtd/hisi_nve_interface.h",
    "Code_Opensource/kernel/include/huawei_platform/sensor/hw_comm_pmic.h",
)
EXPECTED = "3101918165557079aff31d3839b32f398cca5e1a7d481cc41cca4c7d741d9286"


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    if digest(ARCHIVE) != EXPECTED:
        raise SystemExit("Huawei source archive hash mismatch")
    files = {}
    DEST.mkdir(parents=True, exist_ok=True)
    with tarfile.open(ARCHIVE, "r:gz") as archive:
        for member in archive:
            name = member.name
            if not (name.startswith(PREFIXES) or name in HEADERS) or not member.isfile():
                continue
            parts = Path(name).parts
            if name.startswith("/") or ".." in parts:
                raise SystemExit(f"Unsafe archive path: {name}")
            target = DEST.joinpath(*parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            data = archive.extractfile(member).read()
            target.write_bytes(data)
            files[name] = hashlib.sha256(data).hexdigest()
    if not all(any(name.startswith(prefix) for name in files) for prefix in PREFIXES):
        raise SystemExit("An expected reference tree is missing")
    if not all(name in files for name in HEADERS):
        raise SystemExit("An expected platform header is missing")
    manifest = {"archive_sha256": EXPECTED, "files": files}
    (DEST / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    print(f"Extracted and hashed {len(files)} source files to {DEST}")


if __name__ == "__main__":
    main()
