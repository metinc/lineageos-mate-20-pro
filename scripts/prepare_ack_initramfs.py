#!/usr/bin/env python3
"""Compile the freestanding diagnostic init and a deterministic newc archive."""
import hashlib
import json
import stat
import struct
import subprocess
from sync_ack_build import ROOT, WORK


def digest(data):
    return hashlib.sha256(data).hexdigest()


def main():
    source = ROOT / 'device/huawei/lya/ack/diag-init.c'
    work = WORK / 'diag-init'
    work.mkdir(exist_ok=True)
    clang = WORK / 'prebuilts/clang/host/linux-x86/clang-r584948c/bin/clang'
    binary = work / 'init'
    subprocess.run([str(clang), '--target=aarch64-linux-gnu', '-fuse-ld=lld',
                    '-Os', '-Wall', '-Wextra', '-Werror', '-ffreestanding', '-fno-builtin',
                    '-fno-stack-protector', '-nostdlib', '-static', '-Wl,-e,_start',
                    '-Wl,--build-id=none', str(source), '-o', str(binary)], check=True)
    elf = binary.read_bytes()
    assert elf[:6] == b'\x7fELF\x02\x01' and struct.unpack_from('<H', elf, 18)[0] == 183
    phoff = struct.unpack_from('<Q', elf, 32)[0]
    phsize, phnum = struct.unpack_from('<HH', elf, 54)
    assert all(struct.unpack_from('<I', elf, phoff + i * phsize)[0] != 3 for i in range(phnum))
    data = bytearray()
    entries = [('dev', stat.S_IFDIR | 0o755, b'', 0, 0),
               ('proc', stat.S_IFDIR | 0o755, b'', 0, 0),
               ('sys', stat.S_IFDIR | 0o755, b'', 0, 0),
               ('dev/console', stat.S_IFCHR | 0o600, b'', 5, 1),
               ('dev/kmsg', stat.S_IFCHR | 0o600, b'', 1, 11),
               ('init', stat.S_IFREG | 0o755, elf, 0, 0),
               ('TRAILER!!!', 0, b'', 0, 0)]
    for ino, (name, mode, content, major, minor) in enumerate(entries, 1):
        encoded = name.encode() + b'\0'
        fields = [ino, mode, 0, 0, 2 if stat.S_ISDIR(mode) else 1,
                  0, len(content), 0, 0, major, minor, len(encoded), 0]
        data += b'070701' + ''.join(f'{v:08x}' for v in fields).encode() + encoded
        data += bytes(-len(data) % 4)
        data += content
        data += bytes(-len(data) % 4)
    data += bytes(-len(data) % 512)
    archive = work / 'lya-initramfs.cpio'
    archive.write_bytes(data)
    series = json.loads((ROOT / 'patches/kernel-ack/series.json').read_text())
    assert digest(data) == series['generated_files']['usr/lya-initramfs.cpio'], 'Generated archive changed'
    # A generated build input, checked separately from the source patch series.
    target = WORK / 'lya-kernel/usr/lya-initramfs.cpio'
    target.write_bytes(data)
    report = {'status': 'compiled_not_hardware_tested', 'source_sha256': digest(source.read_bytes()),
              'elf_sha256': digest(elf), 'cpio_sha256': digest(data), 'cpio_bytes': len(data),
              'compiler': subprocess.check_output([str(clang), '--version'], text=True).splitlines()[0],
              'entries': [e[0] for e in entries], 'dynamic_interpreter': False,
              'device_storage_writes': False, 'automatic_reboot': False}
    (ROOT / 'reports/kernel-ack-diag-init.json').write_text(json.dumps(report, indent=2) + '\n')
    print('DIAG_INIT_BUILT', len(data), 'cpio bytes', digest(data))


if __name__ == '__main__':
    main()
