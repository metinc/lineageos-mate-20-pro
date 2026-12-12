#!/usr/bin/env python3
"""Exercise the actual LYA private NV backend with fault-injected VFS operations."""
import argparse
import json
from pathlib import Path
import subprocess

from build_ack_modem_rnic_check import ROOT, sha
from test_ack_appvcom_startup import function


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    if not out.is_relative_to(ROOT / "work"):
        parser.error("test outputs must remain in work/")
    rows = json.loads((args.build / "commands.json").read_text())
    row = next(item for item in rows if item["source"].endswith("/sec_nvim/nv_emmc.c"))
    src = args.build / "source" / row["source"]
    if row["exit_code"] or sha(src) != row["patched_sha256"]:
        raise SystemExit("Requires a verified ARM64 compile of the private NV provider")
    text = src.read_text(encoding="latin1")
    begin = text.index("static const struct {")
    end = text.index("/*\n *get file info", begin)
    start_io = text.index("int nv_private_storage_io(")
    out.mkdir(parents=True, exist_ok=False)
    (out / "nv-private.inc").write_text(text[begin:end] + text[start_io:])
    adapter_row = next(item for item in rows if item["source"].endswith("/adp/adp_blk_mmc.c"))
    adapter = args.build / "source" / adapter_row["source"]
    if adapter_row["exit_code"] or sha(adapter) != adapter_row["patched_sha256"]:
        raise SystemExit("Requires a verified ARM64 compile of the legacy MMC adapter")
    adapter_text = adapter.read_text(encoding="latin1")
    (out / "nv-block-adapter.inc").write_text(
        "\n".join(function(adapter_text, f"int bsp_blk_{op}(")
                  for op in ("size", "read", "write", "erase"))
    )
    dcxo_row = next(item for item in rows if item["source"].endswith("/ocp/pmic_dcxo.c"))
    dcxo = args.build / "source" / dcxo_row["source"]
    if dcxo_row["exit_code"] or sha(dcxo) != dcxo_row["patched_sha256"]:
        raise SystemExit("Requires a verified ARM64 compile of the modem DCXO comparison")
    dcxo_text = dcxo.read_text(encoding="latin1")
    (out / "nv-dcxo-compare.inc").write_text(
        "\n".join(line for line in dcxo_text.splitlines() if line.startswith("#define NV_ITEM_DCXO_"))
        + "\n" + function(dcxo_text, "int pmic_dcxo_init(")
    )
    efuse_fragments = []
    for suffix, names in (
        ("/efuse/efuse_balong_ioctl.c", ("int mdrv_efuse_get_chipid(", "int mdrv_efuse_get_dieid(")),
        ("/efuse/efuse_balong_agent.c", ("static int bsp_efuse_data_receive(",)),
    ):
        efuse_row = next(item for item in rows if item["source"].endswith(suffix))
        efuse = args.build / "source" / efuse_row["source"]
        if efuse_row["exit_code"] or sha(efuse) != efuse_row["patched_sha256"]:
            raise SystemExit(f"Requires a verified ARM64 compile of {efuse.name}")
        efuse_text = efuse.read_text(encoding="latin1")
        efuse_fragments.extend(function(efuse_text, name) for name in names)
    (out / "nv-efuse.inc").write_text("\n".join(efuse_fragments))
    image_row = next(item for item in rows if item["source"].endswith("/sec_nvim/nv_partition_img.c"))
    image = args.build / "source" / image_row["source"]
    if image_row["exit_code"] or sha(image) != image_row["patched_sha256"]:
        raise SystemExit("Requires a verified ARM64 compile of the NV image provider")
    recovery = function(image.read_text(encoding="latin1"), "u32 nv_img_check_rdwr(")
    (out / "nv-image-recovery.inc").write_text(recovery)
    backup_row = next(item for item in rows if item["source"].endswith("/sec_nvim/nv_partition_bakup.c"))
    backup = args.build / "source" / backup_row["source"]
    if backup_row["exit_code"] or sha(backup) != backup_row["patched_sha256"]:
        raise SystemExit("Requires a verified ARM64 compile of the NV backup provider")
    backup_text = backup.read_text(encoding="latin1")
    (out / "nv-backup.inc").write_text(
        function(backup_text, "static u32 nv_bak_finish_write(")
        + function(backup_text, "u32 nv_bak_flush(")
    )
    fixture = ROOT / "scripts/tests/ack_modem_private_nv_test.c"
    executable = out / "test"
    subprocess.run([row["argv"][0], "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    "-Wno-sign-compare", "-Wno-unused-parameter", "-fsanitize=undefined", "-I", str(out),
                    str(fixture), "-o", str(executable)], check=True, timeout=60)
    result = subprocess.run([str(executable)], check=True, capture_output=True,
                            text=True, timeout=30)
    print(json.dumps({"result": result.stdout.strip(), "source_sha256": sha(src),
                      "recovery_source_sha256": sha(image),
                      "backup_source_sha256": sha(backup),
                      "test_fixture_sha256": sha(fixture)}, indent=2))


if __name__ == "__main__":
    main()
