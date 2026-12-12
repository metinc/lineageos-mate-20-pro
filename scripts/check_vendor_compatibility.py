#!/usr/bin/env python3
"""Run Android's host VINTF checker against a completed LYA output and captured vendor.

No ADB, mounts, device operations, or Python implementation of VINTF semantics.
APEX activation follows releasetools PrepareApexDirectory using apexd_host.
"""
from __future__ import annotations

import argparse
import datetime
import gzip
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zlib

ROOT = Path(__file__).resolve().parents[1]
PROPERTIES = (
    "ro.product.model", "ro.build.display.id", "ro.product.first_api_level",
    "ro.boot.product.hardware.sku", "ro.boot.product.vendor.sku",
    "ro.vndk.version", "ro.boot.vbmeta.avb_version",
)
LEGACY = {
    "/vendor/manifest.xml", "/vendor/compatibility_matrix.xml",
    "/odm/manifest.xml", "/odm/etc/manifest.xml",
    "/odm/compatibility_matrix.xml", "/odm/etc/compatibility_matrix.xml",
}
KERNEL_FILES = {
    "kernel-release.txt", "kernel-config.gz", "kernel-config.txt",
    "kernel-policy-version.txt",
}
LIMITATIONS = [
    "Native StaticRuntimeInfo substitutes SIZE_MAX for POLICYVERS even with --kernel; "
    "the captured kernel policy version is recorded, not validated by checkvintf.",
    "This checks generated installed files and captured VINTF inputs offline. It does not "
    "prove HAL clients, APEX activation on this kernel, SELinux enforcement, or boot/runtime behavior.",
    "Vendor/ODM APEX payloads are not included in this Android 9 XML capture. "
    "Generated system/product/system_ext APEXes are activated by the host tool.",
]


class InputError(Exception):
    pass


def digest(data: bytes) -> dict:
    return {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}


def fingerprint(path: Path) -> dict:
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(block)
    return {"sha256": hasher.hexdigest(), "bytes": path.stat().st_size}


def safe_path(root: Path, relative: str) -> Path:
    path = PurePosixPath(relative)
    if path.is_absolute() or not path.parts or any(p in (".", "..") for p in path.parts):
        raise InputError(f"Unsafe captured path: {relative!r}")
    current = root
    for part in path.parts:
        current /= part
        if current.is_symlink():
            raise InputError(f"Captured input must not be a symlink: {current}")
    return current


def load_capture(directory: Path, profile: dict) -> tuple[dict, dict[str, bytes]]:
    """Validate every collected input before making an isolated copy for the tool."""
    metadata_bytes = (directory / "capture.json").read_bytes()
    metadata = json.loads(metadata_bytes)
    if not isinstance(metadata, dict):
        raise InputError("Capture metadata must be an object")
    if metadata.get("complete") is not True:
        raise InputError("VINTF capture is incomplete")
    properties = metadata.get("properties", {})
    if not isinstance(properties, dict) or any(not isinstance(properties.get(key), str) for key in PROPERTIES):
        raise InputError("Capture lacks a required property (empty SKU is valid, missing SKU is not)")
    expected = {
        "ro.product.model": profile["model"],
        "ro.build.display.id": profile["stock_build"],
        "ro.product.first_api_level": "28",
        "ro.vndk.version": str(profile["vndk"]),
    }
    for key, value in expected.items():
        if properties[key] != value:
            raise InputError(f"Captured {key} differs from the recorded Android 9 LYA profile")
    for key, value in properties.items():
        if not isinstance(value, str) or any(ord(c) < 32 for c in value):
            raise InputError(f"Invalid captured property: {key}")
    recorded = metadata.get("files", {})
    if not isinstance(recorded, dict) or not KERNEL_FILES <= recorded.keys():
        raise InputError("Capture lacks kernel version/config/policy inputs")
    files = {}
    for relative, expected_hash in recorded.items():
        if relative not in KERNEL_FILES and not re.fullmatch(r"(?:vendor|odm)/[A-Za-z0-9_./@-]+\.xml", relative):
            raise InputError(f"Unexpected capture input: {relative}")
        path = safe_path(directory, relative)
        data = path.read_bytes()
        if digest(data) != expected_hash:
            raise InputError(f"Capture hash or byte count mismatch: {relative}")
        files[relative] = data
    for partition in ("vendor", "odm"):
        base = directory / partition
        if not base.is_dir() or base.is_symlink():
            raise InputError(f"Capture partition directory missing or symlinked: {partition}")
        for path in base.rglob("*"):
            relative = path.relative_to(directory).as_posix()
            if path.is_symlink() or (path.is_file() and relative not in recorded):
                raise InputError(f"Unhashed extra capture input: {relative}")
    missing = metadata.get("optional_missing")
    if not isinstance(missing, list) or not set(missing) <= LEGACY:
        raise InputError("Capture lacks valid legacy-path inventory")
    for remote in LEGACY:
        present = remote.lstrip("/") in recorded
        if present == (remote in missing):
            raise InputError(f"Incomplete or conflicting legacy-path inventory: {remote}")
    for remote in missing:
        if safe_path(directory, remote.lstrip("/")).exists():
            raise InputError(f"Capture marks a present file missing: {remote}")
    if not any(p in recorded for p in ("vendor/manifest.xml", "vendor/etc/vintf/manifest.xml")):
        raise InputError("No captured vendor manifest")
    if not any(p in recorded for p in ("vendor/compatibility_matrix.xml", "vendor/etc/vintf/compatibility_matrix.xml")):
        raise InputError("No captured vendor compatibility matrix")
    kernel = files["kernel-release.txt"].decode().strip()
    if kernel != profile["kernel"] or not re.fullmatch(r"\d+\.\d+\.\d+", kernel):
        raise InputError("Captured kernel release differs from the recorded LYA kernel")
    if files["kernel-policy-version.txt"].decode().strip() != str(profile["kernel_selinux_policy_version"]):
        raise InputError("Captured kernel policy version differs from the device profile")
    if gzip.decompress(files["kernel-config.gz"]) != files["kernel-config.txt"]:
        raise InputError("Captured compressed and decoded kernel configs differ")
    if not files["kernel-config.txt"].strip():
        raise InputError("Captured kernel config is empty")
    metadata["capture_metadata_digest"] = digest(metadata_bytes)
    return metadata, files


