#!/usr/bin/env python3
"""Stage the pinned Huawei Secure-C v2 sources for an ACK object build."""
import hashlib
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "work/reference/huawei-lya-harmony4/securec-reference/Code_Opensource/kernel/lib/libc_sec/securec_v2"
TARGET = ROOT / "work/wifi-securec-port"
MANIFEST = ROOT / "reports/huawei-harmony4-securec-reference.json"
ARCHIVE_SHA = "3101918165557079aff31d3839b32f398cca5e1a7d481cc41cca4c7d741d9286"
OBJECTS = ("memcpy_s memmove_s memset_s strcat_s strcpy_s strncat_s strncpy_s "
           "snprintf_s sprintf_s sscanf_s vsnprintf_s vsprintf_s vsscanf_s "
           "securecutil secureprintoutput_a secureinput_a").split()


def main():
    if TARGET.exists():
        raise SystemExit(f"Refusing to overwrite {TARGET}")
    manifest = json.loads(MANIFEST.read_text())
    if manifest["archive_sha256"] != ARCHIVE_SHA:
        raise SystemExit("Unexpected source archive hash")
    actual = {str(p.relative_to(SOURCE)): hashlib.sha256(p.read_bytes()).hexdigest()
              for sub in ("include", "src") for p in (SOURCE / sub).rglob("*") if p.is_file()}
    if actual != manifest["files"]:
        raise SystemExit("Secure-C source manifest mismatch")
    TARGET.mkdir(parents=True)
    for directory in ("include", "src"):
        shutil.copytree(SOURCE / directory, TARGET / directory)
    header = TARGET / "include/securec.h"
    data = header.read_bytes()
    old = b"#include <stdarg.h>"
    if data.count(old) != 1:
        raise ValueError("Unexpected Secure-C stdarg include")
    header.write_bytes(data.replace(old, b"#include <linux/stdarg.h>"))
    util = TARGET / "src/securecutil.h"
    data = util.read_bytes()
    old = b"#if SECUREC_MEMSET_INDIRECT_USE\n"
    new = (b"#if SECUREC_IN_KERNEL\n"
           b"#include <linux/compiler.h>\n"
           b"#define SECUREC_MEMSET_WARP_OPT(dest, value, count) do { \\\n"
           b"    (void)SECUREC_MEMSET_FUNC_OPT((dest), (value), (count)); \\\n"
           b"    barrier_data(dest); \\\n"
           b"} SECUREC_WHILE_ZERO\n"
           b"#elif SECUREC_MEMSET_INDIRECT_USE\n")
    if data.count(old) != 1:
        raise ValueError("Unexpected Secure-C memset dispatch")
    util.write_bytes(data.replace(old, new))
    inline = TARGET / "src/input.inl"
    data = inline.read_bytes()
    old = b"                /* fall-through */ /* FALLTHRU */\n"
    if data.count(old) != 3:
        raise ValueError("Unexpected Secure-C fallthrough sites")
    inline.write_bytes(data.replace(old, b"                fallthrough;\n"))
    objects = " ".join("src/" + name + ".o" for name in OBJECTS)
    (TARGET / "Makefile").write_text(f"obj-m += lya_securec.o\nlya_securec-y := {objects}\nccflags-y += -I$(src)/include\n")
    print(f"Staged Secure-C in {TARGET}")


if __name__ == "__main__":
    main()
