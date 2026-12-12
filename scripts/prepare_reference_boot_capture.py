#!/usr/bin/env python3
"""Check or package the isolated Huawei 4.9 boot capture; never build or flash.

--check-integration reads source/configuration only and prints a JSON report.
--package additionally verifies the linked build and creates an immutable,
content-addressed artifact. It retains the known-good ramdisk and modules by
reference; it neither rebuilds nor repackages them.
"""

import argparse
import gzip
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import sys
import tempfile

from elftools.elf.elffile import ELFFile


ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "artifacts/kernel-bpf-query-20261109"
SOURCE = ROOT / "work/kernel-reference-capture/kernel/source"
BUILD = ROOT / "work/kernel-reference-capture/out"
COMPONENTS = ROOT / "device/huawei/lya/boot-capture"
PINNED = {
    "kernel.img": "bada79b05371660434529fad61ca825bc063bf6f71b449371d40d6b03bd32e5c",
    "vmlinux": "05196fe8b36d2ab9f9d3f963633500f612d202e413b3cb28ae9220cbb7b2b6b7",
    ".config": "aee9f910330a5d15ada2c06642b7849b6391730dbecea05922c03ac1e4d4787d",
    "Module.symvers": "57d458cba4d752d14f5de60a59a7f8f221d9a3dcbdddff19164094b98e109ae8",
    "Image.gz": "288c968dd3dea2e798e0b0414a7f15ccb68f98116c970d3def7e4fcf83b768f7",
    "recovery_ramdisk.img": "47f221caf4cab1a2dfbe9fd77a22a5545735fd46a0564631eae9cb1a291fbf25",
}
RELEASE = "4.9.148-lya-diag-20261108+"
PAGE = 2048
METADATA = 0xF27000
PARTITION_BYTES = 25165824
SLOT_BYTES = 2048
SLOTS = 7
GUARD_BEFORE = 0x426F6F7443617074
GUARD_AFTER = 0x456E644361707475
SITES = ("entry", "post_el", "pre", "virtual", "kaslr")
PLUGIN_IDENTITY = "f3546340ba78cbe449d82de35e5e47bc775f4d54b51a6f519f15ca046cac4553"


class VerificationError(RuntimeError):
    pass


def require(condition, message):
    if not condition:
        raise VerificationError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def file_sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def name(path):
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return str(path.resolve())


def checked_file(path, expected):
    actual = file_sha(path)
    require(actual == expected, f"SHA256 mismatch: {path}")
    return {"path": name(path), "bytes": path.stat().st_size, "sha256": actual}


def uncomment(text):
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"//[^\n]*", "", text)