def installed_paths(output: Path) -> dict[str, Path]:
    # BoardConfig.mk explicitly nests these two partitions inside system.img.
    product_out = output / "target/product/lya"
    system = product_out / "system"
    return {"/system": system, "/product": system / "product",
            "/system_ext": system / "system_ext"}


def prerequisite_errors(output: Path, dirmap: dict[str, Path]) -> list[str]:
    missing = []
    for device, path in dirmap.items():
        if not path.is_dir():
            missing.append(f"Missing generated {device} directory: {path}")
    required = [output / "target/product/lya/system.img"] + [dirmap["/system"] / name for name in (
        "build.prop", "etc/vintf/manifest.xml", "etc/vintf/compatibility_matrix.3.xml",
        "etc/vintf/compatibility_matrix.device.xml",
    )]
    for path in required:
        if not path.is_file() or path.stat().st_size == 0:
            missing.append(f"Missing/empty generated system file: {path}")
    apex = dirmap["/system"] / "apex"
    if not apex.is_dir() or not any(apex.iterdir()):
        missing.append(f"Missing generated system APEX payloads: {apex}")
    for directory in dirmap.values():
        for entry in (directory / "apex").glob("*"):
            if entry.is_dir():
                missing.append(f"Flattened APEX is unsupported by this apexd_host; refusing silent omission: {entry}")
    for name in ("checkvintf", "apexd_host", "deapexer", "fsck.erofs"):
        path = output / "host/linux-x86/bin" / name
        if not path.is_file() or not os.access(path, os.X_OK):
            missing.append(f"Missing executable built host tool: {path}")
        elif name == "checkvintf":
            with path.open("rb") as stream:
                if stream.read(4) != b"\x7fELF":
                    missing.append(f"Expected a built native ELF host tool: {path}")
    hostbin = output / "host/linux-x86/bin"
    if not any((hostbin / name).is_file() and os.access(hostbin / name, os.X_OK)
               for name in ("debugfs", "debugfs_static")):
        missing.append(f"Missing executable built debugfs/debugfs_static under {hostbin}")
    return missing


def generated_inventory(dirmap: dict[str, Path]) -> dict:
    files = {}
    for device, directory in dirmap.items():
        paths = list((directory / "etc/vintf").rglob("*.xml"))
        paths += [directory / "build.prop"]
        apex = directory / "apex"
        if apex.is_dir():
            paths += list(apex.glob("*.apex")) + list(apex.glob("*.capex"))
            for entry in apex.iterdir():
                if entry.is_dir():
                    paths += list(entry.glob("apex_manifest.*"))
                    paths += list((entry / "etc/vintf").rglob("*.xml"))
        for path in paths:
            if path.is_file():
                files[device + "/" + path.relative_to(directory).as_posix()] = fingerprint(path)
    return dict(sorted(files.items()))


