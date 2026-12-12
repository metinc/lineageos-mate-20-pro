#!/usr/bin/env python3
"""Offline content checks for the experimental LYA system image; never flashes.

Uses debugfs read operations, never mounts or writes the source image. Sparse
images and embedded APEX payloads are expanded only inside the work directory.
Passing this tool is necessary but insufficient for a phone boot attempt.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import posixpath
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SPARSE_MAGIC = 0xED26FF3A
MAX_MEMBER = 2 * 1024**3
GAPPS_PACKAGES = {
    "com.google.android.gms": "Google Play services",
    "com.android.vending": "Google Play Store",
    "com.google.android.gsf": "Google Services Framework",
}


class InspectionError(Exception):
    pass


def run(args: list[str], *, timeout: int = 180) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              check=False, timeout=timeout, env={**os.environ, "LC_ALL": "C"})
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise InspectionError(str(exc)) from exc


def debug_quote(value: str) -> str:
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise InspectionError("Control characters are not supported in debugfs paths")
    return '"' + value.replace('\\', '\\\\').replace('"', '\\"') + '"'


def image_info(image: Path) -> dict:
    size = image.stat().st_size
    with image.open("rb") as stream:
        head = stream.read(4096)
    if len(head) >= 28 and struct.unpack_from("<I", head)[0] == SPARSE_MAGIC:
        magic, major, minor, hdr, chunk, block, blocks, chunks, checksum = struct.unpack_from(
            "<IHHHHIIII", head)
        if major != 1 or hdr < 28 or chunk < 12 or block < 512 or block % 4 or not blocks:
            raise InspectionError("Invalid Android sparse image header")
        return {"format": "android_sparse", "file_bytes": size,
                "expanded_bytes": block * blocks, "sparse_chunks": chunks}
    if len(head) < 2048 or head[1080:1082] != b"\x53\xef":
        raise InspectionError("Expected raw EXT4 or Android sparse EXT4 image")
    blocks = struct.unpack_from("<I", head, 1028)[0]
    log_block = struct.unpack_from("<I", head, 1048)[0]
    if log_block > 6:
        raise InspectionError("Invalid ext filesystem block size")
    incompat = struct.unpack_from("<I", head, 1120)[0]
    if not incompat & 0x40:
        raise InspectionError("Expected EXT4 with extents, not a legacy ext2/ext3 filesystem")
    if incompat & 0x80:
        blocks |= struct.unpack_from("<I", head, 1360)[0] << 32
    filesystem_bytes = blocks * (1024 << log_block)
    if not blocks or filesystem_bytes > size:
        raise InspectionError("EXT4 filesystem is truncated")
    return {"format": "raw_ext4", "file_bytes": size, "expanded_bytes": size,
            "filesystem_bytes": filesystem_bytes, "block_bytes": 1024 << log_block}


class Ext4:
    def __init__(self, image: Path, temp: Path):
        self.image, self.temp = image, temp
        self.cache: dict[str, dict | None] = {}

    def command(self, command: str) -> subprocess.CompletedProcess:
        result = run(["debugfs", "-R", command, str(self.image)])
        if result.returncode:
            raise InspectionError(result.stderr.decode(errors="replace").strip())
        return result

    def stat(self, path: str) -> dict | None:
        if path not in self.cache:
            result = self.command("stat " + debug_quote(path))
            text = result.stdout.decode(errors="replace")
            inode = re.search(r"^Inode:\s+(\d+)\s+Type:\s+(\S+)\s+Mode:\s+([0-7]+)", text, re.M)
            size = re.search(r"^User:.*?\bSize:\s+(\d+)", text, re.M)
            if not inode:
                error = result.stderr.decode(errors="replace")
                if "File not found" in error or "not a directory" in error.lower():
                    self.cache[path] = None
                else:
                    raise InspectionError(f"Cannot stat {path}: {error.strip()}")
            else:
                target = re.search(r'^Fast link dest: "(.*)"$', text, re.M)
                self.cache[path] = {"inode": int(inode[1]), "type": inode[2],
                                    "mode": int(inode[3], 8), "size": int(size[1]) if size else None,
                                    "link": target[1] if target else None}
        return self.cache[path]

    def resolve(self, path: str, limit: int = 16) -> str:
        # Resolve each component explicitly; debugfs namei does not follow links.
        parts = path.strip("/").split("/") if path != "/" else []
        current = "/"
        for index, name in enumerate(parts):
            current = posixpath.normpath(posixpath.join(current, name))
            info = self.stat(current)
            if info and info["type"] == "symlink":
                if limit <= 0 or info["link"] is None:
                    raise InspectionError(f"Unresolvable symlink: {current}")
                target = info["link"]
                if not target.startswith("/"):
                    target = posixpath.join(posixpath.dirname(current), target)
                target = posixpath.join(target, *parts[index + 1:])
                return self.resolve(posixpath.normpath(target), limit - 1)
        return current

    def listdir(self, path: str) -> list[dict]:
        path = self.resolve(path)
        info = self.stat(path)
        if not info or info["type"] != "directory":
            return []
        result = self.command("ls -p " + debug_quote(path))
        entries = []
        for line in result.stdout.decode(errors="strict").splitlines():
            if not line:
                continue
            fields = line.split("/")
            if len(fields) != 8 or fields[0] or fields[-1]:
                raise InspectionError(f"Unexpected debugfs directory entry: {line!r}")
            _, inode, mode, uid, gid, name, size, _ = fields
            if name in (".", "..") or inode == "0":
                continue
            entries.append({"name": name, "inode": int(inode), "mode": int(mode, 8),
                            "size": int(size) if size else None,
                            "path": posixpath.join(path, name)})
        return entries

    def walk(self, path: str, depth: int = 5):
        for entry in self.listdir(path):
            kind = entry["mode"] & 0o170000
            if kind == 0o040000 and depth:
                yield from self.walk(entry["path"], depth - 1)
            elif kind == 0o100000:
                yield entry

    def dump(self, path: str, dest: Path, limit: int = MAX_MEMBER) -> Path:
        path = self.resolve(path)
        info = self.stat(path)
        if not info or info["type"] != "regular" or info["size"] is None:
            raise InspectionError(f"Not a regular file: {path}")
        if info["size"] > limit:
            raise InspectionError(f"File exceeds inspection limit: {path}")
        self.command("dump " + debug_quote(path) + " " + debug_quote(str(dest)))
        if not dest.is_file() or dest.stat().st_size != info["size"]:
            raise InspectionError(f"debugfs dump failed or was truncated: {path}")
        return dest

    def read(self, path: str, limit: int = 8 * 1024**2) -> bytes:
        with tempfile.TemporaryDirectory(prefix="read-", dir=self.temp) as directory:
            return self.dump(path, Path(directory) / "file", limit).read_bytes()

    def prefix(self, path: str, length: int = 64) -> bytes:
        # debugfs can address a file's first logical block directly, avoiding
        # dumping a large shared library just to inspect its ELF identification.
        path = self.resolve(path)
        info = self.stat(path)
        if not info or info["type"] != "regular":
            return b""
        result = self.command("bmap " + debug_quote(path) + " 0")
        number = result.stdout.strip()
        if not number.isdigit() or number == b"0":
            return b""
        blocksize = image_info(self.image)["block_bytes"]
        with self.image.open("rb") as stream:
            stream.seek(int(number) * blocksize)
            return stream.read(min(length, info["size"]))


def elf_identity(data: bytes) -> dict | None:
    if len(data) < 20 or data[:4] != b"\x7fELF" or data[4] not in (1, 2) or data[5] != 1:
        return None
    return {"bits": 32 if data[4] == 1 else 64,
            "machine": struct.unpack_from("<H", data, 18)[0]}


def aliases_input(output: Path, inputs: tuple[Path, ...]) -> bool:
    for source in inputs:
        if output.resolve() == source.resolve():
            return True
        try:
            if output.samefile(source):
                return True
        except FileNotFoundError:
            pass
    return False


def zip_member(zf: zipfile.ZipFile, name: str, dest: Path, limit: int = MAX_MEMBER) -> Path:
    matching = [entry for entry in zf.infolist() if entry.filename == name]
    if len(matching) != 1 or matching[0].is_dir() or matching[0].file_size > limit:
        raise InspectionError(f"Missing, duplicated, or oversized ZIP member {name}")
    with zf.open(matching[0]) as source, dest.open("wb") as target:
        shutil.copyfileobj(source, target, 1024**2)
    if dest.stat().st_size != matching[0].file_size:
        raise InspectionError(f"Truncated ZIP member {name}")
    return dest


def protobuf_name(data: bytes) -> str | None:
    """Read field 1 (name) from an ApexManifest protobuf, skipping other fields."""
    def varint(offset):
        value = 0
        for shift in range(0, 70, 7):
            if offset >= len(data):
                raise InspectionError("Truncated APEX manifest protobuf")
            byte = data[offset]; offset += 1
            value |= (byte & 127) << shift
            if byte < 128:
                return value, offset
        raise InspectionError("Invalid protobuf varint")
    offset = 0
    while offset < len(data):
        tag, offset = varint(offset)
        field, wire = tag >> 3, tag & 7
        if wire == 2:
            size, offset = varint(offset)
            if offset + size > len(data):
                raise InspectionError("Truncated APEX manifest field")
            value = data[offset:offset + size]; offset += size
            if field == 1:
                return value.decode("utf-8", errors="strict")
        elif wire == 0:
            _, offset = varint(offset)
        elif wire in (1, 5):
            offset += 8 if wire == 1 else 4
        else:
            raise InspectionError("Unsupported APEX manifest protobuf wire type")
    return None


def apex_name(fs: Ext4, root: str) -> str | None:
    for filename in ("apex_manifest.json", "apex_manifest.pb"):
        path = posixpath.join(root, filename)
        if fs.stat(path):
            data = fs.read(path, 1024**2)
            return json.loads(data)["name"] if filename.endswith("json") else protobuf_name(data)
    return None


def binary_xml_package(data: bytes) -> str | None:
    """Parse the manifest package attribute; not an APK signature verifier."""
    if data.lstrip().startswith(b"<"):
        return ET.fromstring(data).get("package")
    if len(data) < 8 or struct.unpack_from("<H", data)[0] != 3:
        raise InspectionError("Not Android binary XML")
    strings: list[str] = []
    offset, end = struct.unpack_from("<HI", data, 2)
    if end > len(data) or offset < 8:
        raise InspectionError("Truncated Android XML")
    def length8(buf, pos):
        n = buf[pos]; pos += 1
        if n & 0x80:
            n = ((n & 0x7f) << 8) | buf[pos]; pos += 1
        return n, pos
    def length16(buf, pos):
        n = struct.unpack_from("<H", buf, pos)[0]; pos += 2
        if n & 0x8000:
            n = ((n & 0x7fff) << 16) | struct.unpack_from("<H", buf, pos)[0]; pos += 2
        return n, pos
    while offset + 8 <= end:
        kind, header, size = struct.unpack_from("<HHI", data, offset)
        if header < 8 or size < header or offset + size > end:
            raise InspectionError("Invalid Android XML chunk")
        chunk = data[offset:offset + size]
        if kind == 1:
            count, styles, flags, start, style_start = struct.unpack_from("<IIIII", chunk, 8)
            if count > 100000 or header + count * 4 > size or start > size:
                raise InspectionError("Invalid XML string pool")
            strings = []
            for i in range(count):
                pos = start + struct.unpack_from("<I", chunk, header + i * 4)[0]
                if flags & 0x100:
                    _, pos = length8(chunk, pos)
                    length, pos = length8(chunk, pos)
                    if pos + length > size:
                        raise InspectionError("Truncated XML string")
                    strings.append(chunk[pos:pos + length].decode("utf-8"))
                else:
                    length, pos = length16(chunk, pos)
                    if pos + length * 2 > size:
                        raise InspectionError("Truncated XML string")
                    strings.append(chunk[pos:pos + length * 2].decode("utf-16-le"))
        elif kind == 0x102:
            name = struct.unpack_from("<I", chunk, header + 4)[0]
            attr_start, attr_size, count = struct.unpack_from("<HHH", chunk, header + 8)
            if name >= len(strings) or attr_size < 20:
                raise InspectionError("Invalid XML element")
            if strings[name] == "manifest":
                for i in range(count):
                    pos = header + attr_start + i * attr_size
                    if pos + 20 > size:
                        raise InspectionError("Truncated XML attribute")
                    _, attr_name, raw = struct.unpack_from("<III", chunk, pos)
                    value_type = chunk[pos + 15]
                    typed = struct.unpack_from("<I", chunk, pos + 16)[0]
                    if attr_name < len(strings) and strings[attr_name] == "package":
                        index = raw if raw != 0xffffffff else typed if value_type == 3 else 0xffffffff
                        if index >= len(strings):
                            raise InspectionError("Invalid package attribute")
                        return strings[index]
        offset += size
    return None


def apk_identity(path: Path) -> dict:
    with zipfile.ZipFile(path) as archive:
        manifest = archive.getinfo("AndroidManifest.xml")
        if manifest.file_size > 8 * 1024**2:
            raise InspectionError("APK manifest too large")
        package = binary_xml_package(archive.read(manifest))
        dex = [item for item in archive.infolist()
               if re.fullmatch(r"classes\d*\.dex", item.filename) and item.file_size >= 8]
        has_code = False
        for item in dex:
            with archive.open(item) as stream:
                if stream.read(4) == b"dex\n":
                    has_code = True
                    break
        return {"package": package, "has_dex": has_code,
                "signature_verified": False}


def inspect(image: Path, config: dict, work: Path, require_gapps: bool) -> dict:
    report = {"image": str(image), "checks": [], "errors": [], "warnings": [],
              "phone_operations": 0, "source_image_modified": False,
              "static_pass": False, "boot_verified": False,
              "kernel_compatibility_verified": False, "flash_ready": False,
              "gapps_required": require_gapps}
    def check(name, passed, details):
        report["checks"].append({"name": name, "passed": bool(passed), "details": details})
    info = image_info(image)
    report["image_info"] = info
    bound = config["system_partition_bytes"]
    fits = info["expanded_bytes"] <= bound
    check("partition_size", fits, {"expanded_bytes": info["expanded_bytes"], "limit_bytes": bound})
    if not fits:
        report["errors"].append("Expanded image exceeds the system partition; inspection stopped before conversion")
        return report
    with tempfile.TemporaryDirectory(prefix="image-", dir=work) as temporary:
        temp = Path(temporary)
        raw = image
        if info["format"] == "android_sparse":
            if not shutil.which("simg2img"):
                raise InspectionError("simg2img is required for sparse input")
            if shutil.disk_usage(work).free < info["expanded_bytes"] + 256 * 1024**2:
                raise InspectionError("Insufficient free work space for sparse expansion")
            raw = temp / "system.raw.img"
            result = run(["simg2img", str(image), str(raw)], timeout=600)
            if result.returncode:
                raise InspectionError("simg2img failed: " + result.stderr.decode(errors="replace"))
            raw_info = image_info(raw)
            if raw_info["format"] != "raw_ext4" or raw_info["expanded_bytes"] != info["expanded_bytes"]:
                raise InspectionError("Sparse expansion size or filesystem mismatch")
            report["expanded_image_info"] = raw_info
        fs = Ext4(raw, temp)
        root_system = fs.stat("/system")
        resolved_init = fs.resolve("/init")
        init = fs.stat(resolved_init)
        init_elf = elf_identity(fs.prefix(resolved_init)) if init else None
        sar = bool(root_system and root_system["type"] == "directory" and init and
                   init["type"] == "regular" and init["mode"] & 0o111 and
                   init_elf == {"bits": 64, "machine": 183})
        check("arm64_system_as_root", sar, {"init_path": resolved_init, "init_elf": init_elf})
        props = {}
        prop_paths = []
        for path in ("/system/build.prop", "/system/system_ext/etc/build.prop",
                     "/system/product/etc/build.prop", "/system/product/build.prop"):
            if fs.stat(path):
                prop_paths.append(path)
                for line in fs.read(path).decode(errors="strict").splitlines():
                    if line and not line.lstrip().startswith("#") and "=" in line:
                        key, value = line.split("=", 1)
                        props[key.strip()] = value.strip()
        android = props.get("ro.build.version.release", props.get("ro.system.build.version.release"))
        lineage = props.get("ro.lineage.build.version", props.get("ro.lineage.version", ""))
        expected_lineage = str(config["target_lineage"])
        check("android_version", android == str(config["target_android"]),
              {"actual": android, "expected": config["target_android"], "property_files": prop_paths})
        check("lineage_version", bool(re.match(re.escape(expected_lineage) + r"(?:$|[-.])", lineage)),
              {"actual": lineage, "expected": expected_lineage})
        abi32 = props.get("ro.system.product.cpu.abilist32", props.get("ro.product.cpu.abilist32", ""))
        check("arm32_vendor_support_declared", "armeabi-v7a" in abi32.split(","), {"abilist32": abi32})
        mapping = f'/system/etc/selinux/mapping/{config["vendor_selinux"]}.cil'
        mapping_data = fs.read(mapping) if fs.stat(mapping) else b""
        substantive = b"\n".join(line.split(b";", 1)[0].strip() for line in mapping_data.splitlines())
        mapping_ok = (b"(typeattributeset" in substantive and
                      ("_" + config["vendor_selinux"].replace(".", "_")).encode() in substantive)
        check("selinux_vendor_mapping", mapping_ok,
              {"path": mapping, "bytes": len(mapping_data), "policy_compiled_with_vendor": False})
        report["warnings"].append("Mapping presence is not a successful combined platform/vendor SELinux policy compile")
        vndk = []
        gapps = {}
        archive_errors = []
        essential = {"libbase.so", "libc++.so", "libutils.so", "libhidlbase.so"}
        def libraries(inner: Ext4, directories: list[str], expected: dict) -> list[str]:
            verified = []
            for directory in directories:
                for entry in inner.walk(directory, depth=3):
                    if entry["name"].endswith(".so") and elf_identity(inner.prefix(entry["path"])) == expected:
                        verified.append(entry["name"])
            return sorted(set(verified))
        def inspect_apks(inner: Ext4, base: str, origin: str):
            for entry in inner.walk(base, depth=4):
                if not entry["name"].endswith(".apk"):
                    continue
                with tempfile.TemporaryDirectory(prefix="apk-", dir=temp) as apkdir:
                    try:
                        apk = inner.dump(entry["path"], Path(apkdir) / "app.apk")
                        identity = apk_identity(apk)
                        if identity["package"] in GAPPS_PACKAGES:
                            gapps[identity["package"]] = {**identity,
                                "location": origin + entry["path"], "bytes": apk.stat().st_size}
                    except (InspectionError, OSError, ValueError, KeyError, struct.error,
                            IndexError, zipfile.BadZipFile, ET.ParseError) as exc:
                        archive_errors.append({"path": origin + entry["path"], "error": str(exc)})
        def inspect_payload(inner: Ext4, base: str, origin: str):
            identity = apex_name(inner, base)
            if identity == f'com.android.vndk.v{config["vndk"]}':
                libs = {}
                for abi, expected in (("lib", {"bits": 32, "machine": 40}),
                                      ("lib64", {"bits": 64, "machine": 183})):
                    libs[abi] = libraries(inner, [posixpath.join(base, abi)], expected)
                vndk.append({"identity": identity, "location": origin + base, "libraries": libs,
                             "both_abis_verified": all(essential.issubset(libs[abi]) for abi in ("lib", "lib64"))})
            if require_gapps:
                for directory in ("app", "priv-app"):
                    inspect_apks(inner, posixpath.join(base, directory), origin)
        for directory in ("/system/apex", "/system/system_ext/apex", "/system/product/apex"):
            for entry in fs.listdir(directory):
                if entry["mode"] & 0o170000 == 0o040000:
                    inspect_payload(fs, entry["path"], "")
                elif entry["name"].endswith((".apex", ".capex")):
                    # Inspect every APEX identity rather than trusting its filename.
                    with tempfile.TemporaryDirectory(prefix="apex-", dir=temp) as apexdir:
                        apexdir = Path(apexdir)
                        try:
                            archive_path = fs.dump(entry["path"], apexdir / "outer.zip")
                            with zipfile.ZipFile(archive_path) as archive:
                                if "original_apex" in archive.namelist():
                                    archive_path = zip_member(archive, "original_apex", apexdir / "inner.zip")
                            with zipfile.ZipFile(archive_path) as archive:
                                payload = zip_member(archive, "apex_payload.img", apexdir / "payload.img")
                            payload_info = image_info(payload)
                            if payload_info["format"] != "raw_ext4":
                                raise InspectionError("APEX payload is not raw EXT4")
                            inspect_payload(Ext4(payload, temp), "/", entry["path"] + "!")
                        except (InspectionError, OSError, ValueError, KeyError, struct.error,
                                zipfile.BadZipFile) as exc:
                            archive_errors.append({"path": entry["path"], "error": str(exc)})
        # Older vendor bridges can use ordinary versioned VNDK directories.
        # Check actual ELF content in both ABI trees, including the VNDK-SP set.
        legacy_libs = {}
        for abi, expected in (("lib", {"bits": 32, "machine": 40}),
                              ("lib64", {"bits": 64, "machine": 183})):
            legacy_libs[abi] = libraries(fs,
                [f'/system/{abi}/{name}-{config["vndk"]}' for name in ("vndk", "vndk-sp")], expected)
        if any(legacy_libs.values()):
            vndk.append({"identity": "versioned_VNDK_directories", "location": "/system/lib{,64}/vndk*-" + str(config["vndk"]),
                         "libraries": legacy_libs,
                         "both_abis_verified": all(essential.issubset(legacy_libs[abi]) for abi in ("lib", "lib64"))})
        report["vndk_candidates"] = vndk
        check("vndk28_arm32_arm64_payload", any(item["both_abis_verified"] for item in vndk),
              {"required_identity": f'com.android.vndk.v{config["vndk"]}',
               "required_each_abi": ["libbase.so", "libc++.so", "libutils.so", "libhidlbase.so"]})
        if require_gapps:
            for base in ("/system", "/system/product", "/system/system_ext"):
                for directory in ("app", "priv-app"):
                    inspect_apks(fs, posixpath.join(base, directory), "")
            for package, name in GAPPS_PACKAGES.items():
                check("gapps_" + package, package in gapps and gapps[package]["has_dex"],
                      {"name": name, "apk": gapps.get(package)})
            report["warnings"].append("GApps check verifies APK package identity and DEX presence, not signing, permissions, login or Play Integrity")
        report["gapps_packages"] = gapps
        report["archive_inspection_errors"] = archive_errors
        if archive_errors:
            report["warnings"].append("Some archives were unreadable or used unsupported payload filesystems; inspect archive_inspection_errors")
    report["static_pass"] = all(item["passed"] for item in report["checks"])
    report["unresolved_gates"] = ["kernel_4_9_interfaces_and_BPF", "combined_vendor_SELinux_policy",
                                  "vendor_HAL_linking", "device_boot_and_ADB", "hardware_tests"]
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--config", type=Path, default=ROOT / "config/device.json")
    parser.add_argument("--work-dir", type=Path, default=ROOT / "work/image-preflight")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--require-gapps", action="store_true")
    args = parser.parse_args()
    report = {"static_pass": False, "boot_verified": False, "flash_ready": False,
              "kernel_compatibility_verified": False, "phone_operations": 0}
    try:
        image = args.image.resolve(strict=True)
        if not shutil.which("debugfs"):
            raise InspectionError("debugfs from e2fsprogs is required")
        config = json.loads(args.config.read_text())
        args.work_dir.mkdir(parents=True, exist_ok=True)
        work = args.work_dir.resolve()
        if args.output and aliases_input(args.output, (image, args.config)):
            raise InspectionError("Output must not overwrite the image or device config")
        report = inspect(image, config, work, args.require_gapps)
        digest = hashlib.sha256()
        with image.open("rb") as stream:
            for chunk in iter(lambda: stream.read(8 * 1024**2), b""):
                digest.update(chunk)
        report["sha256"] = digest.hexdigest()
    except (InspectionError, OSError, ValueError, KeyError, struct.error, UnicodeError,
            IndexError, zipfile.BadZipFile) as exc:
        report["errors"] = [str(exc)]
    rendered = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    if args.output:
        # Never write a report over an input, including on a failed check.
        if aliases_input(args.output, (args.image, args.config)):
            print(rendered, end="")
            return 2
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered)
    print(rendered, end="")
    return 0 if report["static_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