def check_integration(source, build):
    """Check source hooks, authoritative header copies and retained BPF sources."""
    baseline_manifest = json.loads((BASELINE / "manifest.json").read_text())
    for filename in (".config", "Module.symvers"):
        checked_file(BASELINE / filename, PINNED[filename])
        checked_file(build / filename, PINNED[filename])
    require((build / "include/config/kernel.release").read_text().strip() == RELEASE,
            "Kernel release changed; existing modules must not be reused")
    kernel = source / "arch/arm64/kernel"
    head = uncomment((kernel / "head.S").read_text())
    setup = uncomment((kernel / "setup.c").read_text())
    require('#include "lya-boot-capture-asm.h"' in head,
            "head.S does not include shared capture assembly")
    require('#include "lya-boot-capture-dump.h"' in setup,
            "setup.c does not include shared capture logger")
    snapshots = {
        "entry": "LYA_BC_ENTRY, LYA_BC_ENTRY, lya_ref_sctlr_write, lya_ref_entry",
        "post_el": "LYA_BC_POST_EL, LYA_BC_POST_EL, lya_ref_sctlr_write, lya_ref_post_el",
        "pre": "LYA_BC_PRE_ENABLE, LYA_BC_PRE_ENABLE, lya_ref_sctlr_write, lya_ref_pre",
        "kaslr": "LYA_BC_PRE_KASLR, LYA_BC_PRE_KASLR, lya_ref_kaslr_sctlr_write, lya_ref_kaslr",
    }
    patterns = {}
    for site, arguments in snapshots.items():
        pattern = r"lya_bc_snapshot\s+" + r"\s*,\s*".join(map(re.escape, arguments.split(", ")))
        require(len(re.findall(pattern, head)) == 1, f"Missing/duplicate {site} capture")
        patterns[site] = pattern
    require(len(re.findall(r"^\s*lya_bc_snapshot\b", head, re.M)) == 4,
            "Unexpected explicit snapshot hook count")
    positions = {
        "entry": r"ENTRY_NOTAG\(stext\)\s*" + patterns["entry"] + r"\s*bl\s+preserve_boot_args",
        "post_el": r"bl\s+el2_setup\s*" + patterns["post_el"],
        "virtual": r"__primary_switched:\s*lya_bc_virtual\s+lya_ref_sctlr_write,\s*lya_ref_virtual",
    }
    for site, pattern in positions.items():
        require(re.search(pattern, head), f"Capture is not at the required {site} boundary")
    pre_enable_routes = {}
    for site, target, operand in (("pre", "lya_ref_sctlr_write", "x0"),
                                  ("kaslr", "lya_ref_kaslr_sctlr_write", "x19")):
        msr = rf"\s*\.global\s+{target}\s*{target}:\s*msr\s+sctlr_el1,\s*{operand}"
        if re.search(patterns[site] + msr, head):
            pre_enable_routes[site] = "inline"
        else:
            require(re.search(rf"b\s+lya_ref_{site}_begin" + msr, head) and
                    re.search(patterns[site] + rf"\s*b\s+{target}\b", head),
                    f"Capture lacks the expected direct branch/return at {site} MSR")
            permanent_block = (r'\.pushsection\s+\.text,\s*"ax"\s*' + patterns[site] +
                               rf"\s*b\s+{target}\s*\.ltorg\s*\.popsection")
            require(re.search(permanent_block, head),
                    f"{site} detour and its literal pool must reside in permanent .text")
            pre_enable_routes[site] = "direct_branch_before_mmu_enable"
    require(len(re.findall(r"^\s*lya_bc_virtual\b", head, re.M)) == 1,
            "Unexpected virtual snapshot hook count")
    require(len(re.findall(r"^\s*lya_bc_storage\s+\.mmuoff\.data\.write\s*$", head, re.M)) == 1,
            "Capture storage must be emitted once in .mmuoff.data.write")
    require(re.search(r"lya_early_console_init\(\);\s*lya_boot_capture_dump\(\);", setup),
            "Capture logger must immediately follow lya_early_console_init")
    require(setup.count("lya_boot_capture_dump();") == 1, "Duplicate capture logger call")
    headers = {}
    include_pattern = r'#\s*include\s+"(lya-boot-capture-[^"/]+\.h)"'
    pending = {"lya-boot-capture-asm.h", "lya-boot-capture-layout.h", "lya-boot-capture-dump.h"}
    pending.update(re.findall(include_pattern, head + "\n" + setup))
    while pending:
        header = min(pending)
        pending.remove(header)
        path = COMPONENTS / header
        headers[header] = checked_file(kernel / header, file_sha(path))
        pending.update(set(re.findall(include_pattern, uncomment(path.read_text()))) - headers.keys())
    preserved = dict(baseline_manifest["prior_source_preservation"])
    state = baseline_manifest["source_state"]
    preserved.update(state.get("preserved_feature_sources", {}))
    preserved.update(state["changed_source_hashes"])
    for relative, expected in preserved.items():
        checked_file(source / relative, expected)
    return {
        "status": "source_integration_verified",
        "source": name(source), "build": name(build), "kernel_release": RELEASE,
        "config_sha256": PINNED[".config"],
        "module_symvers_sha256": PINNED["Module.symvers"],
        "source_files": {name(kernel / p): file_sha(kernel / p) for p in ("head.S", "setup.c")},
        "shared_headers": headers, "preserved_feature_sources": preserved,
        "pre_enable_routes": pre_enable_routes,
        "tables_enabled": '#include "lya-boot-capture-tables.h"' in head,
        "scope": "Source/config/module CRC checks; linked execution and hardware are not tested here.",
    }