def run_tool(command: list[str], name: str, work: Path, report: dict, timeout: int) -> tuple[int, str]:
    stdout, stderr = work / (name + ".stdout.log"), work / (name + ".stderr.log")
    entry = {"name": name, "argv": command, "stdout": str(stdout), "stderr": str(stderr)}
    report["commands"].append(entry)
    with stdout.open("wb") as out, stderr.open("wb") as err:
        try:
            result = subprocess.run(command, stdout=out, stderr=err, timeout=timeout,
                                    env={**os.environ, "LC_ALL": "C", "TMPDIR": str(work / "tmp"),
                                         "PYTHONDONTWRITEBYTECODE": "1"}, cwd=work, check=False)
            entry["exit_code"] = result.returncode
        except (OSError, subprocess.TimeoutExpired) as exc:
            entry["error"] = str(exc)
            raise InputError(f"Could not complete {name}: {exc}") from exc
    return result.returncode, stdout.read_text(errors="replace")


def check_apex_activation(dirmap: dict[str, Path]) -> dict:
    """Check the host extraction receipt, not Android compatibility semantics."""
    expected = set()
    for partition in ("system", "system_ext", "product", "vendor", "odm"):
        apex = dirmap["/" + partition] / "apex"
        for extension in ("*.apex", "*.capex"):
            expected.update(f"/{partition}/apex/{p.name}" for p in apex.glob(extension))
    if not expected:
        raise InputError("No packaged APEX payloads available for host activation")
    receipt = dirmap["/apex"] / "apex-info-list.xml"
    entries = ET.parse(receipt).getroot().findall("apex-info")
    activated = [entry.get("modulePath") for entry in entries]
    if len(activated) != len(expected) or set(activated) != expected:
        raise InputError("apexd_host omitted or duplicated APEX packages (multi-APEX selection is unsupported)")
    for entry in entries:
        name = entry.get("moduleName", "")
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", name) or name in (".", ".."):
            raise InputError("Invalid module name in host APEX activation receipt")
        if entry.get("isActive") != "true" or not (dirmap["/apex"] / name).is_dir():
            raise InputError("Host APEX activation receipt lacks an active extracted module")
    return {"receipt": fingerprint(receipt), "packages": sorted(expected),
            "vintf_files": {str(p.relative_to(dirmap["/apex"])): fingerprint(p)
                            for p in sorted(dirmap["/apex"].glob("*/etc/vintf/*.xml"))}}


def report_destination(path: Path, output: Path, capture: Path | None) -> Path:
    """Reports cannot overwrite any input, including through symlinks/hardlinks."""
    reports = ROOT / "reports"
    if reports.is_symlink():
        raise InputError("Report directory must not be a symlink")
    absolute = path.absolute()
    current = absolute
    while current != current.parent:
        if current.is_symlink():
            raise InputError(f"Report path must not contain symlinks: {current}")
        current = current.parent
    resolved = absolute.resolve()
    if not resolved.is_relative_to(reports.resolve()) or resolved == reports.resolve():
        raise InputError(f"Report destination must be a file inside {reports}")
    for directory in (output, capture):
        if directory is not None and resolved.is_relative_to(directory.resolve()):
            raise InputError("Report destination overlaps captured or generated input files")
    if resolved.exists() and (not resolved.is_file() or resolved.stat().st_nlink != 1):
        raise InputError("Report destination must not be a directory or hardlinked file")
    return resolved


