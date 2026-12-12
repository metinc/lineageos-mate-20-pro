#!/usr/bin/env python3
"""Capture only VINTF XML, relevant properties and kernel inputs through read-only ADB."""
import argparse
import datetime
import gzip
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shlex
import subprocess
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
PROPERTIES = (
    "ro.product.model", "ro.build.display.id", "ro.product.first_api_level",
    "ro.boot.product.hardware.sku", "ro.boot.product.vendor.sku",
    "ro.vndk.version", "ro.boot.vbmeta.avb_version",
)
LEGACY = (
    "/vendor/manifest.xml", "/vendor/compatibility_matrix.xml",
    "/odm/manifest.xml", "/odm/etc/manifest.xml",
    "/odm/compatibility_matrix.xml", "/odm/etc/compatibility_matrix.xml",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial")
    args = parser.parse_args()
    adb = ["adb"] + (["-s", args.serial] if args.serial else [])

    def shell(command):
        return subprocess.run(adb + ["shell", "-T", command], capture_output=True, timeout=30)

    def required(command):
        result = shell(command)
        if result.returncode:
            raise RuntimeError(f"ADB read failed: {command}: {result.stderr.decode(errors='replace')}")
        return result.stdout

    properties = {name: required("getprop " + name).decode().strip() for name in PROPERTIES}
    profile = json.loads((ROOT / "config/device.json").read_text())
    if properties["ro.product.model"] != profile["model"] or properties["ro.build.display.id"] != profile["stock_build"]:
        raise SystemExit("Connected device/build differs from the recorded LYA vendor; capture refused.")

    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = ROOT / "work" / ("vintf-capture-" + stamp)
    out.mkdir(parents=True, exist_ok=False)
    report = {"captured_utc": stamp, "phone_writes": 0, "properties": properties,
              "files": {}, "optional_missing": [], "complete": False}
    try:
        paths = set(LEGACY)
        for partition in ("vendor", "odm"):
            (out / partition).mkdir()
            directory = f"/{partition}/etc/vintf"
            result = required(f"if [ -d {directory} ]; then find {directory} -type f -name '*.xml'; fi")
            paths.update(result.decode().splitlines())
        for remote in sorted(paths):
            path = PurePosixPath(remote)
            if not re.fullmatch(r"/(vendor|odm)/[A-Za-z0-9_./@-]+\.xml", remote) or ".." in path.parts:
                raise RuntimeError(f"Unexpected VINTF path: {remote!r}")
            quoted = shlex.quote(remote)
            exists = shell(f"test -f {quoted}")
            if exists.returncode == 1 and remote in LEGACY:
                report["optional_missing"].append(remote)
                continue
            if exists.returncode:
                raise RuntimeError(f"Discovered VINTF input unreadable: {remote}")
            data = required("cat " + quoted)
            if len(data) > 4 * 1024 * 1024:
                raise RuntimeError(f"Unexpectedly large VINTF XML: {remote}")
            ET.fromstring(data)
            relative = remote.lstrip("/")
            destination = out / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(data)
            report["files"][relative] = {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
        for name, command in (("kernel-release.txt", "uname -r"),
                              ("kernel-config.gz", "cat /proc/config.gz"),
                              ("kernel-policy-version.txt", "cat /sys/fs/selinux/policyvers")):
            data = required(command)
            (out / name).write_bytes(data)
            report["files"][name] = {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
        config = gzip.decompress((out / "kernel-config.gz").read_bytes())
        (out / "kernel-config.txt").write_bytes(config)
        report["files"]["kernel-config.txt"] = {"sha256": hashlib.sha256(config).hexdigest(), "bytes": len(config)}
        if not any(p.endswith("manifest.xml") and p.startswith("vendor/") for p in report["files"]):
            raise RuntimeError("No vendor manifest captured.")
        report["complete"] = True
    finally:
        (out / "capture.json").write_text(json.dumps(report, indent=2) + "\n")
    (ROOT / "work/latest-vintf-capture").write_text(str(out) + "\n")
    print(out)
    print(f"Captured {len(report['files'])} inputs; no phone changes.")


if __name__ == "__main__":
    main()
