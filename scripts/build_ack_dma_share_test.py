#!/usr/bin/env python3
"""Build a freestanding, non-executed LYA-to-Panfrost PRIME diagnostic."""
import hashlib
import json
from pathlib import Path
import subprocess
from elftools.elf.elffile import ELFFile

root=Path(__file__).resolve().parents[1]
base=root/'work/kernel-ack-6.18'
compiler=base/'prebuilts/clang/host/linux-x86/clang-r584948c/bin/clang'
headers=base/'display-port/uapi/include'
source=root/'device/huawei/lya/ack/display/lya-dma-share-test.c'
out=base/'display-port/lya-dma-share-test'
pin=json.loads((root/'config/kernel-ack.json').read_text())['commit']
assert subprocess.check_output(['git','-C',str(base/'common'),'rev-parse','HEAD'],text=True).strip()==pin
assert (headers/'drm/drm.h').is_file()
header_index=base/'display-port/uapi-hashes.json'
expected=json.loads(header_index.read_text())
for name in ('drm/drm.h','drm/drm_mode.h','asm-generic/unistd.h','asm-generic/fcntl.h'):
 assert hashlib.sha256((headers/name).read_bytes()).hexdigest()==expected[name], name
cmd=[str(compiler),'--target=aarch64-linux-gnu','-std=gnu11','-O2','-Wall','-Wextra','-Werror',
     '-ffreestanding','-fno-builtin','-fno-stack-protector','-nostdlib','-static','-fuse-ld=lld',
     '-Wl,--build-id=none,-e,_start,-z,noexecstack,-z,max-page-size=4096','-I'+str(headers),str(source),'-o',str(out)]
subprocess.run(cmd,check=True)
out.chmod(0o644)
with out.open('rb') as stream:
 elf=ELFFile(stream)
 assert elf.elfclass==64 and elf['e_machine']=='EM_AARCH64'
 assert not any(p['p_type']=='PT_INTERP' for p in elf.iter_segments())
 assert not any(p['p_type']=='PT_GNU_STACK' and p['p_flags'] & 1 for p in elf.iter_segments())
 assert not any(s['sh_type'] in ('SHT_DYNAMIC','SHT_RELA','SHT_REL') for s in elf.iter_sections())
 symbols=elf.get_section_by_name('.symtab')
 assert not any(s.name and s['st_shndx']=='SHN_UNDEF' for s in symbols.iter_symbols())
 assert elf['e_entry']==symbols.get_symbol_by_name('_start')[0]['st_value']
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
data={'status':'static_arm64_prime_share_diagnostic_built_not_executed','ack_commit':pin,
      'source':{'path':str(source.relative_to(root)),'sha256':sha(source)},
      'binary':{'path':str(out.relative_to(root)),'sha256':sha(out),'bytes':out.stat().st_size},
      'compiler_sha256':sha(compiler), 'command':cmd,
      'header_index_sha256':sha(header_index),
      'limits':['No device or GPU job was executed.','PRIME import does not prove rendering, coherency or scanout.']}
(root/'reports/ack-dma-share-build.json').write_text(json.dumps(data,indent=2)+'\n')
print('ARM64 PRIME diagnostic built:',data['binary'])
