#!/usr/bin/env python3
"""Compare the installed RFILE request declarations and test the ACK decoder."""
import argparse
import json
from pathlib import Path
import re
import subprocess

from build_ack_modem_rnic_check import ROOT, sha
from test_ack_appvcom_startup import function

BASE = Path("drivers/hisi/modem/drv/rfile")
DECLARATIONS = (
    r"enum _BSP_RFILE_OP_EN\s*\{[^}]+\};",
    r"struct bsp_rfile_(?:\w+_req|common_cnf|read_cnf)\s*\{[^}]+\};",
)


def wire_declarations(path):
    text = path.read_text(encoding="latin1")
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return [" ".join(record.split()) for pattern in DECLARATIONS
            for record in re.findall(pattern, text)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    if not out.is_relative_to(ROOT / "work"):
        parser.error("test outputs must remain in work/")
    rows = json.loads((args.build / "commands.json").read_text())
    name = BASE / "rfile_wire.c"
    row = next(row for row in rows if Path(row["source"]) == name)
    source = args.build / "source" / name
    obj = args.build / "objects" / name.with_suffix(".o")
    if row["exit_code"] or sha(source) != row["patched_sha256"] or sha(obj) != row["object_sha256"]:
        raise SystemExit("Requires the unchanged, successfully compiled RFILE decoder")
    adapter = args.build / "source" / BASE / "adp_rfile.c"
    adapter_row = next(entry for entry in rows if entry["source"] == str(BASE / adapter.name))
    adapter_obj = args.build / "objects" / BASE / "adp_rfile.o"
    if (adapter_row["exit_code"] or sha(adapter) != adapter_row["patched_sha256"] or
            sha(adapter_obj) != adapter_row["object_sha256"]):
        raise SystemExit("Requires the unchanged, successfully compiled RFILE adapter")
    header = args.build / "source" / BASE / "rfile_balong.h"
    installed = ROOT / "work/kernel/source-restored" / BASE / header.name
    declarations = wire_declarations(header)
    if wire_declarations(installed) != declarations or len(declarations) != 20:
        raise SystemExit("Installed RFILE requests differ from the port")
    macros = [line for line in header.read_text(encoding="latin1").splitlines()
              if line.startswith(("#define RFILE_ICC_PACKET_HEAD_LEN ", "#define RFILE_LEN_MAX ",
                                  "#define RFILE_WR_LEN_MAX ",
                                  "#define RFILE_RD_LEN_MAX "))]
    out.mkdir(parents=True, exist_ok=False)
    (out / "rfile-wire-records.inc").write_text("\n".join(declarations + macros) + "\n")
    body = source.read_text().split('#include "rfile_balong.h"\n', 1)[1]
    (out / "rfile-wire-decoder.inc").write_text(body)
    adapter_text = adapter.read_text(encoding="latin1")
    handle = re.search(r"typedef struct\s*\{[^}]+\}\s*RFILE_FILE;", adapter_text)[0]
    helpers = "".join(function(adapter_text, f"int mdrv_file_{op}(")
                      for op in ("read", "write", "write_sync"))
    (out / "rfile-adapter.inc").write_text(handle + "\n" + helpers)
    fixture = ROOT / "scripts/tests/ack_modem_rfile_wire_test.c"
    binary = out / "test"
    subprocess.run([row["argv"][0], "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    "-fsanitize=undefined", "-I", str(out), str(fixture),
                    "-o", str(binary)], check=True, timeout=60)
    result = subprocess.run([str(binary)], check=True, text=True, capture_output=True, timeout=30)
    print(json.dumps({
        "result": result.stdout.strip(),
        "matching_declarations": len(declarations),
        "installed_emui_header_sha256": sha(installed),
        "candidate_header_sha256": sha(header),
        "candidate_decoder_sha256": sha(source),
        "arm64_decoder_sha256": sha(obj),
        "arm64_adapter_sha256": sha(adapter_obj),
        "candidate_adapter_sha256": sha(adapter),
        "fixture_sha256": sha(fixture),
    }, indent=2))


if __name__ == "__main__":
    main()