def boot_id(payload):
    return hashlib.sha1(payload + struct.pack("<I", len(payload)) + bytes(12)).digest() + bytes(12)


def check_compiler_plugins(build):
    """Pin plugin bytes and options, including RANDSTRUCT seed, without logging it."""
    command_path = build / "arch/arm64/kernel/.setup.o.cmd"
    command = command_path.read_text().splitlines()[0]
    normalized, arguments, plugins = [], [], {}
    for option in re.findall(r"(?<!\S)-fplugin[^\s;]*", command):
        if option.startswith("-fplugin="):
            path = Path(option.split("=", 1)[1])
            if not path.is_absolute():
                path = build / path
            digest = file_sha(path)
            plugins[path.name] = digest
            normalized.append({"option": "-fplugin", "filename": path.name, "sha256": digest})
        else:
            normalized.append(option)
            arguments.append(option)
    identity = sha(json.dumps(normalized, sort_keys=True).encode())
    require(identity == PLUGIN_IDENTITY,
            "Compiler plugin bytes/options differ from known-good RANDSTRUCT/structleak settings")
    return {"normalized_identity_sha256": identity,
            "option_values_sha256": sha(json.dumps(arguments).encode()),
            "plugin_files_sha256": plugins, "command_file_sha256": file_sha(command_path),
            "seed_and_option_values_recorded": False}


def check_emulation(path, files, integration):
    report = json.loads(path.read_text())
    require(report.get("status") == "passed_reference_capture_emulation",
            "Whole-linked emulation report is missing a passing status")
    require(report.get("image_sha256") == files["Image"]["sha256"] and
            report.get("vmlinux_sha256") == files["vmlinux"]["sha256"],
            "Emulation report is for different Image/vmlinux bytes")
    require(report.get("tables_enabled") == integration["tables_enabled"],
            "Emulation did not use the integrated table-capture mode")
    source_hashes = report.get("source_hashes", {})
    required = {"scripts/verify_reference_boot_capture.py",
                "scripts/tests/reference-boot-capture-gdb.py",
                "scripts/tests/reference-boot-capture-tables.py",
                "scripts/tests/reference-boot-capture-ident.S",
                "scripts/tests/ack-mmu-bootstrap.S"}
    required.update(name(COMPONENTS / header) for header in integration["shared_headers"])
    require(required <= source_hashes.keys(), "Emulation report lacks required source/header hashes")
    for relative, expected in source_hashes.items():
        source = (ROOT / relative).resolve()
        require(source.is_relative_to(ROOT), "Emulation source hash is outside the repository")
        checked_file(source, expected)
    cases = report.get("cases", [])
    require(len(cases) == 8 and all(case.get("status") == "passed" for case in cases),
            "Expected eight passing CPU/KASLR/replay/post-init-resume cases")
    actual = {(case.get("cpu"), case.get("case"),
               case.get("details", {}).get("kaslr_delta_injected") if case.get("case") == "real_boot" else None)
              for case in cases}
    expected = {(cpu, "real_boot", delta) for cpu in ("cortex-a55", "cortex-a76") for delta in (0, 0x2000000)}
    expected.update((cpu, "sentinel_replays", None) for cpu in ("cortex-a55", "cortex-a76"))
    expected.update((cpu, "post_init_resume", None) for cpu in ("cortex-a55", "cortex-a76"))
    require(actual == expected, "Emulation cases do not cover both CPUs, KASLR, sentinel replays and post-init resume")
    lifecycle_flags = ("init_memory_zeroed", "executed_real_cpu_resume",
                       "committed_capture_unchanged", "resident_helpers_and_storage")
    for case in cases:
        if case["case"] == "post_init_resume":
            details = case.get("details", {})
            require(all(details.get(flag) is True for flag in lifecycle_flags) and
                    isinstance(details.get("stop_at_cpu_resume_return"), int),
                    "Post-init resume case lacks required lifecycle evidence")
    return {"path": name(path), "sha256": file_sha(path), "status": report["status"],
            "image_sha256": report["image_sha256"], "vmlinux_sha256": report["vmlinux_sha256"],
            "case_count": len(cases), "tables_enabled": report["tables_enabled"],
            "source_hashes": source_hashes, "limitations": report.get("limitations", [])}


