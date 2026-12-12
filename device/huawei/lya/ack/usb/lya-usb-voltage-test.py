#!/usr/bin/env python3
"""Exercise production voltage/mailbox logic and lock geometry with hostile IO."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

here = Path(__file__).resolve().parent
with tempfile.TemporaryDirectory(prefix="lya-usb-voltage-test-") as temporary:
    root = Path(temporary)
    linux = root / "linux"
    linux.mkdir()
    (linux / "types.h").write_text("#pragma once\n#include <stdbool.h>\n#include <stdint.h>\n"
                                   "typedef uint32_t u32;\n")
    (linux / "errno.h").write_text("#include <asm-generic/errno.h>\n")
    executable = root / "test"
    subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-pedantic",
                    "-fsanitize=address,undefined", "-fno-omit-frame-pointer",
                    "-I" + str(root), "-I" + str(here), str(here / "lya-usb-voltage-test.c"),
                    "-o", str(executable)], check=True)
    # Workspace tracing prevents LeakSanitizer. Fixture allocates no heap memory.
    env = dict(os.environ, ASAN_OPTIONS="detect_leaks=0")
    result = json.loads(subprocess.check_output([str(executable)], env=env, text=True))
result["files_sha256"] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in sorted(here.glob("lya-usb-voltage*")) if p.is_file()}
result["sanitizers"] = ["address", "undefined"]
result["scope"] = "Production inline voltage/IPC transaction code and lock geometry; mocked IO, no kernel or hardware execution."
print(json.dumps(result, indent=2))
