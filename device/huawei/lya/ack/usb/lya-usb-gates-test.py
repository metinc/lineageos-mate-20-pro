#!/usr/bin/env python3
"""Run actual gate, dependency-ordering and PLL-decoding logic with mocked IO."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

here = Path(__file__).resolve().parent
with tempfile.TemporaryDirectory(prefix="lya-usb-gates-test-") as temporary:
    root = Path(temporary)
    linux = root / "linux"
    linux.mkdir()
    (linux / "types.h").write_text("#pragma once\n#include <stdbool.h>\n#include <stdint.h>\n"
                                   "typedef uint16_t u16; typedef uint32_t u32; typedef uint64_t u64;\n")
    (linux / "errno.h").write_text("#include <asm-generic/errno.h>\n#define EPROBE_DEFER 517\n")
    (linux / "math64.h").write_text("#include <linux/types.h>\n"
                                    "static inline u64 div64_u64(u64 a, u64 b) { return a / b; }\n")
    executable = root / "test"
    command = ["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-pedantic",
               "-fsanitize=address,undefined", "-fno-omit-frame-pointer",
               "-I" + str(root), "-I" + str(here), str(here / "lya-usb-gates-test.c"),
               "-o", str(executable)]
    subprocess.run(command, check=True)
    env = dict(os.environ, ASAN_OPTIONS="detect_leaks=0")
    result = json.loads(subprocess.check_output([str(executable)], env=env, text=True))
    source = (here / "lya-usb-gates.c").read_text()
    declarations = source[source.index("enum lya_gate_node {"):source.index("static u32 lya_clock_read(")]
    callbacks = source[source.index("static int lya_clock_prepare("):source.index("static const struct clk_ops lya_clock_ops")]
    (root / "adapter.inc").write_text(declarations + callbacks)
    health_command = list(command)
    health_command[health_command.index(str(here / "lya-usb-gates-test.c"))] = str(here / "lya-usb-gates-health-test.c")
    # Kernel permits empty EXPORT_SYMBOL declaration and uses -Wno-pedantic.
    health_command.remove("-pedantic")
    subprocess.run(health_command, check=True)
    health = json.loads(subprocess.check_output([str(executable)], env=env, text=True))
    result["core_cases"] = result["cases"]
    result["core_assertions"] = result["assertions"]
    result["provider_adapter_health"] = health
    result["cases"] += health["cases"]
    result["assertions"] += health["assertions"]
    ufs_command = list(command)
    ufs_command[ufs_command.index(str(here / "lya-usb-gates-test.c"))] = str(here / "lya-ufs-clock-test.c")
    subprocess.run(ufs_command, check=True)
    ufs = json.loads(subprocess.check_output([str(executable)], env=env, text=True))
    result["ufs_clock"] = ufs
    result["cases"] += ufs["cases"]
result["files_sha256"] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in sorted([*here.glob("lya-usb-gates*"), *here.glob("lya-ufs-clock*"),
                                           *here.glob("lya-cfc-clock*")]) if p.is_file()}
result["sanitizers"] = ["address", "undefined"]
result["scope"] = "Actual production gate and dependency transactions and PLL arithmetic; mocked MMIO/CCF calls, no kernel or hardware execution."
print(json.dumps(result, indent=2))