def inspect(output: Path, capture: Path, profile: dict, work_root: Path, report: dict, timeout: int = 300) -> int:
    metadata, files = load_capture(capture, profile)
    report["capture"] = {"path": str(capture), **metadata}
    report["kernel_policy_version"] = {"captured": profile["kernel_selinux_policy_version"],
                                       "native_validation": "not_supported_SIZE_MAX_substitution"}
    dirmap = installed_paths(output)
    errors = prerequisite_errors(output, dirmap)
    if errors:
        report.update(status="not_run", missing_prerequisites=errors)
        return 2
    report["system_image"] = fingerprint(output / "target/product/lya/system.img")
    report["generated_inputs"] = generated_inventory(dirmap)
    host = output / "host/linux-x86"
    report["host_tools"] = {name: {"path": str(host / "bin" / name), **fingerprint(host / "bin" / name)}
                            for name in ("apexd_host", "checkvintf", "deapexer", "fsck.erofs",
                                         "debugfs", "debugfs_static") if (host / "bin" / name).is_file()}
    work_root.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="vintf-check-", dir=work_root))
    if any(c.isspace() for c in str(work)) or ":" in str(work):
        raise InputError("Work path must not contain whitespace or ':' (deapexer/native CLI limitations)")
    (work / "tmp").mkdir()
    report["work_directory"] = str(work)
    # Copy only verified bytes, avoiding later changes to the original capture.
    for relative, data in files.items():
        dest = work / "captured" / relative
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    for partition in ("vendor", "odm"):
        path = work / "captured" / partition
        path.mkdir(exist_ok=True)
        dirmap["/" + partition] = path
    dirmap["/apex"] = work / "apex"
    dirmap["/apex"].mkdir()
    report["dirmap"] = {key: str(value) for key, value in dirmap.items()}
    # Same host CLI as build/make/tools/releasetools/check_target_files_vintf.py.
    apex_command = [str(host / "bin/apexd_host"), "--tool_path", str(host),
                    "--apex_path", str(dirmap["/apex"])]
    for partition in ("system", "system_ext", "product", "vendor", "odm"):
        apex_command += ["--" + partition + "_path", str(dirmap["/" + partition])]
    report["phase"] = "host_apex_activation"
    code, _ = run_tool(apex_command, "apexd_host", work, report, timeout)
    if code:
        report.update(status="tool_error", error="apexd_host failed; checkvintf was not run")
        return 2
    report["apex_activation"] = check_apex_activation(dirmap)
    property_args = []
    for key in PROPERTIES:
        property_args += ["--property", key + "=" + metadata["properties"][key]]
    # Full --check-compat does not perform matrix/definition completeness checks.
    # Keep this independent native metadata gate, including restored FCM3/HIDL016.
    system_command = [str(host / "bin/checkvintf"), "--check-one"]
    for device in ("/system", "/product", "/system_ext", "/apex"):
        system_command += ["--dirmap", f"{device}:{dirmap[device]}"]
    system_command += property_args
    report["phase"] = "native_system_metadata_check"
    code, _ = run_tool(system_command, "checkvintf-system", work, report, timeout)
    report["system_metadata_check"] = {"completed": True, "passed": code == 0}
    if code:
        report.update(status="metadata_check_failed", error="Native system VINTF metadata check failed; full check was not run")
        return 1
    command = [str(host / "bin/checkvintf"), "--check-compat"]
    for device, directory in sorted(dirmap.items()):
        command += ["--dirmap", f"{device}:{directory}"]
    kernel = files["kernel-release.txt"].decode().strip()
    command += ["--kernel", f"{kernel}:{work / 'captured/kernel-config.txt'}"]
    command += property_args
    report["phase"] = "native_vintf_check"
    code, stdout = run_tool(command, "checkvintf", work, report, timeout)
    report["native_check_ran"] = True
    last = stdout.split()[-1] if stdout.split() else ""
    if code == 0 and last == "COMPATIBLE":
        report.update(status="compatible", phase="finished")
        return 0
    if code != 0 and last == "INCOMPATIBLE":
        report.update(status="incompatible", phase="finished")
        return 1
    report.update(status="tool_error", error="checkvintf did not return a recognized compatibility result")
    return 2


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--variant", choices=("vanilla", "gapps"))
    target.add_argument("--output-dir", type=Path, help="Android OUT_DIR containing target/ and host/")
    parser.add_argument("--capture", type=Path, help="Complete collect_vintf.py snapshot; defaults to latest pointer")
    parser.add_argument("--report", type=Path, help="Report file inside this project's reports/ directory")
    parser.add_argument("--timeout", type=int, default=300, help="Per-native-tool timeout in seconds")
    args = parser.parse_args(argv)
    output = (args.output_dir or ROOT / "work" / ("out-" + args.variant)).resolve()
    report_path = args.report or ROOT / "reports" / ("vintf-" + (args.variant or "custom") + ".json")
    report = {"schema_version": 1, "started_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
              "status": "not_run", "phase": "validate_inputs", "variant": args.variant,
              "output_directory": str(output), "commands": [], "native_check_ran": False,
              "phone_operations": 0, "flash_ready": False, "limitations": LIMITATIONS}
    code = 2
    capture = None
    try:
        if args.timeout <= 0:
            raise InputError("Timeout must be positive")
        # Colon is part of the native dirmap and kernel CLI syntax.
        if ":" in str(output):
            raise InputError("Output path cannot contain ':' (native dirmap delimiter)")
        capture = args.capture or Path((ROOT / "work/latest-vintf-capture").read_text().strip())
        report_path = report_destination(report_path, output, capture)
        profile = json.loads((ROOT / "config/device.json").read_text())
        code = inspect(output, capture.resolve(), profile, ROOT / "work", report, args.timeout)
    except (InputError, OSError, ValueError, KeyError, TypeError, EOFError, zlib.error, ET.ParseError) as exc:
        report.update(status="tool_error" if report["commands"] else "inputs_rejected", error=str(exc))
    report["completed_utc"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    report["exit_code"] = code
    try:
        report_path = report_destination(report_path, output, capture)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        # Atomic replacement never truncates an input even if the old report
        # were hardlinked after the destination check.
        with tempfile.NamedTemporaryFile(mode="w", prefix=".vintf-report-", dir=report_path.parent,
                                         delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(json.dumps(report, indent=2) + "\n")
        temporary.replace(report_path)
    except (InputError, OSError) as exc:
        print(f"Offline VINTF report refused: {exc}", file=sys.stderr)
        return 2
    print(f"Offline VINTF: {report['status']}; report: {report_path}")
    return code


if __name__ == "__main__":
    sys.exit(main())