def baseline_layout(original, baseline_gz):
    require(sha(original) == PINNED["kernel.img"], "Known-good kernel image hash mismatch")
    require(len(original) == PARTITION_BYTES and original[:8] == b"ANDROID!",
            "Unexpected known-good boot image size/magic")
    require(struct.unpack_from("<I", original, 36)[0] == PAGE, "Unexpected boot page size")
    require(struct.unpack_from("<I", original, 16)[0] == 0 and
            struct.unpack_from("<I", original, 24)[0] == 0,
            "Expected a separate kernel image without ramdisk or second payload")
    size = struct.unpack_from("<I", original, 8)[0]
    require(size == len(baseline_gz) and original[PAGE:PAGE + size] == baseline_gz,
            "Baseline gzip artifact differs from its boot payload")
    require(original[576:608] == boot_id(baseline_gz), "Baseline Android boot ID differs")
    require(not any(original[PAGE + size:METADATA]), "Baseline payload gap is not zero-filled")
    require(original[METADATA:METADATA + 4] == b"AVB0", "Missing fixed AVB metadata")
    return {"partition_bytes": PARTITION_BYTES, "page_bytes": PAGE,
            "payload_offset": PAGE, "metadata_offset": METADATA,
            "original_gzip_bytes": size, "tail_sha256": sha(original[METADATA:])}


def make_boot_image(original, payload):
    require(PAGE + len(payload) < METADATA, "Compressed kernel overlaps preserved metadata")
    result = bytearray(original)
    result[PAGE:METADATA] = payload + bytes(METADATA - PAGE - len(payload))
    struct.pack_into("<I", result, 8, len(payload))
    result[576:608] = boot_id(payload)
    header = bytearray(result[:PAGE])
    header[8:12] = original[8:12]
    header[576:608] = original[576:608]
    require(header == original[:PAGE], "Unexpected Android header change")
    require(result[METADATA:] == original[METADATA:] and len(result) == len(original),
            "Partition layout or inherited metadata changed")
    require(result[PAGE:PAGE + len(payload)] == payload, "Packaged gzip payload changed")
    return bytes(result)


class LinkedImage:
    def __init__(self, path):
        self.stream = path.open("rb")
        self.elf = ELFFile(self.stream)
        require(self.elf.elfclass == 64 and self.elf.little_endian and
                self.elf["e_machine"] == "EM_AARCH64", "Expected a little-endian AArch64 ELF")
        self.symtab = self.elf.get_section_by_name(".symtab")
        require(self.symtab is not None, "Linked ELF has no symbol table")

    def close(self):
        self.stream.close()

    def symbol(self, symbol):
        found = self.symtab.get_symbol_by_name(symbol) or []
        require(len(found) == 1, f"Expected one ELF symbol {symbol}")
        return int(found[0]["st_value"])

    def read(self, address, size):
        for section in self.elf.iter_sections():
            start, length = section["sh_addr"], section["sh_size"]
            if section["sh_type"] != "SHT_NOBITS" and start <= address and address + size <= start + length:
                return section.data()[address - start:address - start + size]
        raise VerificationError(f"ELF address is not file-backed: {address:#x}+{size:#x}")

    def certificate_list(self):
        size = struct.unpack("<Q", self.read(self.symbol("system_certificate_list_size"), 8))[0]
        require(0 < size < 1024 * 1024, "Unreasonable linked certificate-list size")
        return self.read(self.symbol("system_certificate_list"), size)


