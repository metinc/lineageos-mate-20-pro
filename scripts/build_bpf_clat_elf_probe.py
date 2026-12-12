#!/usr/bin/env python3
"""Extract pinned built CLAT code and cross-compile admission probes; no device IO."""
import hashlib
import json
from pathlib import Path
import struct
import subprocess

from elftools.elf.elffile import ELFFile
from build_bpf_adjust_room_probe import ROOT, WORK, OUT, CLANG, UAPI, sha


def main():
    audit = json.loads((ROOT/'work/kernel-bpf-change-head/next-step-audit.json').read_text())
    evidence = audit['built_image_evidence']
    object_path = ROOT/evidence['object']
    assert sha(object_path) == evidence['object_sha256']
    generated = WORK/'probe-generated'
    chunks = ['struct clat_vector {const char *section; struct bpf_insn *code; unsigned count,relocation;};\n']
    records = []
    with object_path.open('rb') as stream:
        elf = ELFFile(stream)
        license_bytes = elf.get_section_by_name('license').data()
        assert license_bytes == b'Apache 2.0\0'
        chunks.append('static const char clat_license[] = {'+','.join(str(b) for b in license_bytes)+'};\n')
        for index, record in enumerate(evidence['programs']):
            name = record['section']; section = elf.get_section_by_name(name); data = section.data()
            assert sha_bytes(data) == record['code_sha256']
            assert len(data) == record['instructions']*8
            relocations = list(elf.get_section_by_name('.rel'+name).iter_relocations())
            assert len(relocations) == 1 and relocations[0]['r_info_type'] == 1
            relocation = relocations[0]
            symbol = elf.get_section_by_name('.symtab').get_symbol(relocation['r_info_sym'])
            assert symbol.name == 'clat_ingress6_map'
            assert relocation['r_offset'] % 8 == 0
            code = list(struct.iter_unpack('<BBhi',data))
            pos = relocation['r_offset']//8
            assert code[pos][0] == 0x18 and code[pos][1]>>4 == 0
            assert code[pos][3] == 0 and code[pos+1] == (0,0,0,0)
            chunks.append(f'static struct bpf_insn clat_code_{index}[] = {{\n')
            chunks.extend('INS(%d,%d,%d,%d,%d),\n'%(op,regs&15,regs>>4,off,imm) for op,regs,off,imm in code)
            chunks.append('};\n')
            records.append({**record,'relocation_instruction':pos,'map_symbol':symbol.name})
    chunks.append('static struct clat_vector clat_vectors[] = {\n')
    for index, record in enumerate(records):
        chunks.append('{'+json.dumps(record['section'])+f",clat_code_{index},{record['instructions']},{record['relocation_instruction']}"+'},\n')
    chunks.append('};\n')
    generated_file = generated/'clat_elf_vectors.c'
    generated_file.write_text(''.join(chunks))
    base = json.loads((ROOT/'reports/kernel-bpf-adjust-room-probe.json').read_text())
    variants = {}
    source = ROOT/'tests/kernel/bpf_clat_elf_probe.c'
    for mode in ['interpreter','jit']:
        binary = OUT/('bpf-clat-elf-'+mode+'-arm64')
        argv = base['variants'][mode]['argv'][:]
        argv[-3:] = [str(source),'-o',str(binary)]
        subprocess.run(argv,check=True)
        binary.chmod(0o755)
        data = binary.read_bytes()
        assert data[:6] == b'\x7fELF\x02\x01' and struct.unpack_from('<HH',data,16) == (2,183)
        offset = struct.unpack_from('<Q',data,32)[0]; stride,count = struct.unpack_from('<HH',data,54)
        assert not {2,3}&{struct.unpack_from('<I',data,offset+i*stride)[0] for i in range(count)}
        symbols = subprocess.check_output([str(CLANG.with_name('llvm-readelf')),'--symbols',str(binary)],text=True)
        assert not any('UND' in line and line.split()[-1]!='UND' for line in symbols.splitlines())
        variants[mode] = {'path':str(binary.relative_to(ROOT)),'binary_sha256':sha(binary),'bytes':len(data),'argv':argv}
    report = {'status':'cross_compiled_not_executed','object':evidence['object'],'object_sha256':sha(object_path),
              'source':str(source.relative_to(ROOT)),'source_sha256':sha(source),'programs':records,
              'generated_sha256':sha(generated_file),'license':license_bytes[:-1].decode(),
              'map':{'type':1,'key_size':36,'value_size':24,'max_entries':16,'flags':0},
              'variants':variants,'compiler_sha256':sha(CLANG),
              'instruction_changes':'Only standard map-FD relocation; no instruction rewriting or version gate bypass.',
              'limitations':['Direct admission probe, not Android loader. No interface attachment or packet execution.'],
              'phone_operations':0}
    (ROOT/'reports/kernel-bpf-clat-elf-probe.json').write_text(json.dumps(report,indent=2)+'\n')
    print('CLAT_ELF_PROBES_BUILT',[(k,v['bytes']) for k,v in variants.items()])


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


if __name__ == '__main__':
    main()
