#!/usr/bin/env python3
"""Build and inspect the fixed AArch32 ELF; no host or device execution."""
import hashlib
import json
from pathlib import Path
import subprocess
from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'work/kernel-ack-6.18'

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    pin = json.loads((ROOT/'config/kernel-ack.json').read_text())['commit']
    assert subprocess.check_output(['git','-C',str(BASE/'common'),'rev-parse','HEAD'],text=True).strip() == pin
    assert not subprocess.check_output(['git','-C',str(BASE/'common'),'status','--porcelain'])
    out = BASE/'android-boot/primitives'
    out.mkdir(parents=True,exist_ok=True)
    source = ROOT/'device/huawei/lya/ack/runtime/android-compat32.S'
    table = BASE/'common/arch/arm/tools/syscall.tbl'
    rows = [l.split() for l in table.read_text().splitlines() if l and not l.startswith('#')]
    nrs = {r[2]:int(r[0]) for r in rows if len(r)>3 and r[1]=='common' and r[2] in ['write','exit']}
    assert set(nrs)=={'write','exit'}
    binary = out/'android-compat32'
    compiler = BASE/'prebuilts/clang/host/linux-x86/clang-r584948c/bin/clang'
    cmd = [str(compiler),'--target=armv7a-linux-gnueabihf','-nostdlib','-static','-fuse-ld=lld',
           '-Wl,--build-id=none,-e,_start,-z,noexecstack,-z,max-page-size=4096',
           '-DLYA_ARM_WRITE='+str(nrs['write']),'-DLYA_ARM_EXIT='+str(nrs['exit']),
           str(source),'-o',str(binary)]
    subprocess.run(cmd,check=True)
    binary.chmod(0o644)
    with binary.open('rb') as f:
        elf = ELFFile(f)
        assert elf.elfclass==32 and elf['e_machine']=='EM_ARM'
        assert not any(p['p_type']=='PT_INTERP' for p in elf.iter_segments())
        assert not any(s['sh_type'] in ['SHT_DYNAMIC','SHT_RELA','SHT_REL'] for s in elf.iter_sections())
        assert not any(p['p_type']=='PT_GNU_STACK' and p['p_flags']&1 for p in elf.iter_segments())
        symbols = elf.get_section_by_name('.symtab')
        assert elf['e_entry']==symbols.get_symbol_by_name('_start')[0]['st_value']
        assert not any(s.name and s['st_shndx']=='SHN_UNDEF' for s in symbols.iter_symbols())
    report = {'status':'static_arm32_elf_built_not_executed','ack_commit':pin,
              'source':{'path':str(source.relative_to(ROOT)),'sha256':sha(source)},
              'binary':{'path':str(binary.relative_to(ROOT)),'sha256':sha(binary),'bytes':binary.stat().st_size},
              'syscall_table':{'path':str(table.relative_to(ROOT)),'sha256':sha(table)},
              'builder_sha256':sha(Path(__file__)),'compiler_sha256':sha(compiler),
              'syscall_numbers':nrs,'command':cmd,
              'limits':['Only AArch32 ELF entry, write and exit; no 32-bit Binder, ART or Vendor HAL test.']}
    (ROOT/'reports/kernel-ack-android-compat32-build.json').write_text(json.dumps(report,indent=2)+'\n')
    print('ACK_COMPAT32_BUILT',report['binary'])

if __name__ == '__main__':
    main()
