#!/usr/bin/env python3
"""Bind the isolated netd audit to the actual image; never load BPF or flash.

This checks ELF bytes/relocations, not verifier or loader compatibility.
The existing isolated audit remains a prerequisite with its own limitations.
"""
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import tempfile
import zipfile

from elftools.elf.elffile import ELFFile
from elftools.elf.relocation import RelocationSection
from check_image import Ext4

ROOT = Path(__file__).resolve().parents[1]


def fingerprint(path):
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return {"path": str(path.relative_to(ROOT)), "bytes": path.stat().st_size,
            "sha256": digest}


def elf_contract(path):
    with path.open("rb") as stream:
        elf = ELFFile(stream)
        assert elf["e_machine"] == "EM_BPF" and elf.elfclass == 64
        sections = {s.name: {"bytes": s["sh_size"],
                            "sha256": hashlib.sha256(s.data()).hexdigest()}
                    for s in elf.iter_sections() if s["sh_flags"] & 2}
        relocations = []
        for section in elf.iter_sections():
            if not isinstance(section, RelocationSection):
                continue
            target = elf.get_section(section["sh_info"])
            if target.name not in sections:
                continue
            symbols = elf.get_section(section["sh_link"])
            for relocation in section.iter_relocations():
                symbol = symbols.get_symbol(relocation["r_info_sym"])
                index = symbol["st_shndx"]
                symbol_section = elf.get_section(index).name if isinstance(index, int) else index
                relocations.append((target.name, relocation["r_offset"],
                                    relocation["r_info_type"], symbol.name, symbol_section,
                                    symbol["st_value"], symbol["st_size"],
                                    relocation.entry.get("r_addend", 0)))
        return {"allocated_sections": sections, "relocations": sorted(relocations)}


def extract_member(archive, member, destination):
    with zipfile.ZipFile(archive) as z:
        assert z.getinfo(member).file_size < 512 * 1024**2
        destination.write_bytes(z.read(member))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--variant", choices=["vanilla", "gapps"], default="vanilla")
    args = parser.parse_args()
    image = ROOT / f"work/out-{args.variant}/target/product/lya/system.img"
    work = Path(tempfile.mkdtemp(prefix="bpf-built-image-", dir=ROOT / "work"))
    image_fs = Ext4(image, work)
    capex = image_fs.dump("/system/apex/com.android.tethering.capex", work / "tethering.capex")
    extract_member(capex, "original_apex", work / "original.apex")
    extract_member(work / "original.apex", "apex_payload.img", work / "payload.img")
    apex_fs = Ext4(work / "payload.img", work)
    files = {}
    for name in ["/etc/netbpfload.rc", "/etc/netbpfload.35rc", "/bin/netbpfload"]:
        files[name] = apex_fs.dump(name, work / Path(name).name)
    for entry in apex_fs.walk("/etc/bpf"):
        if entry["path"].endswith(".o"):
            files[entry["path"]] = apex_fs.dump(entry["path"], work / Path(entry["path"]).name)
    platform_rc = image_fs.dump("/system/etc/init/netbpfload.rc", work / "platform-netbpfload.rc")
    props = image_fs.read("/system/build.prop").decode()
    assert "ro.build.version.sdk=37\n" in props and "ro.build.version.codename=REL\n" in props
    assert "reboot_on_failure reboot,bpfloader-failed" in files["/etc/netbpfload.35rc"].read_text()
    assert "wait_for_prop bpf.progs_loaded 1" in platform_rc.read_text()

    isolated = ROOT / "work/bpf-contract/netd.o"
    reference = json.loads((ROOT / "reports/bpf-netd-contract.json").read_text())
    assert fingerprint(isolated)["sha256"] == reference["object_sha256"]
    compiled = elf_contract(files["/etc/bpf/mainline/netd.o"])
    assert compiled == elf_contract(isolated), "netd code, map/program metadata or relocations changed"
    assert compiled["allocated_sections"][".android_progs"]["bytes"] == 50 * 180
    assert compiled["allocated_sections"][".android_maps"]["bytes"] == 35 * 192

    inventory = {}
    for name, path in files.items():
        item = fingerprint(path)
        if path.suffix == ".o":
            sections = elf_contract(path)["allocated_sections"]
            for section, size, label in [(".android_progs", 180, "program_definitions"),
                                         (".android_maps", 192, "map_definitions")]:
                length = sections.get(section, {}).get("bytes", 0)
                assert length % size == 0
                item[label] = length // size
        inventory[name] = item
    report = {
        "status": "built_netd_contract_matches_isolated_audit",
        "created_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "variant": args.variant, "system_image": fingerprint(image),
        "work_directory": str(work.relative_to(ROOT)), "capex": fingerprint(capex),
        "apex": fingerprint(work / "original.apex"), "payload": fingerprint(work / "payload.img"),
        "files": inventory, "platform_init_rule": fingerprint(platform_rc),
        "isolated_netd": fingerprint(isolated), "netd_program_definitions": 50,
        "netd_map_definitions": 35, "allocated_sections_and_relocations_equal": True,
        "netd_contract": compiled, "reference_report": "reports/bpf-netd-contract.json",
        "reference_api37_scenarios": reference["api37_scenarios"],
        "apex_init_selection": {
            "sdk": 37, "codename": "REL", "selected_rule": "netbpfload.35rc",
            "inferred_from_source": fingerprint(ROOT / "work/android/system/core/init/util.cpp"),
            "selection_basis": "FilterVersionedConfigs selects the largest suffix SDK <= active SDK.",
            "reboot_on_failure": "reboot,bpfloader-failed", "runtime_tested": False,
        },
        "phone_operations": 0, "flash_ready": False,
        "limitations": [
            "Code and metadata equivalence is not a verifier or loader execution test.",
            "Other BPF objects are inventoried; their full dependency and userspace contract is not audited.",
            "Reference missing-feature lists compare to the original Huawei baseline, before the three backports.",
            "Kernel version checks and init failure behavior remain unchanged.",
        ],
    }
    target = ROOT / f"reports/bpf-built-image-{args.variant}.json"
    target.write_text(json.dumps(report, indent=2) + "\n")
    print(report["status"])
    print("BPF object inventory:", {k: {x: v[x] for x in ["program_definitions", "map_definitions"]}
                                    for k, v in inventory.items() if k.endswith(".o")})


if __name__ == "__main__":
    main()
