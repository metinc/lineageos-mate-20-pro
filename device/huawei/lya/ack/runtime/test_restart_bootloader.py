#!/usr/bin/env python3
"""Build and statically verify the fixed RESTART2 helper. NEVER execute its ELF."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def macro(path, name):
    match = re.search(r"^#define\s+" + re.escape(name) + r"\s+(0x[0-9a-fA-F]+|[0-9]+)\b",
                      path.read_text(), re.M)
    if not match:
        raise ValueError("missing literal UAPI macro " + name)
    return int(match.group(1), 0)


class ELF:
    def __init__(self, path):
        self.data = path.read_bytes()
        assert self.data[:7] == b"\x7fELF\x02\x01\x01"
        h = struct.unpack_from("<HHIQQQIHHHHHH", self.data, 16)
        assert h[0] == 2 and h[1] == 183  # ET_EXEC, EM_AARCH64
        self.entry, phoff, shoff = h[3:6]
        self.ph = [struct.unpack_from("<IIQQQQQQ", self.data, phoff+i*h[8])
                   for i in range(h[9])]
        self.sh = [struct.unpack_from("<IIQQQQIIQQ", self.data, shoff+i*h[10])
                   for i in range(h[11])]
        assert not any(p[0] in (2, 3) for p in self.ph)  # no dynamic/interpreter
        assert not any(p[0] == 1 and p[1] & 2 for p in self.ph)  # no writable LOAD
        assert any(p[0] == 0x6474e551 and p[1] == 6 for p in self.ph)
        assert not any(s[1] in (4, 9) and s[5] for s in self.sh)  # no relocations
        self.symbols = {}
        for sec in self.sh:
            if sec[1] != 2:
                continue
            strings = self.sh[sec[6]]
            table = self.data[strings[4]:strings[4]+strings[5]]
            for off in range(sec[4], sec[4]+sec[5], sec[9]):
                name, info, other, ndx, value, size = struct.unpack_from("<IBBHQQ", self.data, off)
                if name:
                    assert ndx != 0, "undefined external symbol"
                    text = table[name:].split(b"\0", 1)[0].decode()
                    self.symbols[text] = (value, size)

    def read(self, address, size):
        for p in self.ph:
            if p[0] == 1 and p[3] <= address and address+size <= p[3]+p[5]:
                off = p[2] + address-p[3]
                return self.data[off:off+size]
        raise AssertionError("address outside initialized LOAD")

    def word(self, address):
        return struct.unpack("<I", self.read(address, 4))[0]


def movz(reg, value, wide=True):
    assert 0 <= value < 65536
    return (0xd2800000 if wide else 0x52800000) | value << 5 | reg


def mov32(elf, pc, reg, value):
    assert elf.word(pc) == movz(reg, value & 65535, False)
    assert elf.word(pc+4) == 0x72a00000 | (value >> 16) << 5 | reg


def adr(elf, pc, reg):
    word = elf.word(pc)
    assert word & 0x9f00001f == 0x10000000 | reg
    immediate = ((word >> 5) & 0x7ffff) << 2 | ((word >> 29) & 3)
    if immediate & (1 << 20):
        immediate -= 1 << 21
    return pc + immediate


def verify(elf, values, command_name="bootloader"):
    if command_name not in ("bootloader", "recovery"):
        raise ValueError("fixed restart command required")
    prefix = "restart_"+command_name
    start = elf.symbols["_start"][0]
    notice = elf.symbols[prefix+"_notice"][0]
    sync = elf.symbols[prefix+"_sync"][0]
    reboot = elf.symbols[prefix+"_reboot"][0]
    command, length = elf.symbols[prefix+"_command"]
    assert elf.entry == start and length == len(command_name)+1
    assert elf.read(command, length) == command_name.encode()+b"\0"
    assert elf.word(start) == 0xf94003e9  # only load argc from original SP
    assert elf.word(start+4) == 0xf100053f  # cmp x9,1
    branch = elf.word(start+8)
    assert branch & 0xff00001f == 0x54000001  # b.ne to usage
    usage = start+8 + ((branch >> 5) & 0x7ffff)*4
    assert usage > reboot
    for pc in (notice, sync, reboot):
        assert elf.word(pc) == 0xd4000001  # literal SVC0, never executed by test
    assert notice == start+28 and sync == notice+8 and reboot == sync+36
    assert elf.word(notice-16) == movz(0, 1)
    notice_ptr = adr(elf, notice-12, 1)
    notice_msg = f"LYA ACK: sync and request {command_name} via RESTART2\n".encode()
    assert elf.word(notice-8) == movz(2, len(notice_msg))
    assert elf.read(notice_ptr, len(notice_msg)) == notice_msg
    assert elf.word(notice-4) == movz(8, values["__NR_write"])
    assert elf.word(sync-4) == movz(8, values["__NR_sync"])
    mov32(elf, sync+4, 0, values["LINUX_REBOOT_MAGIC1"])
    mov32(elf, sync+12, 1, values["LINUX_REBOOT_MAGIC2"])
    mov32(elf, sync+20, 2, values["LINUX_REBOOT_CMD_RESTART2"])
    assert adr(elf, sync+28, 3) == command
    assert elf.word(reboot-4) == movz(8, values["__NR_reboot"])
    # A returned reboot always prints failure and exits1; extra argc exits64.
    assert elf.word(reboot+4) == movz(0, 2)
    failed_ptr = adr(elf, reboot+8, 1)
    failed = f"LYA ACK: reboot syscall returned; {command_name} restart failed\n".encode()
    assert elf.read(failed_ptr, len(failed)) == failed
    assert elf.word(reboot+12) == movz(2, len(failed))
    assert elf.word(reboot+16) == movz(8, values["__NR_write"])
    assert elf.word(reboot+20) == 0xd4000001
    assert elf.word(reboot+24) == movz(0, 1)
    exit_branch = elf.word(reboot+28)
    assert exit_branch & 0xfc000000 == 0x14000000
    exit_pc = reboot+28 + (exit_branch & 0x03ffffff)*4
    assert elf.word(usage) == movz(0, 2)
    usage_ptr = adr(elf, usage+4, 1)
    usage_msg = f"Usage: restart-{command_name} (no arguments; ACK device only)\n".encode()
    assert elf.read(usage_ptr, len(usage_msg)) == usage_msg
    assert elf.word(usage+8) == movz(2, len(usage_msg))
    assert elf.word(usage+12) == movz(8, values["__NR_write"])
    assert elf.word(usage+16) == 0xd4000001
    assert elf.word(usage+20) == movz(0, 64)
    assert exit_pc == usage+24
    assert elf.word(exit_pc) == movz(8, values["__NR_exit"])
    assert elf.word(exit_pc+4) == 0xd4000001
    assert elf.word(exit_pc+8) == 0xd4200000
    assert start+elf.symbols["_start"][1] == exit_pc+12
    return {"static_entry": hex(start), "argc_rejects_extra_arguments": True,
            "normal_syscalls": ["write(stdout, notice)", "sync()",
                                f"reboot(MAGIC1, MAGIC2, RESTART2, {command_name})"],
            "returned_reboot_exit_status": 1, "usage_exit_status": 64,
            "no_interpreter_dynamic_sections_relocations_or_writable_load": True,
            "nonexecutable_stack": True}


def main():
    root = Path(__file__).resolve().parents[5]
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--kernel", type=Path, default=root/"work/kernel-ack-6.18/common")
    ap.add_argument("--tools", type=Path, default=root/"work/kernel-ack-6.18/prebuilts/clang/host/linux-x86/clang-r584948c/bin")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--command", choices=("bootloader", "recovery"), default="bootloader")
    args = ap.parse_args()
    out = (args.out or (root/"work/kernel-ack-6.18/usb-active/restart-helper" if args.command=="bootloader" else root/"work/kernel-ack-6.18/native-device/restart-recovery-helper")).resolve()
    if not out.is_relative_to(root/"work"):
        raise ValueError("helper artifacts must stay in ignored repository work/")
    out.mkdir(parents=True, exist_ok=True)
    source = Path(__file__).with_name(f"restart-{args.command}.S")
    binary = out/f"restart-{args.command}"
    cmd = [str(args.tools/"clang"), "--target=aarch64-linux-gnu", "-nostdlib", "-static",
           "-fuse-ld=lld", "-Wl,--build-id=none,-e,_start,-z,noexecstack,-z,max-page-size=4096",
           "-I"+str(args.kernel/"arch/arm64/include/uapi"),
           "-I"+str(args.kernel/"include/uapi"), str(source), "-o", str(binary)]
    subprocess.run(cmd, check=True)
    binary.chmod(0o644)  # Deliberately non-executable on the development host.
    reboot_h = args.kernel/"include/uapi/linux/reboot.h"
    unistd_h = args.kernel/"include/uapi/asm-generic/unistd.h"
    values = {name: macro(reboot_h, name) for name in (
        "LINUX_REBOOT_MAGIC1", "LINUX_REBOOT_MAGIC2", "LINUX_REBOOT_CMD_RESTART2")}
    values.update({name: macro(unistd_h, name) for name in (
        "__NR_write", "__NR_sync", "__NR_reboot", "__NR_exit")})
    proof = verify(ELF(binary), values, args.command)
    for tool, flags, filename in (("llvm-readelf", ["-h", "-l", "-r", "-s"], "elf.txt"),
                                  ("llvm-objdump", ["-d"], "disassembly.txt")):
        (out/filename).write_text(subprocess.check_output(
            [str(args.tools/tool), *flags, str(binary)], text=True))
    report = {"status": "passed_build_and_static_verification_only", "executed": False,
              "binary": str(binary.relative_to(root)), "binary_sha256": digest(binary),
              "binary_bytes": binary.stat().st_size, "host_file_mode": "0644",
              "source_sha256": digest(source), "verifier_sha256": digest(Path(__file__)),
              "uapi": {str(p.relative_to(root)): digest(p) for p in (reboot_h, unistd_h)},
              "constants": values, "proof": proof, "build_command": cmd,
              "limits": ["No execution on host, qemu-user, system emulator or device.",
                         f"Successful hardware {args.command} return is unproven.",
                         "Requires CAP_SYS_BOOT and the intended initial namespaces; kernel reboot handler performs reset.",
                         "Not installed in any CPIO/image/DT; caller decides device installation/use."]}
    (out/"report.json").write_text(json.dumps(report, indent=2)+"\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