def check_capture_bytes(data):
    require(len(data) == SLOTS * SLOT_BYTES, "Wrong capture storage size")
    for slot in range(SLOTS):
        record = data[slot * SLOT_BYTES:(slot + 1) * SLOT_BYTES]
        require(struct.unpack_from("<Q", record, 0)[0] == GUARD_BEFORE and
                struct.unpack_from("<Q", record, SLOT_BYTES - 8)[0] == GUARD_AFTER,
                f"Capture guard mismatch in initialized slot {slot}")
        require(not any(record[8:-8]), f"Capture slot {slot} is not initially empty")


def check_direct_branch(linked, instruction_address, target, link=False):
    instruction = struct.unpack("<I", linked.read(instruction_address, 4))[0]
    displacement = instruction & 0x03FFFFFF
    if displacement & 0x02000000:
        displacement -= 1 << 26
    require(instruction >> 26 == (0x25 if link else 0x05) and
            instruction_address + displacement * 4 == target,
            f"Linked {'BL' if link else 'B'} target differs at {instruction_address:#x}")


def require_permanent_range(start, end, symbols, description):
    require(start < end and (end <= symbols["__init_begin"] or start >= symbols["__init_end"]),
            f"{description} overlaps memory cleared/unmapped by free_initmem")


def check_permanent_code(linked, start, end, symbols, description):
    require_permanent_range(start, end, symbols, description)
    section = linked.elf.get_section_by_name(".text")
    require(section is not None and section["sh_type"] == "SHT_PROGBITS" and
            section["sh_addr"] <= start < end <= section["sh_addr"] + section["sh_size"],
            f"{description} must be in permanent .text")
    literal_targets = []
    code = linked.read(start, end - start)
    for offset in range(0, len(code), 4):
        instruction = struct.unpack_from("<I", code, offset)[0]
        if instruction & 0x3B000000 != 0x18000000:
            continue
        displacement = (instruction >> 5) & 0x7FFFF
        if displacement & 0x40000:
            displacement -= 1 << 19
        target = start + offset + displacement * 4
        opcode, vector = instruction >> 30, bool(instruction & (1 << 26))
        size = (4, 8, 16 if vector else 4, 1)[opcode]
        require_permanent_range(target, target + size, symbols, description + " literal pool")
        require(section["sh_addr"] <= target and target + size <= section["sh_addr"] + section["sh_size"],
                f"{description} literal pool is outside permanent .text")
        linked.read(target, size)
        literal_targets.append({"instruction": f"0x{start + offset:016x}",
                                "target": f"0x{target:016x}", "bytes": size})
    return {"section": ".text", "start": f"0x{start:016x}", "end": f"0x{end:016x}",
            "outside_init_range": True, "literal_load_targets": literal_targets}


