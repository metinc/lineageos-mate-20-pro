#!/usr/bin/env python3
"""Compare original/patched shared record layouts with the unified ARM64 compiler."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tarfile

from build_ack_modem_rnic_check import ARCHIVE_SHA, MODEM, ROOT, sha


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--report", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--network-manager", action="store_true", help="check network-manager shared messages instead")
    mode.add_argument("--rnic-manager", action="store_true", help="check RNIC shared records, excluding three private context types")
    mode.add_argument("--ads", action="store_true", help="check active ADS shared message and diagnostic records")
    args = parser.parse_args()
    build = args.build.resolve()
    out = args.output.resolve()
    if not out.is_relative_to(ROOT / "work"):
        parser.error("layout outputs must remain in work/")
    archive = ROOT / "work/reference/huawei-lya-harmony4/source-archive.download"
    if sha(archive) != ARCHIVE_SHA:
        raise SystemExit("Reference archive mismatch")
    commands = json.loads((build / "commands.json").read_text())
    row = next(row for row in commands if row["source"].endswith(
        "/AdsCtx.c" if args.ads else "/RnicMain.c" if args.rnic_manager else
        "/NetMgrCtrlVcom.c" if args.network_manager else "/AppVcomDev.c"))
    if row["exit_code"] or sha(build / "source" / row["source"]) != row["patched_sha256"]:
        raise SystemExit("Requires an unchanged successful control-device build")
    out.mkdir(parents=True, exist_ok=False)
    original = out / "original"
    prefix = "Code_Opensource/kernel/"
    with tarfile.open(archive) as tar:
        for member in tar:
            if not member.isfile() or not member.name.startswith(prefix + str(MODEM) + "/"):
                continue
            path = Path(member.name[len(prefix):])
            if ".." in path.parts or path.is_absolute():
                raise SystemExit("Invalid archive member")
            target = original / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(tar.extractfile(member).read())
    names = []
    headers = (MODEM / "include/taf/acore/NetMgrCtrlInterface.h",) if args.network_manager else (
        MODEM / "include/taf/common/TafTypeDef.h", MODEM / "tafnew/common/inc/AtMntn.h")
    if args.rnic_manager:
        headers = tuple(MODEM / "tafnew/acore/rnic/manager/inc" / name for name in
                        ("RnicCtx.h", "RnicIntraMsg.h", "RnicTimerMgmt.h", "RnicMntn.h"))
    if args.ads:
        headers = tuple(MODEM / "tafnew/acore/ads/inc" / name for name in
                        ("AdsIntraMsg.h", "AdsMntn.h", "AdsFilter.h")) + tuple(
            next((original / MODEM).rglob(name)).relative_to(original) for name in
            ("AdsInterface.h", "CdsAdsInterface.h", "AdsNdInterface.h"))
    for relative in headers:
        names += re.findall(r"}\s*([a-zA-Z_]\w*)\s*;", (original / relative).read_text(encoding="latin1"))
    if args.network_manager:
        names = [name for name in names if re.fullmatch(r"NM_\w+_STRU", name)]
    if args.rnic_manager:
        names = [name for name in names if name.endswith("_STRU") and name not in
                 ("RNIC_PS_IFACE_INFO_STRU", "RNIC_IFACE_CTX_STRU", "RNIC_CTX_STRU",
                  "RNIC_SPE_CFG_STRU")]
    if args.ads:
        names = [name for name in names if name.endswith("_STRU") and name not in
                 ("ADS_FILTER_NODE_STRU", "ADS_FILTER_CTX_STRU")]
    if not names or len(set(names)) != len(names) or (not args.network_manager and not args.rnic_manager and not args.ads and len(names) != 17):
        raise SystemExit("Unexpected shared record selection")
    probe = out / "shared-layout.c"
    includes = '''#include "NetMgrCtrlVcom.h"
#include "NetMgrCtrlInterface.h"
''' if args.network_manager else '''#include "PsTypeDef.h"
#include "vos.h"
#include "PsCommonDef.h"
#include "AppVcomDev.h"
#include "TafTypeDef.h"
#include "AtTypeDef.h"
#include "AtMntn.h"
#pragma pack()
'''
    if args.rnic_manager:
        includes = ''.join(f'#include "{path.name}"\n' for path in headers) + '#pragma pack()\n'
    if args.ads:
        includes = '#include "AdsCtx.h"\n' + ''.join(f'#include "{path.name}"\n' for path in headers) + '#pragma pack()\n'
    shim = out / "shim"
    shim.mkdir()
    (shim / "string.h").write_text("#include <linux/string.h>\n")
    (shim / "stdarg.h").write_text("#include <linux/stdarg.h>\n")
    excluded = []
    if args.ads:
        # Select only types active in this captured product. Retain the complete
        # inactive-name inventory instead of silently claiming optional coverage.
        probe.write_text(includes)
        active_sets = []
        for label, base in (("original", original), ("patched", build / "source")):
            cmd = [part.replace(str(build / "source"), str(base)) for part in row["argv"][:-4]]
            if label == "original":
                cmd += ["-Wno-error=pragma-pack", "-I" + str(shim)]
            cmd += ["-E", "-P", str(probe)]
            result = subprocess.run(cmd, cwd=ROOT / "work/lya-wifi-private-build", capture_output=True, text=True, timeout=60)
            (out / f"{label}.preprocessed.c").write_text(result.stdout)
            (out / f"{label}.preprocess.stderr").write_text(result.stderr)
            if result.returncode:
                raise RuntimeError(result.stderr)
            active_sets.append({name for name in names if re.search(r"}\s*" + name + r"\s*;", result.stdout)})
        if active_sets[0] != active_sets[1]:
            raise SystemExit("Active shared typedef selection changed")
        excluded = [name for name in names if name not in active_sets[0]]
        names = [name for name in names if name in active_sets[0]]
        if not names:
            raise SystemExit("No active shared ADS records")
    probe.write_text(includes + "".join(f"const unsigned int size_{name} = sizeof({name});\n" for name in names))

    def dump(label):
        cmd = list(row["argv"][:-4])
        if label == "original":
            cmd = [part.replace(str(build / "source"), str(original)) for part in cmd]
            # Observe the legacy layout without suppressing diagnostics in the
            # actual port. Bare standard includes get narrow kernel aliases.
            cmd += ["-I" + str(shim), "-Wno-error=pragma-pack"]
        cmd += ["-Xclang", "-fdump-record-layouts", "-c", "-o", str(out / f"{label}.o"), str(probe)]
        result = subprocess.run(cmd, cwd=ROOT / "work/lya-wifi-private-build",
                                capture_output=True, text=True, timeout=60)
        (out / f"{label}.stdout").write_text(result.stdout)
        (out / f"{label}.stderr").write_text(result.stderr)
        if result.returncode:
            raise RuntimeError(result.stderr)
        # Clang identifies anonymous unions by source location. Keep file/line
        # identity but normalize the different staging roots before comparing.
        normalized = result.stdout.replace(str(original), "<source>").replace(
            str(build / "source"), "<source>")
        blocks = normalized.split("*** Dumping AST Record Layout\n")
        return {name: next(block.strip() for block in blocks
                           if re.match(r"\s*0 \| " + name + r"\n", block)) for name in names}

    with ThreadPoolExecutor(max_workers=24) as pool:
        before, after = list(pool.map(dump, ("original", "patched")))
    records = []
    for name in names:
        if before[name] != after[name]:
            raise SystemExit(f"Shared field layout changed: {name}")
        size, alignment = re.search(r"\[sizeof=(\d+), align=(\d+)\]", after[name]).groups()
        records.append({"name": name, "bytes": int(size), "alignment": int(alignment),
                        "complete_field_layout_sha256": hashlib.sha256(after[name].encode()).hexdigest()})
    args.report.write_text(json.dumps({
        "status": "shared_record_layouts_match", "archive_sha256": ARCHIVE_SHA,
        "script_sha256": sha(Path(__file__)),
        "source_build": str(build.relative_to(ROOT)), "input_commands_sha256": sha(build / "commands.json"),
        "patched_source_sha256": row["patched_sha256"], "records": records,
        "selected_headers": [str(path) for path in headers], "inactive_record_names": excluded,
        "header_sha256": {str(path): {"original": sha(original / path),
                                      "patched": sha(build / "source" / path)} for path in headers},
        "private_record_exclusions": (["ADS_FILTER_NODE_STRU", "ADS_FILTER_CTX_STRU"] if args.ads else
                                      ["RNIC_PS_IFACE_INFO_STRU", "RNIC_IFACE_CTX_STRU", "RNIC_CTX_STRU"] if args.rnic_manager else []),
        "scope": f"All {len(names)} named records in the selected shared headers; full field/type/offset/size/alignment dumps match.",
        "limitations": (["RNIC SPE configuration is excluded: CONFIG_BALONG_SPE is not enabled."] if args.rnic_manager else []) +
                        ["Compile-time layout evidence only; no firmware communication or cellular acceptance.",
                        "Private kernel structures intentionally changed; native alignment has separate compiler assertions.",
                        "The original source alone downgrades pragma-pack errors and aliases bare string/stdarg headers to kernel headers."],
        "normalization": "Only staging-root paths in anonymous record source locations are normalized; field types, offsets, sizes and alignments remain exact.",
    }, indent=2) + "\n")
    print(f"Matched all fields, sizes and alignments of {len(records)} shared records")


if __name__ == "__main__":
    main()
