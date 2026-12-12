#!/usr/bin/env python3
"""Compile generated LYA policy with captured vendor CIL using native host secilc.

This reproduces the pinned init compile branch, not policy loading or an audit.
No ADB, mounts, source edits, phone operations, or policy-language emulation.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
POLICY_VERSION = 30
SOURCE_PINS = {
    "system/core": {
        "revision": "65d661b1a536701e8b118be4e9728d7b5ca727c9",
        "files": {
            "init/selinux.cpp": "fe0c79ed657ff7cffbde0026cebd0f741b2b5703dbd092d2e19b2df52b5a139e",
            "init/Android.bp": "1735cb1ed0e787c75d20b412abf55e4aaaa73750cfb0a7654dd096a148d9b363",
        },
    },
    "system/sepolicy": {
        "revision": "d61fd80832f558d52de026097d30d695634e8b0f",
        "files": {"compat/libgenfslabelsversion/src/lib.rs":
                  "aad466a38abfa8a37a5d99c4af8a76202c06e90035792f0d4335c1b270ff25dd"},
    },
    "external/selinux": {
        "revision": "fbd5d3e731d34bc2ad6e5cacc43efa3a14a863c4",
        "files": {"secilc/secilc.c": "7ad740952b901b69df114473d2415eae6aef04c963fbb27ea6dfd6ca75cd144a"},
    },
}
BASE_FILES = {
    "vendor-sepolicy.cil": "/vendor/etc/selinux/vendor_sepolicy.cil",
    "vendor-pub-versioned.cil": "/vendor/etc/selinux/plat_pub_versioned.cil",
    "vendor-policy-version.txt": "/vendor/etc/selinux/plat_sepolicy_vers.txt",
    "kernel-policy-version.txt": "/sys/fs/selinux/policyvers",
}
OPTIONAL_FILES = {
    "odm-sepolicy.cil": "/odm/etc/selinux/odm_sepolicy.cil",
    "genfs-labels-version.txt": "/vendor/etc/selinux/genfs_labels_version.txt",
}
SELECTION_ASSUMPTIONS = {
    "platform": ["GetUserdebugPlatformPolicyFile returns nullopt: INIT_FORCE_DEBUGGABLE is not exactly true, or device is locked, or no eligible debug policy exists."],
    "system-ext-userdebug": ["INIT_FORCE_DEBUGGABLE=true", "AvbHandle::IsDeviceUnlocked()=true", "init compiled with INSTALL_DEBUG_POLICY_TO_SYSTEM_EXT=1; this existing file has priority over debug ramdisk."],
    "debug-ramdisk-userdebug": ["INIT_FORCE_DEBUGGABLE=true", "AvbHandle::IsDeviceUnlocked()=true", "INSTALL_DEBUG_POLICY_TO_SYSTEM_EXT=0 or its candidate is absent; provided policy is the actual debug-ramdisk candidate."],
}
LIMITATIONS = [
    "Compile result only: no kernel load, boot, SELinux enforcement or runtime behavior is verified.",
    "init uses -N: neverallow checks are disabled in this runtime-equivalent compile. This is not a security audit.",
    "Policy version 30 matches the captured kernel limit, but supported policy capabilities/classes/permissions and kernel behavior remain unverified.",
    "This intentionally exercises recompilation; stock precompiled policy selection and hash matching are not simulated.",
    "Userdebug selection is an explicit scenario, not inferred from the lunch variant; actual boot selection remains unverified.",
]


class InputError(Exception):
    pass


class MissingPrerequisite(Exception):
    pass


def digest(data: bytes) -> dict:
    return {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}


def plain_path(path: Path) -> Path:
    """Reject symlinked inputs/outputs instead of silently changing provenance."""
    path = path.absolute()
    for current in (path, *path.parents):
        if current.is_symlink():
            raise InputError(f"Symlinked path is not accepted: {current}")
    return path.resolve()


def read_regular(path: Path, *, nonempty: bool = False) -> bytes:
    path = plain_path(path)
    if not path.exists():
        raise MissingPrerequisite(f"Missing input: {path}")
    if not path.is_file():
        raise InputError(f"Expected a regular file: {path}")
    data = path.read_bytes()
    if nonempty and not data.strip():
        raise MissingPrerequisite(f"Empty required input: {path}")
    return data


def verify_sources(android: Path) -> dict:
    result = {}
    for relative, pin in SOURCE_PINS.items():
        repo = plain_path(android / relative)
        if not repo.is_dir():
            raise MissingPrerequisite(f"Missing pinned source checkout: {repo}")
        head = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"],
                              check=True, capture_output=True, text=True).stdout.strip()
        if head != pin["revision"]:
            raise InputError(f"Source revision drift: {relative}: {head}")
        hashes = {}
        for name, expected in pin["files"].items():
            actual = digest(read_regular(repo / name))
            if actual["sha256"] != expected:
                raise InputError(f"Source behavior changed; review required: {relative}/{name}")
            hashes[name] = actual
        result[relative] = {"revision": head, "files": hashes}
    return result


def load_capture(base: Path, supplement: Path, profile: dict) -> tuple[dict, dict[str, bytes]]:
    metadata_bytes = read_regular(base / "device.json", nonempty=True)
    metadata = json.loads(metadata_bytes)
    for key, expected in (("ro.product.model", profile["model"]),
                          ("ro.build.display.id", profile["stock_build"]),
                          ("ro.vndk.version", str(profile["vndk"]))):
        if metadata["properties"].get(key) != expected:
            raise InputError(f"Device capture identity mismatch: {key}")
    files = {}
    base_hashes = {}
    for name, remote in BASE_FILES.items():
        entry = metadata["files"][name]
        data = read_regular(base / name, nonempty=True)
        if entry.get("remote") != remote or entry.get("exit_code") != 0 or any(
                entry.get(key) != value for key, value in digest(data).items()):
            raise InputError(f"Device capture hash/status mismatch: {name}")
        files[remote] = data
        base_hashes[name] = digest(data)
    # Init ReadFirstLine uses std::getline with '\n'; it does not trim CR/space.
    mapping = files[BASE_FILES["vendor-policy-version.txt"]].decode().split("\n", 1)[0]
    if mapping != profile["vendor_selinux"] or mapping != "28.0":
        raise InputError("Expected captured vendor policy mapping 28.0")
    if files[BASE_FILES["kernel-policy-version.txt"]].decode().strip() != str(POLICY_VERSION) or profile["kernel_selinux_policy_version"] != POLICY_VERSION:
        raise InputError("Captured kernel and pinned init must both use policy version 30")
    extra_bytes = read_regular(supplement / "capture.json", nonempty=True)
    extra = json.loads(extra_bytes)
    if extra.get("complete") is not True or extra.get("base_capture_sha256") != digest(metadata_bytes)["sha256"]:
        raise InputError("Optional-policy capture is incomplete or belongs to another base capture")
    if extra.get("verified_base_files") != base_hashes:
        raise InputError("Optional-policy capture did not verify the same live vendor policy")
    for key in ("ro.product.model", "ro.build.display.id"):
        if extra.get("properties", {}).get(key) != metadata["properties"][key]:
            raise InputError(f"Optional-policy capture identity mismatch: {key}")
    entries = extra.get("optional_files", {})
    if set(entries) != set(OPTIONAL_FILES):
        raise InputError("Optional-policy inventory must explicitly cover ODM policy and genfs version")
    for name, remote in OPTIONAL_FILES.items():
        entry = entries[name]
        path = plain_path(supplement / name)
        if entry.get("remote") != remote:
            raise InputError(f"Incorrect optional-policy remote path: {name}")
        if type(entry.get("exit_code")) is not int:
            raise InputError(f"Optional-policy capture lacks an actual exit status: {name}")
        if entry.get("status") == "present" and entry.get("exit_code") == 0:
            data = read_regular(path)
            if any(entry.get(key) != value for key, value in digest(data).items()):
                raise InputError(f"Optional-policy capture hash mismatch: {name}")
            files[remote] = data
        elif entry.get("status") == "absent" and entry.get("exit_code") != 0:
            if path.exists() or "No such file or directory" not in entry.get("error", "") or entry.get("parent_probe", {}).get("exit_code") != 0:
                raise InputError(f"Unproven or conflicting absence: {name}")
        else:
            raise InputError(f"Optional input was unreadable or unclassified: {name}")
    return {"base": str(base), "base_metadata": digest(metadata_bytes),
            "supplement": str(supplement), "supplement_metadata": digest(extra_bytes),
            "mapping_version": mapping, "kernel_policy_version": POLICY_VERSION,
            "optional_files": entries, "verified_base_files": base_hashes}, files


def genfs_version(files: dict[str, bytes]) -> tuple[int, str]:
    data = files.get(OPTIONAL_FILES["genfs-labels-version.txt"])
    if data is None:
        return 202404, "vendor file absent; pinned libgenfslabelsversion default"
    try:
        # Rust str::trim uses Unicode White_Space. Python str.strip additionally
        # accepts U+001C..U+001F, which must not make an invalid vendor file valid.
        whitespace = "\t\n\v\f\r \x85\xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000"
        text = data.decode("utf-8").strip(whitespace)
        # Rust parse::<i32>: optional sign, ASCII decimal, signed 32-bit range.
        if not re.fullmatch(r"[+-]?[0-9]+", text):
            raise ValueError("not an i32")
        value = int(text)
        if not -(2 ** 31) <= value < 2 ** 31:
            raise ValueError("outside i32")
        return value, "captured vendor file"
    except (UnicodeError, ValueError):
        return 202404, "unparseable vendor file; pinned libgenfslabelsversion default"


def select_inputs(output: Path, captured: dict[str, bytes], mode: str,
                  debug_ramdisk_policy: Path | None = None) -> tuple[list[tuple[str, bytes]], dict]:
    system = output / "target/product/lya/system"
    roots = {"system": system, "system_ext": system / "system_ext", "product": system / "product"}
    selected = []
    absent = []

    def generated(remote, required=False, nonempty=None):
        partition, relative = remote.lstrip("/").split("/", 1)
        path = plain_path(roots[partition] / relative)
        if not path.exists() and not required:
            absent.append(remote)
            return
        selected.append((remote, read_regular(path, nonempty=required if nonempty is None else nonempty)))

    # IsSplitPolicyDevice() still tests this path even when a debug policy wins.
    split_marker = read_regular(system / "etc/selinux/plat_sepolicy.cil", nonempty=True)
    selection = {"scenario": mode, "actual_boot_selection_verified": False,
                 "split_policy_marker": digest(split_marker),
                 "assumptions": SELECTION_ASSUMPTIONS.get(mode, [])}
    if mode == "platform":
        generated("/system/etc/selinux/plat_sepolicy.cil", True)
    elif mode == "system-ext-userdebug":
        generated("/system_ext/etc/selinux/userdebug_plat_sepolicy.cil", True)
    elif mode == "debug-ramdisk-userdebug":
        if debug_ramdisk_policy is None:
            raise MissingPrerequisite("Debug-ramdisk scenario needs --debug-ramdisk-policy")
        selected.append(("/debug_ramdisk/userdebug_plat_sepolicy.cil", read_regular(debug_ramdisk_policy, nonempty=True)))
    else:
        raise InputError(f"Unknown policy scenario: {mode}")
    generated("/system/etc/selinux/mapping/28.0.cil", True)
    for remote in (
        "/system/etc/selinux/mapping/28.0.compat.cil",
        "/system_ext/etc/selinux/system_ext_sepolicy.cil",
        "/system_ext/etc/selinux/mapping/28.0.cil",
        "/system_ext/etc/selinux/mapping/28.0.compat.cil",
        "/product/etc/selinux/product_sepolicy.cil",
        "/product/etc/selinux/mapping/28.0.cil",
    ):
        generated(remote)
    for remote in (BASE_FILES["vendor-pub-versioned.cil"], BASE_FILES["vendor-sepolicy.cil"], OPTIONAL_FILES["odm-sepolicy.cil"]):
        if remote in captured:
            selected.append((remote, captured[remote]))
        elif remote.startswith("/odm/"):
            absent.append(remote)
        else:
            raise MissingPrerequisite(f"Required captured CIL missing: {remote}")
    version, reason = genfs_version(captured)
    generated(f"/system/etc/selinux/plat_sepolicy_genfs_{version}.cil", version >= 202504, nonempty=False)
    selection.update(genfs_labels_version=version, genfs_version_reason=reason, absent_optional_inputs=absent)
    return selected, selection


def compiler_command(compiler: Path, inputs: list[Path], binary: Path, contexts: Path) -> list[str]:
    # Exact OpenSplitPolicy ordering; replace only host paths and output sinks.
    return [str(compiler), str(inputs[0]), "-m", "-M", "true", "-G", "-N", "-v",
            "-c", str(POLICY_VERSION), str(inputs[1]), "-o", str(binary), "-f", str(contexts),
            *map(str, inputs[2:])]


def native_compiler(path: Path) -> dict:
    data = read_regular(path, nonempty=True)
    machine = {"x86_64": 62, "aarch64": 183}.get(platform.machine())
    if len(data) < 20 or data[:6] != b"\x7fELF\x02\x01" or machine is None or struct.unpack_from("<H", data, 18)[0] != machine:
        raise InputError(f"Expected native 64-bit host ELF secilc, not a target tool or script: {path}")
    if not os.access(path, os.X_OK):
        raise MissingPrerequisite(f"Host compiler is not executable: {path}")
    return {"path": str(path), **digest(data), "host_machine": platform.machine()}


def policy_header(data: bytes) -> dict:
    # libsepol/src/write.c: little-endian magic, string length, target string,
    # then policy version/config/table sizes. This is not a full policy parser.
    if len(data) < 32 or struct.unpack_from("<II", data)[0:2] != (0xF97CFF8C, 8) or data[8:16] != b"SE Linux":
        raise InputError("Compiler output lacks a SELinux kernel-policy header")
    version = struct.unpack_from("<I", data, 16)[0]
    if version != POLICY_VERSION:
        raise InputError(f"Compiler output policy version {version} differs from required 30")
    return {"binary_policy_version": version, "header_only": True, "full_policy_or_kernel_load_validation": False}


def report_destination(path: Path, inputs: list[Path]) -> Path:
    resolved = plain_path(path)
    reports = plain_path(ROOT / "reports")
    if resolved == reports or not resolved.is_relative_to(reports):
        raise InputError(f"Report must be a file inside {reports}")
    for source in inputs:
        if resolved == source.resolve() or (source.is_dir() and resolved.is_relative_to(source.resolve())):
            raise InputError("Report destination overlaps an input")
    if resolved.exists() and (not resolved.is_file() or resolved.stat().st_nlink != 1):
        raise InputError("Report destination must be a regular file without hardlinks")
    return resolved


def inspect(output, base, supplement, profile, android, mode, debug_policy, report, timeout=300):
    report["source_contract"] = verify_sources(android)
    capture, files = load_capture(base, supplement, profile)
    report["capture"] = capture
    selected, selection = select_inputs(output, files, mode, debug_policy)
    report["policy_selection"] = selection
    compiler = plain_path(output / "host/linux-x86/bin/secilc")
    report["compiler"] = native_compiler(compiler)
    work_root = plain_path(ROOT / "work")
    for source in (output, base, supplement, android):
        if work_root.is_relative_to(source.resolve()):
            raise InputError("Work destination overlaps an input tree")
    work_root.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="policy-check-", dir=work_root))
    (work / "tmp").mkdir()
    report["work_directory"] = str(work)
    staged = []
    report["inputs"] = []
    for remote, data in selected:
        target = work / "inputs" / remote.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        staged.append(target)
        report["inputs"].append({"device_path": remote, "staged_path": str(target), **digest(data)})
    binary, contexts = work / "policy.30", work / "file_contexts"
    command = compiler_command(compiler, staged, binary, contexts)
    log_out, log_err = work / "secilc.stdout.log", work / "secilc.stderr.log"
    entry = {"argv": command, "stdout": str(log_out), "stderr": str(log_err)}
    report["commands"].append(entry)
    with log_out.open("wb") as stdout, log_err.open("wb") as stderr:
        result = subprocess.run(command, stdout=stdout, stderr=stderr, cwd=work, timeout=timeout,
                                env={**os.environ, "LC_ALL": "C", "TMPDIR": str(work / "tmp")}, check=False)
    report["native_compile_ran"] = True
    entry["exit_code"] = result.returncode
    if result.returncode != 0:
        report.update(status="compile_failed", compile_pass=False)
        return 1
    data = read_regular(binary, nonempty=True)
    header = policy_header(data)
    report.update(status="compiled", compile_pass=True, compiled_policy={"path": str(binary), **digest(data), **header})
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--variant", choices=("vanilla", "gapps"))
    target.add_argument("--output-dir", type=Path, help="Android OUT_DIR with target/ and host/")
    parser.add_argument("--capture", type=Path, default=ROOT / "evidence/device-20261107T144108Z")
    parser.add_argument("--policy-capture", type=Path, help="Optional-policy inventory; defaults to work/latest-policy-capture")
    parser.add_argument("--source-dir", type=Path, default=ROOT / "work/android")
    parser.add_argument("--policy-mode", choices=("platform", "system-ext-userdebug", "debug-ramdisk-userdebug"), default="platform")
    parser.add_argument("--debug-ramdisk-policy", type=Path)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args(argv)
    output = args.output_dir or ROOT / "work" / ("out-" + args.variant)
    report_path = args.report or ROOT / "reports" / ("policy-" + (args.variant or "custom") + ".json")
    report = {"schema_version": 1, "started_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
              "status": "not_run", "compile_pass": False, "native_compile_ran": False,
              "output_directory": str(output.absolute()),
              "policy_version": POLICY_VERSION, "runtime_equivalent_neverallow_disabled": True,
              "policy_mode": args.policy_mode, "commands": [], "phone_operations": 0,
              "policy_selection": {"scenario": args.policy_mode, "actual_boot_selection_verified": False,
                                   "assumptions": SELECTION_ASSUMPTIONS[args.policy_mode]},
              "kernel_load_verified": False, "boot_verified": False, "flash_ready": False,
              "limitations": LIMITATIONS}
    code = 2
    inputs = [output, args.capture, args.source_dir]
    if args.policy_capture:
        inputs.append(args.policy_capture)
    if args.debug_ramdisk_policy:
        inputs.append(args.debug_ramdisk_policy)
    try:
        report_path = report_destination(report_path, inputs)
        if args.timeout <= 0:
            raise InputError("Timeout must be positive")
        if args.debug_ramdisk_policy and args.policy_mode != "debug-ramdisk-userdebug":
            raise InputError("--debug-ramdisk-policy requires its explicit policy scenario")
        supplement = args.policy_capture or Path(read_regular(ROOT / "work/latest-policy-capture", nonempty=True).decode().strip())
        inputs.append(supplement)
        report_path = report_destination(report_path, inputs)
        profile = json.loads(read_regular(ROOT / "config/device.json"))
        code = inspect(plain_path(output), plain_path(args.capture), plain_path(supplement), profile,
                       plain_path(args.source_dir), args.policy_mode, args.debug_ramdisk_policy, report, args.timeout)
    except MissingPrerequisite as exc:
        report.update(status="tool_error" if report["commands"] else "not_run", error=str(exc))
    except (InputError, OSError, ValueError, KeyError, TypeError, IndexError, subprocess.SubprocessError) as exc:
        report.update(status="tool_error" if report["commands"] else "inputs_rejected", error=str(exc))
    report["completed_utc"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    report["exit_code"] = code
    try:
        report_path = report_destination(report_path, inputs)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", prefix=".policy-report-", dir=report_path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(json.dumps(report, indent=2) + "\n")
        temporary.replace(report_path)
    except (InputError, OSError) as exc:
        print(f"Offline policy report refused: {exc}", file=sys.stderr)
        return 2
    print(f"Offline policy: {report['status']}; report: {report_path}")
    return code


if __name__ == "__main__":
    sys.exit(main())
