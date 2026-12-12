#!/usr/bin/env python3
"""Build the fixed, child-only Android17 bootstrap probe; never execute it here."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT/'work/kernel-ack-6.18'
SOURCE = ROOT/'device/huawei/lya/ack/runtime/android-bootstrap.c'
COMPILER = BASE/'prebuilts/clang/host/linux-x86/clang-r584948c/bin/clang'
UAPI = BASE/'android-boot/primitives/uapi/include'
OUT = BASE/'android-bootstrap-helper'

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    OUT.mkdir(exist_ok=True)
    binary = OUT/'android-bootstrap'
    command = [str(COMPILER), '--target=aarch64-linux-gnu', '-O2', '-Wall', '-Wextra',
               '-Werror', '-ffreestanding', '-fno-builtin', '-fno-stack-protector',
               '-nostdlib', '-static', '-fuse-ld=lld',
               '-Wl,--build-id=none,-e,_start,-z,noexecstack,-z,max-page-size=4096',
               '-I'+str(UAPI), str(SOURCE), '-o', str(binary)]
    subprocess.run(command, check=True)
    binary.chmod(0o644)
    with binary.open('rb') as stream:
        elf = ELFFile(stream)
        assert elf['e_machine'] == 'EM_AARCH64'
        assert not any(s['p_type'] == 'PT_INTERP' for s in elf.iter_segments())
        stacks = [s for s in elf.iter_segments() if s['p_type']=='PT_GNU_STACK']
        assert len(stacks)==1 and not stacks[0]['p_flags'] & 1
    dest = ROOT/'artifacts'/('android-bootstrap-'+sha(binary)[:12])
    dest.mkdir(exist_ok=True)
    for src, name in [(binary, 'android-bootstrap'), (SOURCE, 'android-bootstrap.c')]:
        target = dest/name
        if target.exists():
            assert sha(target) == sha(src)
        else:
            shutil.copyfile(src, target)
    report = {'status':'built_fixed_child_only_bootstrap_probe', 'command':command,
              'artifact':str((dest/'android-bootstrap').relative_to(ROOT)),
              'binary_sha256':sha(binary), 'source_sha256':sha(SOURCE),
              'compiler_sha256':sha(COMPILER), 'builder_sha256':sha(Path(__file__)),
              'uapi_sha256':{str(p.relative_to(UAPI)):sha(p) for p in sorted(UAPI.rglob('*')) if p.is_file()},
              'limits':['Only fixed help/list/true/init-argument modes; never SELinux setup.',
                        'Child-only private mount namespace; image remounted read-only and executable.',
                        'Build checks do not prove device execution; see the separate device report.']}
    (dest/'builder.json').write_text(json.dumps(report,indent=2)+'\n')
    (ROOT/'reports/kernel-ack-android-bootstrap-helper.json').write_text(json.dumps(report,indent=2)+'\n')
    print('ACK_ANDROID_BOOTSTRAP_HELPER',report['artifact'],report['binary_sha256'])


if __name__ == '__main__':
    main()