def check_linked(build, raw):
    linked = LinkedImage(build / "vmlinux")
    baseline = LinkedImage(BASELINE / "vmlinux")
    try:
        symbol_names = ["_text", "_edata", "_end", "__bss_start", "__bss_stop", "stext",
                        "__init_begin", "__init_end",
                        "preserve_boot_args", "el2_setup", "__primary_switched",
                        "lya_boot_capture_slots", "lya_boot_capture_slots_end",
                        "lya_ref_sctlr_write", "lya_ref_kaslr_sctlr_write"]
        symbol_names += [f"lya_ref_{site}_{edge}" for site in SITES for edge in ("begin", "end")]
        symbols = {key: linked.symbol(key) for key in symbol_names}
        system_map = {}
        wanted = set(symbol_names)
        for line in (build / "System.map").read_text().splitlines():
            fields = line.split()
            if len(fields) == 3 and fields[2] in wanted:
                require(fields[2] not in system_map, f"Duplicate System.map symbol: {fields[2]}")
                system_map[fields[2]] = int(fields[0], 16)
        require(system_map == symbols, "System.map differs from linked capture symbols")
        base = symbols["_text"]
        require(raw[56:60] == b"ARM\x64", "Raw Image has no ARM64 header")
        require(len(raw) == symbols["_edata"] - base, "Raw Image bounds differ from ELF _edata")
        reproduced = bytearray(len(raw))
        sections = []
        for section in linked.elf.iter_sections():
            if not section["sh_flags"] & 2 or section["sh_type"] == "SHT_NOBITS":
                continue
            offset, size = section["sh_addr"] - base, section["sh_size"]
            require(0 <= offset <= offset + size <= len(raw), f"Allocated ELF section outside Image: {section.name}")
            reproduced[offset:offset + size] = section.data()
            sections.append(section.name)
        require(bytes(reproduced) == raw, "Raw Image bytes differ from allocated ELF sections/zero gaps")
        first, end = symbols["lya_boot_capture_slots"], symbols["lya_boot_capture_slots_end"]
        require(first % SLOT_BYTES == 0 and end - first == SLOTS * SLOT_BYTES,
                "Capture storage alignment/size differs from fixed layout")
        require(base <= first < end <= symbols["_edata"] <= symbols["__bss_start"],
                "Capture storage overlaps BSS or lies outside loaded Image")
        require_permanent_range(first, end, symbols, "Capture storage")
        section = linked.elf.get_section_by_name(".mmuoff.data.write")
        require(section is not None and section["sh_type"] == "SHT_PROGBITS" and
                section["sh_flags"] & 3 == 3 and
                section["sh_addr"] <= first < end <= section["sh_addr"] + section["sh_size"],
                "Capture storage is not allocated writable PROGBITS in .mmuoff.data.write")
        check_capture_bytes(linked.read(first, end - first))
        require(symbols["lya_ref_entry_begin"] == symbols["stext"], "Entry hook is not first")
        require(symbols["lya_ref_virtual_begin"] == symbols["__primary_switched"],
                "Virtual hook is not first")
        pre_enable_routes = {}
        permanent_code = {}
        for site, target in (("pre", "lya_ref_sctlr_write"), ("kaslr", "lya_ref_kaslr_sctlr_write")):
            capture_end = symbols[f"lya_ref_{site}_end"]
            if capture_end == symbols[target]:
                pre_enable_routes[site] = "inline"
            else:
                check_direct_branch(linked, symbols[target] - 4, symbols[f"lya_ref_{site}_begin"])
                check_direct_branch(linked, capture_end, symbols[target])
                pre_enable_routes[site] = "direct_branch_before_mmu_enable"
            permanent_code[site] = check_permanent_code(
                linked, symbols[f"lya_ref_{site}_begin"], capture_end + 4,
                symbols, f"{site} capture code/return")
        require(linked.read(symbols["lya_ref_sctlr_write"], 4) == struct.pack("<I", 0xD5181000),
                "First enable instruction is not MSR SCTLR_EL1,x0")
        require(linked.read(symbols["lya_ref_kaslr_sctlr_write"], 4) == struct.pack("<I", 0xD5181013),
                "KASLR enable instruction is not MSR SCTLR_EL1,x19")
        for site in SITES:
            require(0 < symbols[f"lya_ref_{site}_end"] - symbols[f"lya_ref_{site}_begin"] < 65536,
                    f"Unreasonable capture hook size: {site}")
        for instruction_address, target in (
                (symbols["lya_ref_entry_end"], symbols["preserve_boot_args"]),
                (symbols["lya_ref_post_el_begin"] - 4, symbols["el2_setup"])):
            check_direct_branch(linked, instruction_address, target, link=True)
        require(linked.certificate_list() == baseline.certificate_list(),
                "Linked trusted certificate list changed; retained signed modules may not load")
        banner = linked.read(linked.symbol("linux_banner"), len(RELEASE) + 15)
        require(banner.startswith(("Linux version " + RELEASE + " ").encode()), "Linked release changed")
        return {"symbols": {key: f"0x{value:016x}" for key, value in symbols.items()},
                "allocated_sections_match_raw_image": sections,
                "storage_section": ".mmuoff.data.write", "storage_bytes": end - first,
                "storage_initialized_outside_bss": True, "slot_guards_verified": SLOTS,
                "storage_outside_init_range": True, "permanent_capture_code": permanent_code,
                "pre_enable_routes": pre_enable_routes,
                "trusted_certificate_list_sha256": sha(linked.certificate_list()),
                "scope": "Linked byte/layout checks, not execution or hardware tests."}
    finally:
        linked.close()
        baseline.close()


