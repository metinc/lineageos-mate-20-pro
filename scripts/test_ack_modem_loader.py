#!/usr/bin/env python3
"""Check actual modem loader orchestration, short reads and ARM64 firmware tables."""
import argparse
import itertools
import json
from pathlib import Path
import struct
import subprocess

from elftools.elf.elffile import ELFFile

from build_ack_modem_rnic_check import ROOT, sha
from test_ack_appvcom_startup import function


def vendor_table(path):
    with path.open("rb") as stream:
        elf = ELFFile(stream)
        symbols = elf.get_section_by_name(".symtab")
        symbol, = symbols.get_symbol_by_name("modem_images_vendor")
        data = elf.get_section(symbol["st_shndx"]).data()
        data = data[symbol["st_value"]:symbol["st_value"] + symbol["st_size"]]
        assert len(data) % 32 == 0
        rows = [struct.unpack_from("<III", data, i) for i in range(0, len(data), 32)]
        assert len({r[0] for r in rows}) == len(rows)
    return {r[0]: r[1:] for r in rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args()
    build, out = args.build.resolve(), args.output.resolve()
    if not out.is_relative_to(ROOT / "work"):
        parser.error("test outputs must remain in work/")
    commands = json.loads((build / "commands.json").read_text())
    row = next(r for r in commands if r["source"].endswith("/loadm/load_image.c"))
    source = build / "source" / row["source"]
    obj = build / "objects" / Path(row["source"]).with_suffix(".o")
    if row["exit_code"] or sha(source) != row["patched_sha256"] or sha(obj) != row["object_sha256"]:
        raise SystemExit("Requires unchanged, successfully compiled secure loader")
    teek_calls = {
        "TEEK_InitializeContext", "TEEK_FinalizeContext", "TEEK_OpenSession",
        "TEEK_CloseSession", "TEEK_InvokeCommand",
    }
    with obj.open("rb") as stream:
        imports = {symbol.name for symbol in ELFFile(stream).get_section_by_name(".symtab").iter_symbols()
                   if symbol["st_shndx"] == "SHN_UNDEF"}
    if not teek_calls.issubset(imports):
        raise SystemExit("Missing real TEEK calls: " + ", ".join(sorted(teek_calls - imports)))
    if imports.intersection({"bsp_access", "bsp_stat"}):
        raise SystemExit("The loader still imports legacy file-service wrappers")
    out.mkdir(parents=True, exist_ok=False)
    text = source.read_text(encoding="latin1")
    sequence = out / "loader-sequence.inc"
    sequence.write_bytes(function(text, "int bsp_load_modem_images(").encode("latin1"))
    image = out / "loader-image.inc"
    image.write_bytes("".join(function(text, declaration) for declaration in (
        "static int get_image(", "static int image_load_position(",
        "static int load_data_to_secos(", "s32 load_image(",
    )).encode("latin1"))
    files = out / "loader-files.inc"
    files.write_text("".join(function(text, declaration) for declaration in (
        "static struct file *open_image_file(", "static int get_file_size(",
        "static bool image_requires_vrl(", "static int get_file_name(", "static int read_file(",
    )))
    compiler = ROOT / "work/kernel-ack-6.18/prebuilts/clang/host/linux-x86/clang-r584948c/bin/clang"
    tests = [ROOT / f"scripts/tests/ack_modem_loader_{name}_test.c" for name in ("sequence", "image", "files")]
    results = []

    def run(test, suffix, flags, cases):
        binary = out / suffix
        cmd = [str(compiler), "-std=gnu11", "-O1", "-g", "-Wall", "-Wextra", "-Werror",
               "-fsanitize=address,undefined", "-I", str(out), *flags, str(test), "-o", str(binary)]
        subprocess.run(cmd, check=True)
        for case in cases:
            result = subprocess.run([str(binary), case], capture_output=True, text=True, timeout=10)
            (out / f"{suffix}-{case}.log").write_text(result.stdout + result.stderr)
            if result.returncode:
                raise SystemExit(result.stdout + result.stderr)
            results.append({"variant": suffix, "case": case, "result": result.stdout.strip()})

    for cold, dt, cert in itertools.product((0, 1), repeat=3):
        flags = ["-DCONFIG_TZDRIVER", "-DCONFIG_LOAD_SEC_IMAGE",
                 f"-DTEST_COLD={cold}", f"-DTEST_DT={dt}", f"-DTEST_CERT={cert}"]
        flags += ["-D" + name for enabled, name in ((cold, "CONFIG_COLD_PATCH"),
                  (dt, "CONFIG_MODEM_DTB_LOAD_IN_KERNEL"), (cert, "BALONG_MODEM_CERT")) if enabled]
        cases = ["success", "tee", "reset", "nv", "dsp", "modem"]
        if cold:
            cases.extend(("metadata-read", "metadata-write", "modem-and-metadata-write"))
        if dt:
            cases.append("dt")
        if cert:
            cases.append("cert")
        run(tests[0], f"sequence-{cold}{dt}{cert}", flags, cases)
    run(tests[1], "image", [], ["success", "unsigned", "vrl-zero", "vrl-short", "vrl-error",
        "vrl-transfer", "data-zero", "data-short", "data-error", "data-transfer", "verify",
        "empty", "stat-error", "oversize", "override", "segments", "no-buffer", "cas"])
    run(tests[1], "cold-placement", ["-DCONFIG_COLD_PATCH", "-DCONFIG_COMPRESS_CCORE_IMAGE"],
        ["cold-placement", "cold-exact-fit", "cold-overflow", "cold-transfer"])
    run(tests[2], "files", ["-DCONFIG_COLD_PATCH"], ["read-only-and-signed"])

    stock = ROOT / "work/kernel-boot-test/stock-modules/balong_modem.ko"
    expected, actual = vendor_table(stock), vendor_table(obj)
    # Newer CAS is 0xff, while the installed API assigned 5 to CAS. Compare
    # only IDs used by this modem/NV loader, rather than claim full enum parity.
    required = (0, 1, 6, 7, 8, 9, 10, 11, 12, 13)
    for key in required:
        assert actual[key] == expected[key], (key, actual[key], expected[key])
    assert actual[1] == (0x29b00000, 0x800000)

    # Compile the complete production source with each required secure mode
    # removed. Product config normally defines LOAD_SEC_IMAGE, so shadow only
    # that header for its negative case; never alter the staged production tree.
    guards = []
    for macro in ("CONFIG_TZDRIVER", "CONFIG_KERNEL_CLIENT", "CONFIG_HISI_SECBOOT_IMG", "CONFIG_LOAD_SEC_IMAGE"):
        cmd = list(row["argv"])
        cmd[cmd.index("-o") + 1] = str(out / f"guard-{macro}.o")
        if macro == "CONFIG_LOAD_SEC_IMAGE":
            header = build / "source/drivers/hisi/modem/config/product/kirin980/config/product_config.h"
            shadow = out / "shadow"
            shadow.mkdir()
            (shadow / "product_config.h").write_text(f'#include "{header}"\n#undef {macro}\n')
            cmd[1:1] = ["-I" + str(shadow)]
        else:
            cmd.append("-U" + macro)
        check = subprocess.run(cmd, cwd=ROOT / "work/lya-wifi-private-build",
                               capture_output=True, text=True, timeout=60)
        (out / f"guard-{macro}.log").write_text(check.stdout + check.stderr)
        assert check.returncode and "LYA modem loading requires TrustedCore" in check.stderr
        guards.append(macro)
    report = {
        "status": "secure_loader_sequence_read_and_table_checks_passed",
        "patched_source_sha256": sha(source), "object_sha256": sha(obj),
        "external_teek_calls": sorted(teek_calls),
        "commands_sha256": sha(build / "commands.json"),
        "tests": {str(p.relative_to(ROOT)): sha(p) for p in tests},
        "extracted_sha256": {p.name: sha(p) for p in (sequence, image, files)},
        "compiler_sha256": sha(compiler), "results": results,
        "required_secure_modes_rejected_when_missing": guards,
        "stock_module_sha256": sha(stock), "compared_firmware_image_ids": list(required),
        "firmware_regions_match_stock": True, "dsp_address": "0x29b00000", "dsp_region_size": "0x800000",
        "limitations": ["Host firmware/TEE/file stand-ins; no actual authentication, modem startup or boot on ACK.",
                        "Object-only table comparison covers required image IDs, not the entire newer secure-image ABI.",
                        "DTB short-read changes are compiled; live DTB parsing remains unverified.",
                        "TrustedCore and private NV/NVE storage still require a full kernel link and a device trial."]}
    args.report.write_text(json.dumps(report, indent=2) + "\n")
    print(f"{report['status']}: {len(results)} cases")


if __name__ == "__main__":
    main()
