#!/usr/bin/env python3
"""Compile/run the actual secure-SPMI transfer helper with a mocked SMC service."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--kernel", type=Path, required=True,
                    help="ACK source tree; opcode definitions are read from its spmi.h")
parser.add_argument("--cc", default="cc")
args = parser.parse_args()
here = Path(__file__).resolve().parent
spmi = (args.kernel / "include/linux/spmi.h").read_text()
constants = re.findall(r"^#define\s+(SPMI_(?:CMD_\w+|MAX_SLAVE_ID))\s+(0x[0-9A-Fa-f]+|\d+)\s*$", spmi, re.M)
required = {"SPMI_MAX_SLAVE_ID", "SPMI_CMD_READ", "SPMI_CMD_WRITE",
            "SPMI_CMD_EXT_READ", "SPMI_CMD_EXT_WRITE", "SPMI_CMD_EXT_READL",
            "SPMI_CMD_EXT_WRITEL", "SPMI_CMD_ZERO_WRITE", "SPMI_CMD_RESET"}
assert required <= dict(constants).keys(), "Required ACK SPMI constants missing"
with tempfile.TemporaryDirectory(prefix="lya-spmi-test-") as temporary:
    root = Path(temporary)
    linux = root / "linux"
    linux.mkdir()
    (linux / "types.h").write_text("#pragma once\n#include <stdbool.h>\n#include <stddef.h>\n#include <stdint.h>\n"
                                   "typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32;\n"
                                   "typedef uint64_t u64; typedef int32_t s32;\n")
    (linux / "errno.h").write_text("#include <asm-generic/errno.h>\n")
    (linux / "spmi.h").write_text("#include <linux/types.h>\n" + "".join(
        f"#define {name} {value}\n" for name, value in constants))
    executable = root / "spmi-secure-test"
    command = [args.cc, "-std=c11", "-Wall", "-Wextra", "-Werror", "-pedantic",
               "-fsanitize=address,undefined", "-fno-omit-frame-pointer",
               "-I" + str(root), "-I" + str(here), str(here / "spmi-secure-test.c"),
               "-o", str(executable)]
    subprocess.run(command, check=True)
    # No heap allocations in this fixture. LeakSanitizer cannot run under
    # the workspace tracer; address and undefined-behaviour checks remain on.
    environment = dict(os.environ, ASAN_OPTIONS="detect_leaks=0")
    result = json.loads(subprocess.check_output([str(executable)], text=True,
                                               env=environment))
result.update(implementation_sha256=hashlib.sha256((here / "hisi-spmi-secure-abi.h").read_bytes()).hexdigest(),
              test_sha256=hashlib.sha256((here / "spmi-secure-test.c").read_bytes()).hexdigest(),
              ack_spmi_header_sha256=hashlib.sha256(spmi.encode()).hexdigest(),
              sanitizers=["address", "undefined"],
              scope="Production transfer helper; mocked firmware only. No kernel/device/SMC execution.")
print(json.dumps(result, indent=2))