def package(source, build, artifacts, report_path, emulation_path):
    integration = check_integration(source, build)
    compiler_plugins = check_compiler_plugins(build)
    baseline_manifest = json.loads((BASELINE / "manifest.json").read_text())
    for filename, digest in PINNED.items():
        checked_file(BASELINE / filename, digest)
    retained = {}
    for relative, entry in baseline_manifest["files"].items():
        if relative.startswith("modules/") or relative in ("module-signing.crt", "recovery_ramdisk.img"):
            retained[relative] = checked_file(BASELINE / relative, entry["sha256"])
    original = (BASELINE / "kernel.img").read_bytes()
    layout = baseline_layout(original, (BASELINE / "Image.gz").read_bytes())
    inputs = {filename: build / filename for filename in ("vmlinux", "System.map", "Module.symvers", ".config")}
    inputs["Image"] = build / "arch/arm64/boot/Image"
    inputs["Image.gz"] = build / "arch/arm64/boot/Image.gz"
    files = {key: {"bytes": path.stat().st_size, "sha256": file_sha(path)} for key, path in inputs.items()}
    emulation = check_emulation(emulation_path, files, integration)
    packed = inputs["Image.gz"].read_bytes()
    raw = inputs["Image"].read_bytes()
    require(sha(packed) == files["Image.gz"]["sha256"] and sha(raw) == files["Image"]["sha256"],
            "Build images changed while being read")
    require(gzip.decompress(packed) == raw, "Build Image.gz does not decompress to build Image")
    linked = check_linked(build, raw)
    kernel = make_boot_image(original, packed)
    require(kernel != original, "Capture image is unexpectedly identical to baseline")
    artifact = artifacts / ("kernel-reference-capture-" + sha(kernel))
    for relative, path in inputs.items():
        checked_file(path, files[relative]["sha256"])
    files["kernel.img"] = {"bytes": len(kernel), "sha256": sha(kernel)}
    report = {
        "status": "packaged_linked_bytes_and_emulation_verified_not_device_tested",
        "artifact": name(artifact), "kernel_image": name(artifact / "kernel.img"),
        "kernel_sha256": sha(kernel), "kernel_release": RELEASE,
        "rollback_image": name(BASELINE / "kernel.img"), "rollback_sha256": PINNED["kernel.img"],
        "required_ramdisk": name(BASELINE / "recovery_ramdisk.img"),
        "required_ramdisk_sha256": PINNED["recovery_ramdisk.img"],
        "required_modem_driver_sha256": baseline_manifest["required_modem_driver_sha256"],
        "integration": integration, "linked": linked, "retained_files": retained,
        "compiler_plugins": compiler_plugins,
        "emulation": emulation,
        "boot_layout": layout, "gzip_bytes": len(packed), "raw_image_sha256": sha(raw),
        "allowed_header_changes": [[8, 12], [576, 608]],
        "metadata_preserved_not_resigned": True,
        "limitations": [
            "Diagnostic Huawei 4.9 reference capture; this is not the ACK port.",
            "Inherited AVB metadata is retained byte-for-byte, not regenerated or newly verified.",
            "Passing QEMU/GDB tests do not establish Kirin firmware/cache behavior or Android startup.",
        ],
        "preparation_script_sha256": file_sha(Path(__file__)), "files": files,
    }
    manifest = (json.dumps(report, indent=2, sort_keys=True) + "\n").encode()
    artifacts.mkdir(parents=True, exist_ok=True)
    if artifact.exists():
        require((artifact / "manifest.json").read_bytes() == manifest,
                "Existing content-addressed artifact has a different manifest; refusing overwrite")
        for relative, expected in files.items():
            checked_file(artifact / relative, expected["sha256"])
    else:
        with tempfile.TemporaryDirectory(prefix=".reference-capture-", dir=artifacts) as temporary:
            staging = Path(temporary) / "artifact"
            staging.mkdir()
            for relative, source_path in inputs.items():
                shutil.copyfile(source_path, staging / relative)
                checked_file(staging / relative, files[relative]["sha256"])
            (staging / "kernel.img").write_bytes(kernel)
            (staging / "manifest.json").write_bytes(manifest)
            require(check_integration(source, build) == integration,
                    "Source/configuration changed during packaging")
            require(check_compiler_plugins(build) == compiler_plugins and
                    check_emulation(emulation_path, files, integration) == emulation,
                    "Compiler options or emulation evidence changed during packaging")
            staging.rename(artifact)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=report_path.parent, prefix=".reference-capture-", delete=False) as stream:
        temporary_report = Path(stream.name)
        stream.write(manifest)
    temporary_report.replace(report_path)
    return report


