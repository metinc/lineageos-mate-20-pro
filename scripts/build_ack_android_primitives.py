#!/usr/bin/env python3
"""Build/static-check the Android kernel API probe; never execute it on the host/device."""
import hashlib
import json
from pathlib import Path
import subprocess

from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'work/kernel-ack-6.18'
OUT = BASE / 'android-boot/primitives'


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    source = ROOT / 'device/huawei/lya/ack/runtime/android-primitives.c'
    pin = json.loads((ROOT / 'config/kernel-ack.json').read_text())['commit']
    assert subprocess.check_output(['git', '-C', str(BASE / 'common'), 'rev-parse', 'HEAD'], text=True).strip() == pin
    assert not subprocess.check_output(['git', '-C', str(BASE / 'common'), 'status', '--porcelain'])
    OUT.mkdir(parents=True, exist_ok=True)
    make = ['make', '-C', str(BASE / 'common'), 'O=' + str(OUT / 'uapi-out'),
            'ARCH=arm64', 'INSTALL_HDR_PATH=' + str(OUT / 'uapi'), 'headers_install']
    with (OUT / 'headers-install.log').open('w') as log:
        subprocess.run(make, check=True, stdout=log, stderr=subprocess.STDOUT)
    compiler = BASE / 'prebuilts/clang/host/linux-x86/clang-r584948c/bin/clang'
    binary = OUT / 'android-primitives'
    command = [str(compiler), '--target=aarch64-linux-gnu', '-std=gnu11', '-O2',
               '-Wall', '-Wextra', '-Werror', '-ffreestanding', '-fno-builtin',
               '-fno-stack-protector', '-nostdlib', '-static', '-fuse-ld=lld',
               '-Wl,--build-id=none,-e,_start,-z,noexecstack,-z,max-page-size=4096',
               '-I' + str(OUT / 'uapi/include'), str(source), '-o', str(binary)]
    result = subprocess.run(command, capture_output=True, text=True)
    (OUT / 'demo-compile.log').write_text(result.stdout + result.stderr)
    assert result.returncode == 0, result.stdout + result.stderr
    binary.chmod(0o644)
    with binary.open('rb') as f:
        elf = ELFFile(f)
        assert elf.elfclass == 64 and elf['e_machine'] == 'EM_AARCH64'
        assert not any(p['p_type'] == 'PT_INTERP' for p in elf.iter_segments())
        assert not any(s['sh_type'] in ['SHT_DYNAMIC', 'SHT_RELA', 'SHT_REL'] for s in elf.iter_sections())
        assert not any(p['p_type'] == 'PT_GNU_STACK' and p['p_flags'] & 1 for p in elf.iter_segments())
        syms = elf.get_section_by_name('.symtab')
        assert elf['e_entry'] == syms.get_symbol_by_name('_start')[0]['st_value']
        assert not any(s.name and s['st_shndx'] == 'SHN_UNDEF' for s in syms.iter_symbols())
    headers = sorted((OUT / 'uapi/include').rglob('*.h'))
    header_index = {str(p.relative_to(OUT / 'uapi/include')): sha(p) for p in headers}
    index_path = OUT / 'uapi-hashes.json'
    index_path.write_text(json.dumps(header_index, indent=2) + '\n')
    report = dict(status='static_arm64_android_primitives_built_not_executed', ack_commit=pin,
                  binary=dict(path=str(binary.relative_to(ROOT)), sha256=sha(binary), bytes=binary.stat().st_size),
                  source=dict(path=str(source.relative_to(ROOT)), sha256=sha(source)),
                  builder_sha256=sha(Path(__file__)), compiler_sha256=sha(compiler),
                  header_index=dict(path=str(index_path.relative_to(ROOT)), sha256=sha(index_path), files=len(headers)),
                  command=command, headers_install_command=make,
                  limits=['No process was run on host or phone; this is build/ELF verification.',
                          'Requires --check in the intended authenticated root ACK shell.',
                          'Binder version and empty write/read queries do not prove interprocess transactions; DMA-BUF CPU remapping is not GPU/display import.'])
    (ROOT / 'reports/kernel-ack-android-primitives-build.json').write_text(json.dumps(report, indent=2) + '\n')
    print('ACK_ANDROID_PRIMITIVES_BUILT', report['binary'])


if __name__ == '__main__':
    main()
