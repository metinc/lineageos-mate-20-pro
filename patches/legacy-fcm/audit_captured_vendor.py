#!/usr/bin/env python3
"""Offline declaration/Kconfig comparison; this is not Android checkvintf.

No network, ADB, device writes, shell execution or source-tree mutation.
Historical mandatory HAL coverage uses literal captured HIDL declarations,
including fqname entries. It does not infer interface inheritance or clients.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET


HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parse_config(text: str) -> dict[str, str]:
    result = {}
    for line in text.splitlines():
        if re.fullmatch(r"CONFIG_\w+=.*", line):
            key, value = line.split("=", 1)
            result[key] = value
        else:
            match = re.fullmatch(r"# (CONFIG_\w+) is not set", line)
            if match:
                result[match[1]] = "n"
    return result


def manifest_instances(manifest: ET.Element) -> set[tuple]:
    instances = set()
    for hal in manifest.findall("hal"):
        if hal.get("format", "hidl") != "hidl":
            continue
        name = hal.findtext("name")
        for version in hal.findall("version"):
            major, minor = map(int, version.text.split("."))
            for interface in hal.findall("interface"):
                for instance in interface.findall("instance"):
                    instances.add((name, major, minor, interface.findtext("name"), instance.text))
        for fqname in hal.findall("fqname"):
            match = re.fullmatch(r"@(\d+)\.(\d+)::([^/]+)/(.+)", fqname.text or "")
            if not match:
                raise ValueError(f"Unsupported captured HIDL fqname: {fqname.text!r}")
            major, minor, interface, instance = match.groups()
            instances.add((name, int(major), int(minor), interface, instance))
    return instances


def version_matches(version: tuple[int, int], range_text: str) -> bool:
    match = re.fullmatch(r"(\d+)\.(\d+)(?:-(\d+))?", range_text)
    if not match:
        raise ValueError(f"Unsupported HIDL version range: {range_text}")
    major, low, high = match.groups()
    return version[0] == int(major) and int(low) <= version[1] <= int(high or low)


def declaration_coverage(matrix: ET.Element, vendor: ET.Element) -> list[dict]:
    instances = manifest_instances(vendor)
    rows = []
    for hal in matrix.findall("hal"):
        # Historical audit only. Android17 does not use this optional attribute.
        if hal.get("optional") != "false":
            continue
        if hal.get("format", "hidl") != "hidl":
            raise ValueError("This narrow audit supports historical HIDL declarations only")
        versions = [node.text for node in hal.findall("version")]
        name = hal.findtext("name")
        requirements = []
        for interface in hal.findall("interface"):
            for child in interface:
                if child.tag not in {"instance", "regex-instance"}:
                    continue
                interface_name, pattern = interface.findtext("name"), child.text
                matches = sorted(
                    f"@{major}.{minor}::{itf}/{instance}"
                    for package, major, minor, itf, instance in instances
                    if package == name and itf == interface_name
                    and any(version_matches((major, minor), v) for v in versions)
                    and (re.fullmatch(pattern, instance) if child.tag == "regex-instance"
                         else instance == pattern)
                )
                requirements.append({"interface": interface_name, "instance": pattern,
                                     "matches": matches, "covered": bool(matches)})
        rows.append({"package": name, "versions": versions, "requirements": requirements,
                     "covered": bool(requirements) and all(r["covered"] for r in requirements)})
    return rows


def config_mismatches(required: dict, actual: dict) -> list[dict]:
    return [{"key": key, "required": value, "actual": actual.get(key, "n")}
            for key, value in required.items() if actual.get(key, "n") != value]


def kernel_coverage(directory: Path, actual: dict[str, str]) -> dict:
    rows = []
    for name, condition in [("android-base.config", None),
                            ("android-base-arm.config", "CONFIG_ARM"),
                            ("android-base-arm64.config", "CONFIG_ARM64")]:
        active = condition is None or actual.get(condition) == "y"
        required = parse_config((directory / name).read_text())
        rows.append({"file": name, "active": active, "requirements": len(required),
                     "mismatches": config_mismatches(required, actual) if active else []})
    metadata = ET.fromstring("<metadata>" + (directory / "android-base-conditional.xml").read_text()
                             + "</metadata>")
    groups = []
    for group in metadata.findall("group"):
        conditions = {c.findtext("key"): c.findtext("value") for c in group.findall("conditions/config")}
        required = {c.findtext("key"): c.findtext("value") for c in group.findall("config")}
        active = not config_mismatches(conditions, actual)
        groups.append({"conditions": conditions, "active": active, "requirements": required,
                       "mismatches": config_mismatches(required, actual) if active else []})
    return {"common_and_arch": rows, "conditional": groups,
            "minimum_kernel": metadata.find("kernel").get("minlts"),
            "config_covered": not any(r["mismatches"] for r in rows + groups)}


def audit(evidence: Path) -> dict:
    provenance = json.loads((HERE / "provenance.json").read_text())
    for source in provenance["source_files"]:
        if sha256(HERE / source["file"]) != source["sha256"]:
            raise ValueError(f"Imported source hash mismatch: {source['file']}")
    payload = HERE / "payload/fcm"
    matrix = ET.parse(payload / "compatibility_matrix.3.xml").getroot()
    vendor = ET.parse(evidence / "vendor-manifest.xml").getroot()
    if matrix.get("level") != "3" or vendor.get("target-level") != "3":
        raise ValueError("This candidate and audit only cover vendor target FCM3")
    config = parse_config(gzip.decompress((evidence / "kernel-config.gz").read_bytes()).decode())
    kernel = kernel_coverage(payload / "kernel/p-4.9", config)
    version = re.search(r"\b(\d+)\.(\d+)\.(\d+)\b", (evidence / "kernel-version.txt").read_text())
    if not version:
        raise ValueError("No kernel version in captured evidence")
    actual_version = tuple(map(int, version.groups()))
    minimum = tuple(map(int, kernel["minimum_kernel"].split(".")))
    kernel["observed_kernel"] = ".".join(map(str, actual_version))
    kernel["version_covered"] = actual_version[:2] == minimum[:2] and actual_version >= minimum
    hals = declaration_coverage(matrix, vendor)
    return {
        "scope": "offline captured declarations and Kconfig; not complete VINTF or runtime validation",
        "candidate_status": "not-integrated",
        "source_hashes_verified": len(provenance["source_files"]),
        "inputs": {name: sha256(evidence / name) for name in
                   ["vendor-manifest.xml", "kernel-config.gz", "kernel-version.txt"]},
        "vendor_target_level": vendor.get("target-level"),
        "historically_mandatory_hal_coverage": hals,
        "kernel": kernel,
        "captured_contract_covered": all(r["covered"] for r in hals)
                                     and kernel["config_covered"] and kernel["version_covered"],
        "modern_matrix_merging": "not-run",
        "framework_clients": "not-validated",
        "full_checkvintf": "not-run",
        "boot_test": "not-run",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path,
                        default=PROJECT / "evidence/device-20261107T144108Z")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = audit(args.evidence)
    output = json.dumps(report, indent=2) + "\n"
    if args.output:
        args.output.write_text(output)
    else:
        print(output, end="")
    return 0 if report["captured_contract_covered"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