def self_test():
    """Exercise image bounds/header preservation and reject corrupt record storage."""
    original = (BASELINE / "kernel.img").read_bytes()
    packed = (BASELINE / "Image.gz").read_bytes()
    baseline_layout(original, packed)
    require(make_boot_image(original, packed) == original, "Known-good repack did not round-trip")
    sample = gzip.compress(b"isolated packaging boundary test\n", mtime=0)
    changed = make_boot_image(original, sample)
    require(gzip.decompress(changed[PAGE:PAGE + len(sample)]) == b"isolated packaging boundary test\n",
            "Synthetic package failed to round-trip")
    one = struct.pack("<Q", GUARD_BEFORE) + bytes(SLOT_BYTES - 16) + struct.pack("<Q", GUARD_AFTER)
    records = one * SLOTS
    check_capture_bytes(records)
    negatives = 0
    for operation in (
        lambda: make_boot_image(original, bytes(METADATA - PAGE)),
        lambda: check_capture_bytes(records[:-1]),
        lambda: check_capture_bytes(bytes(8) + records[8:]),
        lambda: check_capture_bytes(records[:8] + b"\x01" + records[9:]),
        lambda: check_capture_bytes(records[:-8] + bytes(8)),
    ):
        try:
            operation()
        except VerificationError:
            negatives += 1
        else:
            raise VerificationError("A negative packaging/storage case was accepted")
    return {"status": "self_tests_passed", "negative_cases": negatives,
            "known_good_repack_identical": True, "synthetic_payload_roundtrip": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check-integration", action="store_true")
    mode.add_argument("--package", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--build", type=Path, default=BUILD)
    parser.add_argument("--artifacts", type=Path, default=ROOT / "artifacts")
    parser.add_argument("--report", type=Path, default=ROOT / "reports/kernel-reference-capture-preparation.json")
    parser.add_argument("--emulation-report", type=Path,
                        default=ROOT / "work/kernel-reference-capture/system-tests/report.json")
    args = parser.parse_args()
    try:
        if args.self_test:
            result = self_test()
        elif args.package:
            result = package(args.source.resolve(), args.build.resolve(), args.artifacts.resolve(),
                             args.report.resolve(), args.emulation_report.resolve())
        else:
            result = check_integration(args.source.resolve(), args.build.resolve())
        print(json.dumps(result, indent=2, sort_keys=True))
    except (VerificationError, OSError, ValueError, EOFError, struct.error) as error:
        print(f"REFERENCE_CAPTURE_FAILED: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
